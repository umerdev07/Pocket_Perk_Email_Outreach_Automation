"""PostgreSQL repository for local Instantly campaign/lead mappings."""
from fastapi import HTTPException


async def create_campaign_mapping(pool,run_id,sender_emails=None):
    async with pool.acquire() as conn:
        async with conn.transaction():
            row=await conn.fetchrow("""insert into public.instantly_campaign_mappings(run_id,sender_account_emails)
                values($1::uuid,$2) on conflict(run_id) do update set run_id=excluded.run_id returning *""",run_id,sender_emails or [])
            await conn.execute("""update public.campaign_runs set sender_account_emails=$2
                where id=$1::uuid and cardinality(sender_account_emails)=0""",run_id,sender_emails or [])
    return dict(row)


async def update_campaign_mapping(pool,mapping_id,values):
    allowed={"instantly_campaign_id","status","error_detail","sender_account_emails"}
    if not values or set(values)-allowed:raise ValueError("Only provider campaign ID, status, and safe error detail can be updated.")
    async with pool.acquire() as conn:
        async with conn.transaction():
            row=await conn.fetchrow("""update public.instantly_campaign_mappings set
                instantly_campaign_id=coalesce($2,instantly_campaign_id),status=coalesce($3,status),
                error_detail=case when $4 then $5 else error_detail end,
                sender_account_emails=coalesce($6,sender_account_emails),updated_at=now()
                where id=$1::uuid returning *""",mapping_id,values.get("instantly_campaign_id"),values.get("status"),
                "error_detail" in values,values.get("error_detail"),values.get("sender_account_emails"))
            if not row:raise HTTPException(status_code=404,detail="Instantly campaign mapping not found.")
            if values.get("status")=="completed":
                await conn.execute("""update public.campaign_capacity_reservations set state='completed',updated_at=now()
                    where run_id=$1::uuid""",row["run_id"])
    return dict(row)


async def get_campaign_mapping_for_run(pool,run_id):
    async with pool.acquire() as conn:
        row=await conn.fetchrow("select id,run_id,instantly_campaign_id,status,error_detail,sender_account_emails from public.instantly_campaign_mappings where run_id=$1::uuid",run_id)
    return dict(row) if row else None


async def load_active_sender_usage(pool):
    async with pool.acquire() as conn:
        rows=await conn.fetch("""select r.id run_id,m.status,campaigns.name campaign_name,
                    reservations.requested_daily_emails,campaigns.daily_email_limit campaign_daily_cap,
                    campaigns.timezone,reservations.window_start start_at,reservations.window_end end_at,
                    reservations.state,r.sender_account_emails
               from public.campaign_capacity_reservations reservations
               join public.campaign_runs r on r.id=reservations.run_id
               join public.campaigns campaigns on campaigns.id=r.campaign_id
               left join public.instantly_campaign_mappings m on m.run_id=r.id
              where reservations.state=any($1::text[])""",["queued","reserved"])
    by={}
    for r in rows:
        reserved=int(r["requested_daily_emails"] or 0) if r["state"]=="reserved" else 0
        item={"run_id":str(r["run_id"]),"status":r["status"],"campaign_name":r["campaign_name"],
              "reserved_daily_emails":reserved,"requested_daily_emails":int(r["requested_daily_emails"] or 0),
              "campaign_daily_cap":int(r["campaign_daily_cap"] or 0),"timezone":r["timezone"],
              "capacity_state":r["state"],"start_at":r["start_at"],"end_at":r["end_at"]}
        for sender in r["sender_account_emails"] or []:by.setdefault(sender.strip().lower(),[]).append(item)
    return {"active_campaign_count":sum(1 for r in rows if r["state"]=="reserved"),"reserved_daily_emails":sum(
                int(r["requested_daily_emails"] or 0) for r in rows if r["state"]=="reserved"),
            "queued_capacity_runs":sum(1 for r in rows if r["state"]=="queued"),"by_sender":by}


