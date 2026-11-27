"""PostgreSQL implementation of the campaign run API."""
from datetime import datetime

from fastapi import HTTPException

from app.campaign_runs_db import _campaign_window_estimate


def _schedule_end_datetime(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


async def start_campaign_run(pool, campaign_id: str, batch_id: str, sender_emails: list[str] | None,
                            sender_accounts: list[dict] | None, daily_capacity: int = 200) -> dict:
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("select pg_advisory_xact_lock(hashtext($1),hashtext($2))", campaign_id,batch_id)
            # Serialize starts so two requests cannot both reserve the same
            # remaining workspace sending capacity.
            await conn.execute("select pg_advisory_xact_lock(hashtext($1))", "pocketperks-daily-email-capacity")
            campaign = await conn.fetchrow(
                """select c.id,c.status,c.start_at,c.end_at,c.timezone,c.daily_send_start,
                          c.daily_send_end,c.sending_days,c.daily_email_limit,c.total_emails,
                          coalesce(jsonb_agg(jsonb_build_object('step_number',s.step_number,
                            'delay_days',s.delay_days,'delay_minutes',s.delay_minutes,
                            'trigger_type',s.trigger_type) order by s.step_number)
                            filter(where s.id is not null),'[]'::jsonb) as campaign_steps
                     from public.campaigns c left join public.campaign_steps s on s.campaign_id=c.id
                    where c.id=$1::uuid group by c.id""", campaign_id
            )
            if not campaign:
                raise HTTPException(status_code=404, detail="Campaign not found.")
            if campaign["status"] != "approved":
                raise HTTPException(status_code=409, detail="Campaign must be approved before it can be started.")
            steps = campaign["campaign_steps"]
            batch = await conn.fetchrow("select id,imported_count from public.lead_batches where id=$1::uuid for share", batch_id)
            if not batch:
                raise HTTPException(status_code=404, detail="Lead batch not found.")
            existing = await conn.fetchval("""select exists(
                select 1 from public.campaign_runs r
                left join public.instantly_campaign_mappings m on m.run_id=r.id
                where r.campaign_id=$1::uuid and r.batch_id=$2::uuid
                  and not (
                    m.provider_deleted_at is not null
                    and r.status in ('completed','failed')
                    and exists(select 1 from public.personalized_emails pe where pe.run_id=r.id)
                    and not exists(select 1 from public.personalized_emails pe where pe.run_id=r.id
                      and (pe.send_mode<>'test' or pe.status in ('sent','bounced') or pe.manual_send_state is not null))
                  ))""", campaign_id,batch_id)
            if existing:
                raise HTTPException(status_code=409, detail="This campaign already has a run for this lead batch. Reuse that run or import a new batch. A retry is allowed only after Instantly confirms the old campaign was deleted and the prior run was test-only with no sent emails.")
            estimate = _campaign_window_estimate(dict(campaign), int(batch["imported_count"]), sender_accounts)
            if estimate is None:
                raise HTTPException(status_code=422, detail="The campaign schedule or selected inbox sending window is invalid. Check the daily send hours, sending days, and inbox limits.")
            if estimate and estimate.get("too_long"):
                raise HTTPException(status_code=422, detail="This batch would need more than two years at the selected inbox limits. Split the batch or select additional active inboxes before starting.")
            start_at = _schedule_end_datetime(estimate.get("recommended_start_at")) or campaign["start_at"]
            requested_end = _schedule_end_datetime(estimate.get("recommended_end_at") if estimate else None) or campaign["end_at"]
            reserved = int(await conn.fetchval("""select coalesce(sum(requested_daily_emails),0)
                from public.campaign_capacity_reservations where state='reserved'
                and window_start<=$2 and window_end>=$1""",start_at,requested_end) or 0)
            automatic_steps = sum(1 for step in steps
                                  if step.get("trigger_type", "scheduled") != "after_conversation")
            requested = min(int(campaign["daily_email_limit"] or 100),
                            int(batch["imported_count"]) * max(1, automatic_steps))
            if requested > daily_capacity:
                raise HTTPException(status_code=422, detail=(
                    f"This run needs a campaign cap of {requested} emails per day, above the workspace limit "
                    f"of {daily_capacity}. Lower this campaign's daily email limit before starting it."
                ))
            older_queued = await conn.fetchval("""select exists(
                select 1 from public.campaign_capacity_reservations
                 where state='queued' and window_start<=$2 and window_end>=$1
            )""", start_at, requested_end)
            capacity_state="reserved" if not older_queued and reserved+requested<=daily_capacity else "queued"
            end_at = estimate.get("recommended_end_at")
            schedule_end_at = _schedule_end_datetime(end_at)
            row = await conn.fetchrow(
                """insert into public.campaign_runs(campaign_id,batch_id,status,total_leads,
                          sender_account_emails,schedule_start_at,schedule_end_at)
                     values($1::uuid,$2::uuid,'running',$3,$4,$5::timestamptz,$6::timestamptz)
                     returning id,status,total_leads""",
                campaign_id,batch_id,int(batch["imported_count"]),sender_emails or [],start_at,schedule_end_at)
            await conn.execute("""insert into public.campaign_capacity_reservations
                (run_id,requested_daily_emails,window_start,window_end,state,admitted_at)
                values($1::uuid,$2,$3,$4,$5,case when $5='reserved' then now() else null end)""",
                row["id"],requested,start_at,schedule_end_at or campaign["end_at"],capacity_state)
    output={"run_id":str(row["id"]),"status":row["status"],"total_leads":row["total_leads"],
            "capacity_status":capacity_state,"capacity_reserved_emails":requested if capacity_state=="reserved" else 0}
    if estimate.get("start_adjusted") or end_at:
        output["schedule_adjustment"]={
            "previous_start_at":campaign["start_at"].isoformat(),
            "new_start_at":start_at.isoformat(),
            "previous_end_at":campaign["end_at"].isoformat(),
            "new_end_at":end_at or campaign["end_at"].isoformat(),
            "timezone":campaign["timezone"],"buffer_sending_windows":1}
    return output


async def get_campaign_run(pool, run_id: str) -> dict | None:
    async with pool.acquire() as conn:
        row=await conn.fetchrow(
            """select id,campaign_id,batch_id,status,total_leads,processed,skipped,failed,error_detail,
                      draft_only,lead_category,
                      failure_log,created_at,finished_at,schedule_start_at,schedule_end_at
                 from public.campaign_runs where id=$1::uuid""",run_id)
    if not row: return None
    data=dict(row)
    return {"run_id":str(data["id"]),"campaign_id":str(data["campaign_id"]),"batch_id":str(data["batch_id"]),
        "status":data["status"],"total_leads":data["total_leads"],"processed":data["processed"],
        "draft_only":data["draft_only"],"lead_category":data["lead_category"],
        "skipped":data["skipped"],"failed":data["failed"],"created_at":data["created_at"],
        "finished_at":data["finished_at"],"error_detail":data["error_detail"],
        "failure_log":data["failure_log"] or [],"schedule_start_at":data["schedule_start_at"],
        "schedule_end_at":data["schedule_end_at"]}


async def get_campaign_run_instantly_status(pool, run_id: str) -> dict:
    async with pool.acquire() as conn:
        run=await conn.fetchrow("select total_leads from public.campaign_runs where id=$1::uuid",run_id)
        if not run: raise HTTPException(status_code=404,detail="Campaign run not found.")
        mapping=await conn.fetchrow("select id,instantly_campaign_id,status,error_detail,sender_account_emails,updated_at from public.instantly_campaign_mappings where run_id=$1::uuid",run_id)
        if not mapping:
            reservation=await conn.fetchrow("""select state,requested_daily_emails,
                (select count(*) from public.campaign_capacity_reservations older
                  where older.state='queued' and older.queue_order<r.queue_order
                    and older.window_start<=r.window_end and older.window_end>=r.window_start)+1 queue_position
                from public.campaign_capacity_reservations r where run_id=$1::uuid""",run_id)
            if reservation and reservation["state"]=="queued":
                return {"run_id":run_id,"status":"waiting_capacity","instantly_campaign_id":None,
                    "synced_leads":0,"pending_leads":0,"failed_leads":0,"skipped_leads":0,
                    "requested_daily_emails":reservation["requested_daily_emails"],
                    "capacity_queue_position":reservation["queue_position"],
                    "error_detail":"Waiting for shared daily sending capacity."}
            return {"run_id":run_id,"status":"waiting","instantly_campaign_id":None,"synced_leads":0,
                "pending_leads":0,"failed_leads":0,"skipped_leads":0,"error_detail":None,"sender_account_emails":[]}
        counts=await conn.fetchrow("""select count(*) filter(where status='synced') as synced,
            count(*) filter(where status='pending') as pending,count(*) filter(where status='failed') as failed,
            count(*) filter(where status='skipped') as skipped,count(*) filter(where status='unknown') as unknown
            from public.instantly_lead_mappings where campaign_mapping_id=$1::uuid""",mapping["id"])
    status=mapping["status"]
    error=mapping["error_detail"]
    if status=="failed" and error=="No eligible leads synced to Instantly." and counts["pending"]:
        status,error="awaiting_review","Waiting for personalized email review before lead sync."
    if status=="syncing_leads" and counts["synced"]+counts["pending"]+counts["failed"]+counts["skipped"]+counts["unknown"] >= run["total_leads"] and not (counts["pending"] or counts["failed"] or counts["unknown"]):
        status,error="leads_synced",None
    return {"run_id":run_id,"status":status,"instantly_campaign_id":mapping["instantly_campaign_id"],
        "synced_leads":counts["synced"],"pending_leads":counts["pending"],"failed_leads":counts["failed"],
        "skipped_leads":counts["skipped"],"unknown_leads":counts["unknown"],"error_detail":error,
        "sender_account_emails":mapping["sender_account_emails"] or [],"updated_at":mapping["updated_at"]}