async def claim_capacity_reservation(pool,run_id,daily_capacity):
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("select pg_advisory_xact_lock(hashtext($1))","pocketperks-daily-email-capacity")
            reservation=await conn.fetchrow("select * from public.campaign_capacity_reservations where run_id=$1::uuid for update",run_id)
            if not reservation:return True
            if reservation["state"]=="reserved":return True
            if reservation["state"]!="queued":return False
            older=await conn.fetchval("""select exists(select 1 from public.campaign_capacity_reservations
                where state='queued' and queue_order<$1 and window_start<=$3 and window_end>=$2)""",
                reservation["queue_order"],reservation["window_start"],reservation["window_end"])
            if older:return False
            used=await conn.fetchval("""select coalesce(sum(requested_daily_emails),0)
                from public.campaign_capacity_reservations where state='reserved'
                and window_start<=$2 and window_end>=$1""",reservation["window_start"],reservation["window_end"])
            if int(used or 0)+int(reservation["requested_daily_emails"])>daily_capacity:return False
            await conn.execute("""update public.campaign_capacity_reservations
                set state='reserved',admitted_at=now(),updated_at=now() where run_id=$1::uuid""",run_id)
            return True


async def ensure_capacity_reservation(pool, run_id, daily_capacity):
    """Create a durable reservation before any run can be admitted to Instantly."""
    if int(daily_capacity or 0) < 1:
        return False
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("select pg_advisory_xact_lock(hashtext($1))", "pocketperks-daily-email-capacity")
            existing = await conn.fetchval(
                "select exists(select 1 from public.campaign_capacity_reservations where run_id=$1::uuid)", run_id)
            if existing:
                return True
            run = await conn.fetchrow("""select r.id,r.total_leads,
                    coalesce(r.schedule_start_at,c.start_at,now()) window_start,
                    coalesce(r.schedule_end_at,c.end_at,coalesce(r.schedule_start_at,c.start_at,now())+interval '2 years') window_end,
                    greatest(1,coalesce(c.daily_email_limit,100)) daily_limit,
                    greatest(1,(select count(*) from public.campaign_steps s where s.campaign_id=c.id
                        and coalesce(s.trigger_type,'scheduled')<>'after_conversation')) step_count
                from public.campaign_runs r join public.campaigns c on c.id=r.campaign_id
                where r.id=$1::uuid for update of r""", run_id)
            if not run:
                return False
            if run["window_end"] <= run["window_start"]:
                return False
            requested = min(int(run["daily_limit"]), int(run["total_leads"]) * int(run["step_count"]))
            requested = max(1, min(requested, int(daily_capacity)))
            await conn.execute("""insert into public.campaign_capacity_reservations
                (run_id,requested_daily_emails,window_start,window_end,state)
                values($1::uuid,$2,$3,$4,'queued') on conflict(run_id) do nothing""",
                run_id, requested, run["window_start"], run["window_end"])
            return True


async def get_capacity_reservation(pool,run_id):
    async with pool.acquire() as conn:
        return await conn.fetchrow("""select state,requested_daily_emails,window_start,window_end,
            (select count(*) from public.campaign_capacity_reservations older
              where older.state='queued' and older.queue_order<r.queue_order
                and older.window_start<=r.window_end and older.window_end>=r.window_start)+1 queue_position
            from public.campaign_capacity_reservations r where run_id=$1::uuid""",run_id)


async def load_scheduled_campaign_windows(pool):
    async with pool.acquire() as conn:
        rows=await conn.fetch("""select m.id,m.run_id,m.instantly_campaign_id,m.sender_account_emails,
            coalesce(r.schedule_start_at,c.start_at) start_at,
            coalesce(r.schedule_end_at,c.end_at) end_at from public.instantly_campaign_mappings m
            join public.campaign_runs r on r.id=m.run_id join public.campaigns c on c.id=r.campaign_id
            where m.status='scheduled' order by m.updated_at limit 100""")
    return [dict(r)|{"id":str(r["id"]),"run_id":str(r["run_id"])} for r in rows]


async def save_lead_mappings(pool,mapping_id,rows):
    if not rows:return 0
    allowed={"pending","synced","skipped","failed","unknown"}
    for row in rows:
        if not isinstance(row,dict) or not row.get("lead_id") or row.get("status") not in allowed:
            raise ValueError("Each lead mapping needs a lead ID and valid sync status.")
        if row["status"]=="synced" and not row.get("instantly_lead_id"):
            raise ValueError("A synced lead mapping requires an Instantly lead ID.")
    async with pool.acquire() as conn:
        async with conn.transaction():
            for row in rows:
                if not row.get("lead_id") or row.get("status") not in allowed:raise ValueError("Each lead mapping needs a lead ID and valid sync status.")
                if row.get("status")=="synced" and not row.get("instantly_lead_id"):raise ValueError("A synced lead mapping requires an Instantly lead ID.")
                await conn.execute("""insert into public.instantly_lead_mappings(campaign_mapping_id,lead_id,instantly_lead_id,status,error_detail,synced_at,updated_at)
                    values($1::uuid,$2::uuid,$3,$4,$5,$6::timestamptz,now()) on conflict(campaign_mapping_id,lead_id)
                    do update set instantly_lead_id=excluded.instantly_lead_id,status=excluded.status,error_detail=excluded.error_detail,
                    synced_at=coalesce(excluded.synced_at,instantly_lead_mappings.synced_at),updated_at=now()""",
                    mapping_id,row["lead_id"],row.get("instantly_lead_id"),row["status"],row.get("error_detail"),row.get("synced_at"))
    return len(rows)


async def get_lead_mapping_statuses(pool,mapping_id,lead_ids):
    if not lead_ids:return {}
    async with pool.acquire() as conn:
        rows=await conn.fetch("select lead_id,instantly_lead_id,status,error_detail from public.instantly_lead_mappings where campaign_mapping_id=$1::uuid and lead_id=any($2::uuid[])",mapping_id,lead_ids)
    return {str(r["lead_id"]):dict(r)|{"lead_id":str(r["lead_id"])} for r in rows}


async def load_sync_run_context(pool,run_id):
    async with pool.acquire() as conn:
        run=await conn.fetchrow("""select r.id,r.campaign_id,r.batch_id,r.status,r.sender_account_emails,
                   r.schedule_start_at,r.schedule_end_at,r.draft_only,r.paced_release,r.total_leads,r.lead_category
            from public.campaign_runs r where r.id=$1::uuid""",run_id)
        if not run:raise HTTPException(status_code=404,detail="Campaign run not found.")
        categories=await conn.fetch("""select distinct nullif(btrim(business_category),'') category
            from public.leads where batch_id=$1::uuid and nullif(btrim(business_category),'') is not null
            order by category limit 3""",run["batch_id"])
        category_count=await conn.fetchval("""select count(distinct nullif(btrim(business_category),''))
            from public.leads where batch_id=$1::uuid""",run["batch_id"])
        campaign=await conn.fetchrow("""select id,name,total_emails,start_date,end_date,start_at,end_at,timezone,daily_send_start,
            daily_send_end,sending_days,daily_email_limit,status from public.campaigns where id=$1::uuid""",run["campaign_id"])
        steps=await conn.fetch("""select s.id,s.step_number,s.delay_days,s.delay_minutes,s.trigger_type,d.id draft_id,d.status draft_status
            from public.campaign_steps s left join public.generic_drafts d on d.step_id=s.id where s.campaign_id=$1::uuid order by s.step_number""",run["campaign_id"])
    if run["status"]!="completed":raise HTTPException(status_code=409,detail="Personalization must finish before Instantly sync.")
    if not campaign:raise HTTPException(status_code=404,detail="Campaign not found.")
    c=dict(campaign); r=dict(run)
    c["paced_release"] = bool(r["paced_release"])
    r["category_labels"]=[row["category"] for row in categories]
    r["category_count"]=int(category_count or 0)
    if c["status"]!="approved":raise HTTPException(status_code=409,detail="Campaign must remain approved before Instantly sync.")
    if r["schedule_start_at"]:
        c["start_at"] = r["schedule_start_at"]
        c["start_date"] = r["schedule_start_at"].astimezone(__import__('zoneinfo').ZoneInfo(c["timezone"])).date().isoformat()
    if r["schedule_end_at"]:
        c["end_at"]=r["schedule_end_at"]
        c["end_date"]=r["schedule_end_at"].astimezone(__import__('zoneinfo').ZoneInfo(c["timezone"])).date().isoformat()
    normalized=[]
    for step in steps:
        if not step["draft_id"] or step["draft_status"]!="approved":raise HTTPException(status_code=409,detail="Every campaign step needs an approved draft before Instantly sync.")
        normalized.append({"id":str(step["id"]),"step_number":step["step_number"],"delay_days":step["delay_days"],"delay_minutes":step["delay_minutes"],"trigger_type":step["trigger_type"],"draft":{"id":str(step["draft_id"]),"status":step["draft_status"]}})
    if len(normalized)!=c["total_emails"] or (normalized and normalized[0]["trigger_type"]!="scheduled"):
        raise HTTPException(status_code=409,detail="Every campaign step needs an approved draft before Instantly sync.")
    if r.get("draft_only"):
        async with pool.acquire() as conn:
            ready=await conn.fetchval("""select count(*) from public.leads l
                where l.batch_id=$1::uuid and exists(
                  select 1 from public.personalized_emails pe where pe.run_id=$2::uuid and pe.lead_id=l.id)
                and (select count(*) from public.personalized_emails pe
                     join public.campaign_steps s on s.id=pe.step_id
                     where pe.run_id=$2::uuid and pe.lead_id=l.id
                       and s.trigger_type<>'after_conversation'
                       and ($4::boolean or pe.status in ('generated','pending_review','queued','approved')))=$3""",
                r["batch_id"],r["id"],len([s for s in normalized if s["trigger_type"]!="after_conversation"]),r["paced_release"])
        if int(ready or 0)!=int(r["total_leads"] or 0):
            raise HTTPException(status_code=409,detail=f"Waiting until every lead in this run has all {len(normalized)} personalized emails ready.")
    if not r["sender_account_emails"] and not r.get("draft_only"):
        raise HTTPException(status_code=409,detail="Select at least one Instantly sending inbox before starting this campaign.")
    c["steps"]=normalized
    return {"run":r,"campaign":c}


async def load_sync_lead_page(pool,run_id,batch_id,*,offset,limit):
    async with pool.acquire() as conn:
        leads=await conn.fetch("""select l.id,l.business_name,l.first_name,l.email,l.phone,l.website,l.business_category,l.city,l.verification_result,l.quality_flags
            from public.leads l where l.batch_id=$1::uuid
              and exists(select 1 from public.personalized_emails pe where pe.run_id=$4::uuid and pe.lead_id=l.id)
            order by l.created_at,l.id limit $2 offset $3""",batch_id,limit,offset,run_id)
        result=[]
        for lead in leads:
            emails=await conn.fetch("""select pe.id,pe.lead_id,pe.step_id,pe.subject,pe.body,pe.status,pe.risk_level,s.step_number,s.trigger_type
                from public.personalized_emails pe join public.campaign_steps s on s.id=pe.step_id
                where pe.run_id=$1::uuid and pe.lead_id=$2::uuid order by s.step_number""",run_id,lead["id"])
            item=dict(lead);item["id"]=str(item["id"]);item["personalized_steps"]=[dict(e)|{"id":str(e["id"]),"lead_id":str(e["lead_id"]),"step_id":str(e["step_id"])} for e in emails]
            result.append(item)
    return result


async def load_active_campaign_windows(pool,*,limit=100):
    async with pool.acquire() as conn:
        rows=await conn.fetch("""select m.id,m.run_id,m.instantly_campaign_id,m.status,r.paced_release,
              coalesce(r.schedule_end_at,c.end_at) end_at,
              (select count(*) from public.personalized_emails pe
                 join public.instantly_lead_mappings lm on lm.campaign_mapping_id=m.id
                   and lm.lead_id=pe.lead_id and lm.status='synced'
                 join public.campaign_steps s on s.id=pe.step_id
                where pe.run_id=m.run_id and pe.status='queued' and s.trigger_type<>'after_conversation') pending_emails,
              (select count(*) from public.personalized_emails pe
                 join public.instantly_lead_mappings lm on lm.campaign_mapping_id=m.id
                   and lm.lead_id=pe.lead_id and lm.status='synced'
                where pe.run_id=m.run_id and pe.status in ('sent','sent_test','cancelled','bounced')) finished_emails,
              (select count(*) from public.instantly_lead_mappings lm
                 where lm.campaign_mapping_id=m.id and lm.status in ('pending','unknown')) unresolved_leads,
              (select count(*) from public.replies rep join public.campaign_runs rr on rr.id=m.run_id
                 where rep.campaign_id=rr.campaign_id and rep.lead_id in
                   (select lm.lead_id from public.instantly_lead_mappings lm
                    where lm.campaign_mapping_id=m.id and lm.status='synced')) reply_count
            from public.instantly_campaign_mappings m join public.campaign_runs r on r.id=m.run_id
            join public.campaigns c on c.id=r.campaign_id where m.status=any($1::text[]) and m.instantly_campaign_id is not null
            order by m.updated_at limit $2""",["active","launching"],limit)
    return [dict(r)|{"id":str(r["id"]),"run_id":str(r["run_id"])} for r in rows]


async def load_campaigns_for_provider_reconciliation(pool,*,run_id=None,limit=50,force=False):
    async with pool.acquire() as conn:
        rows=await conn.fetch("""select id,run_id,instantly_campaign_id from public.instantly_campaign_mappings
            where instantly_campaign_id is not null and provider_deleted_at is null
              and ($2::boolean or provider_checked_at is null or provider_checked_at < now()-interval '5 minutes')
              and ($1::uuid is null or run_id=$1::uuid)
            order by provider_checked_at nulls first,updated_at limit $3""",run_id,force,limit)
    return [dict(r)|{"id":str(r["id"]),"run_id":str(r["run_id"])} for r in rows]


async def record_provider_campaign_check(pool,mapping_id,*,deleted=False):
    async with pool.acquire() as conn:
        async with conn.transaction():
            row=await conn.fetchrow("""update public.instantly_campaign_mappings
                set provider_checked_at=now(),provider_deleted_at=case when $2 then now() else provider_deleted_at end,
                    updated_at=now() where id=$1::uuid returning run_id""",mapping_id,deleted)
            if deleted and row:
                await conn.execute("""update public.campaign_capacity_reservations set state='released',updated_at=now()
                    where run_id=$1::uuid""",row["run_id"])


async def load_active_runs_with_pending_leads(pool,*,limit=100,auto_launch=False):
    states=["active","awaiting_review","syncing_leads","failed"]
    if auto_launch:states.append("leads_synced")
    async with pool.acquire() as conn:
        rows=await conn.fetch("""select distinct m.run_id from public.instantly_campaign_mappings m
            where m.status=any($1::text[]) and (
            m.instantly_campaign_id is not null or
            (m.status='failed' and m.error_detail like '%body/campaign_schedule/schedules/0/timezone must be equal to one of the allowed values%')) and
            (m.status in ('syncing_leads','active','awaiting_review','leads_synced') or
             m.error_detail like 'No eligible leads synced to Instantly.%' or
             m.error_detail in ('Campaign start timestamp is required for automatic launch.') or
             (m.status='failed' and m.instantly_campaign_id is null and
              m.error_detail like '%body/campaign_schedule/schedules/0/timezone must be equal to one of the allowed values%') or
             (m.status='failed' and m.instantly_campaign_id is not null and
              m.error_detail='Instantly schedule was not confirmed; retrying the same campaign before lead sync.'))
            order by m.run_id limit $2""",states,limit)
        # Only recovery rows with pending/unknown leads; the scheduler state is
        # included when live auto-launch is enabled.
        # A retained waiting lead must survive worker restarts and exhausted
        # transient-error retries even when the original queue message is gone.
        waiting = await conn.fetch("""select q.run_id from public.lead_release_queue q
            join public.instantly_campaign_mappings m on m.run_id=q.run_id
            left join public.instantly_lead_mappings lm on lm.campaign_mapping_id=m.id and lm.lead_id=q.lead_id
            where q.release_day is null and lm.id is null and m.provider_deleted_at is null
              and m.status in ('draft_created','active','leads_synced','scheduled','syncing_leads')
            group by q.run_id order by min(q.queue_order) limit $1""", limit)
        found=[str(record["run_id"]) for record in waiting]
        for row in rows:
            mapping=await conn.fetchrow("select status,error_detail from public.instantly_campaign_mappings where run_id=$1",row["run_id"])
            state=mapping["status"]
            if state=="leads_synced" and not auto_launch:continue
            pending=await conn.fetchval("""select exists(
                select 1 from public.instantly_lead_mappings lm
                join public.instantly_campaign_mappings m on m.id=lm.campaign_mapping_id
                where m.run_id=$1 and (
                  lm.status=any(array['pending','unknown']) or
                  (lm.status='skipped' and (lm.error_detail like
                    'Instantly skipped this lead; its response did not identify the individual reason%' or
                    lm.error_detail like 'Instantly skipped this lead; the API did not return a lead-specific reason%'))
                ))""",row["run_id"])
            recoverable_launch_error=(state=="failed" and mapping["error_detail"]=="Campaign start timestamp is required for automatic launch.")
            retryable_campaign_rejection=(state=="failed" and
                "body/campaign_schedule/schedules/0/timezone must be equal to one of the allowed values"
                in str(mapping["error_detail"] or ""))
            retryable_schedule_failure=(state=="failed" and
                mapping["error_detail"]=="Instantly schedule was not confirmed; retrying the same campaign before lead sync.")
            if pending or state=="leads_synced" or recoverable_launch_error or retryable_campaign_rejection or retryable_schedule_failure:
                found.append(str(row["run_id"]))
    return list(dict.fromkeys(found))
