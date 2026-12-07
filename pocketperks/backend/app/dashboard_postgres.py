"""Native PostgreSQL dashboard aggregates with the existing response contract."""
from datetime import UTC, datetime

from fastapi import HTTPException


async def get_dashboard_run_detail(pool, run_id: str) -> dict:
    async with pool.acquire() as conn:
        row=await conn.fetchrow("""select r.id,r.campaign_id,r.batch_id,r.status,r.total_leads,r.processed,r.skipped,r.failed,
                r.created_at,r.finished_at,c.name,
                case when m.provider_deleted_at is not null then 'deleted' else coalesce(m.status,'not_started') end sync_status,
                case when m.provider_deleted_at is not null then 'This campaign was deleted from Instantly.' else m.error_detail end sync_error,
                count(pe.id) filter(where pe.status='queued' and lm.status='synced' and m.provider_deleted_at is null) queued_emails,
                count(pe.id) filter(where pe.status='queued' and coalesce(lm.status,'')<>'synced' and m.provider_deleted_at is null and (lm.status is not null or not exists(select 1 from public.lead_release_queue q where q.run_id=pe.run_id and q.lead_id=pe.lead_id and q.release_day is null))) not_added_emails,
                count(pe.id) filter(where pe.status in ('sent','sent_test')) sent_emails,
                count(pe.id) filter(where pe.status='failed') failed_emails,
                count(pe.id) filter(where pe.status='pending_review') pending_review_emails,
                count(pe.id) filter(where pe.status='bounced') bounced_emails,
                count(pe.id) filter(where pe.status='cancelled'
                    and lower(coalesce(pe.send_error,'')) not like 'stopped after recipient reply%') cancelled_after_bounce,
                count(pe.id) filter(where pe.status='stopped_reply' or
                    (pe.status='cancelled' and lower(coalesce(pe.send_error,'')) like 'stopped after recipient reply%')) stopped_after_reply_emails
            from public.campaign_runs r join public.campaigns c on c.id=r.campaign_id
            left join public.instantly_campaign_mappings m on m.run_id=r.id
            left join public.personalized_emails pe on pe.run_id=r.id
            left join public.instantly_lead_mappings lm on lm.campaign_mapping_id=m.id and lm.lead_id=pe.lead_id
            where r.id=$1::uuid group by r.id,c.name,m.status,m.error_detail,m.provider_deleted_at""",run_id)
        sync_summary=await conn.fetchrow("""select count(*) total,
                count(*) filter(where status='synced') added,
                count(*) filter(where status='skipped' and (error_detail like
                    'Already present in the Instantly workspace or campaign%' or
                    error_detail like 'Instantly skipped this lead because it already exists in the workspace%')) already_instantly,
                count(*) filter(where status='skipped' and coalesce(error_detail,'') not like
                    'Already present in the Instantly workspace or campaign%' and coalesce(error_detail,'') not like
                    'Instantly skipped this lead because it already exists in the workspace%') other_skipped
            from public.instantly_lead_mappings where campaign_mapping_id=(
                select id from public.instantly_campaign_mappings where run_id=$1::uuid)""",run_id)
        sync_rows=await conn.fetch("""select l.business_name,l.email,l.business_category,lm.status,lm.error_detail
            from public.instantly_lead_mappings lm
            join public.instantly_campaign_mappings m on m.id=lm.campaign_mapping_id
            join public.leads l on l.id=lm.lead_id
            where m.run_id=$1::uuid
            order by case when lm.status='skipped' and (lm.error_detail like
                    'Already present in the Instantly workspace or campaign%' or
                    lm.error_detail like 'Instantly skipped this lead because it already exists in the workspace%') then 0
                when lm.status='skipped' then 1 when lm.status='failed' then 2
                when lm.status='unknown' then 3 when lm.status='pending' then 4 else 5 end,
                l.business_name,l.email limit 25""",run_id)
        category_rows=await conn.fetch("""select coalesce(nullif(trim(l.business_category),''),'Unspecified') business_category,
                count(distinct l.id)::int lead_count,
                count(distinct l.id) filter(where lm.status='skipped')::int skipped_leads,
                count(distinct l.id) filter(where lm.status='skipped' and (lm.error_detail like
                    'Already present in the Instantly workspace or campaign%' or
                    lm.error_detail like 'Instantly skipped this lead because it already exists in the workspace%'))::int already_in_instantly_leads,
                count(pe.id)::int email_tasks,
                count(pe.id) filter(where pe.status='queued' and lm.status='synced' and m.provider_deleted_at is null)::int waiting_emails,
                count(pe.id) filter(where pe.status='queued' and coalesce(lm.status,'')<>'synced' and m.provider_deleted_at is null and (lm.status is not null or not exists(select 1 from public.lead_release_queue q where q.run_id=pe.run_id and q.lead_id=pe.lead_id and q.release_day is null)))::int not_added_emails,
                count(pe.id) filter(where pe.status in ('sent','sent_test'))::int sent_emails
            from public.personalized_emails pe
            join public.leads l on l.id=pe.lead_id
            left join public.instantly_campaign_mappings m on m.run_id=pe.run_id
            left join public.instantly_lead_mappings lm on lm.campaign_mapping_id=m.id and lm.lead_id=pe.lead_id
            where pe.run_id=$1::uuid
            group by 1 order by 1""",run_id)
    if not row: raise HTTPException(status_code=404,detail="Campaign activity was not found.")
    d=dict(row)
    sync_leads=[]
    for item in sync_rows:
        lead=dict(item)
        status=lead["status"]
        detail=lead["error_detail"]
        if status=="synced":
            outcome="added"
            reason="Added to this Instantly campaign."
        elif status=="skipped" and (str(detail or "").startswith("Already present in the Instantly workspace or campaign")
                or str(detail or "").startswith("Instantly skipped this lead because it already exists in the workspace")):
            outcome="already_instantly"
            reason="Already exists in the Instantly workspace or another campaign; skipped to prevent duplicate outreach."
        else:
            outcome=status
            reason=detail
            if status=="skipped" and ("response did not identify the individual reason" in str(detail or "").lower()
                                      or "api did not return a lead-specific reason" in str(detail or "").lower()):
                batch_totals=str(detail).partition("Batch totals:")[2].strip()
                reason=("Instantly skipped this email, but the saved response has no lead-specific reason. "
                        "The batch counters are not per-email causes; an existing workspace/campaign contact is "
                        "possible, but these counters do not confirm it.")
                if batch_totals:
                    reason+=f" Saved batch totals: {batch_totals}"
        sync_leads.append({"business_name":lead["business_name"],"email":lead["email"],
                           "business_category":lead["business_category"] or "Unspecified",
                           "status":outcome,"reason":reason})
    return {"run_id":str(d["id"]),"campaign_id":str(d["campaign_id"]),"batch_id":str(d["batch_id"]),
        "campaign_name":d["name"],"status":d["status"],"total_leads":d["total_leads"],"processed":d["processed"],
        "skipped":d["skipped"],"failed_leads":d["failed"],"created_at":d["created_at"],"finished_at":d["finished_at"],
        **{k:int(d[k] or 0) for k in ("queued_emails","not_added_emails","sent_emails","failed_emails","pending_review_emails","bounced_emails","cancelled_after_bounce","stopped_after_reply_emails")},
        "sync_status":d["sync_status"],"sync_error":d["sync_error"],
        "instantly_added_leads":int(sync_summary["added"] or 0),
        "already_in_instantly_leads":int(sync_summary["already_instantly"] or 0),
        "other_skipped_leads":int(sync_summary["other_skipped"] or 0),
        "instant_sync_lead_total":int(sync_summary["total"] or 0),
        "category_breakdown":[dict(item) for item in category_rows],
        "instantly_leads":sync_leads}


async def get_dashboard_summary(pool, settings, *, activity_days: int=14) -> dict:
    from app.instantly_sync_postgres import load_active_sender_usage

    async with pool.acquire() as conn:
        counts=await conn.fetchrow("""select
            (select count(*) from public.leads) total_leads,
            (select count(*) from public.campaigns) total_campaigns,
            (select count(*) from public.campaigns where status='approved') approved_campaigns,
            (select count(*) from public.personalized_emails where status='pending_review') pending_approvals,
            (select count(*) from public.campaign_runs where status='running') active_runs,
            (select count(*) from public.replies) total_replies,
            (select count(*) from public.replies where status='new') unread_replies,
            (select count(*) from public.instantly_campaign_mappings where instantly_campaign_id is not null and provider_deleted_at is null) instantly_campaigns,
            (select count(*) from public.instantly_lead_mappings lm join public.instantly_campaign_mappings cm on cm.id=lm.campaign_mapping_id where lm.status='synced' and cm.provider_deleted_at is null) instantly_leads_synced,
            (select count(*) from public.instantly_campaign_mappings where status='active' and provider_deleted_at is null) instantly_active_campaigns,
            (select count(*) from public.instantly_campaign_mappings where status='completed' and provider_deleted_at is null) instantly_completed_campaigns,
            (select count(*) from public.personalized_emails where status='queued' and exists(select 1 from public.instantly_campaign_mappings cm join public.instantly_lead_mappings lm on lm.campaign_mapping_id=cm.id and lm.lead_id=personalized_emails.lead_id and lm.status='synced' where cm.run_id=personalized_emails.run_id and cm.provider_deleted_at is null)) queued_not_sent,
            (select count(*) from public.personalized_emails pe where pe.status='queued' and not exists(select 1 from public.lead_release_queue q where q.run_id=pe.run_id and q.lead_id=pe.lead_id and q.release_day is null)
                and not exists(select 1 from public.instantly_campaign_mappings cm where cm.run_id=pe.run_id and cm.provider_deleted_at is not null)
                and not exists(select 1 from public.instantly_campaign_mappings cm join public.instantly_lead_mappings lm on lm.campaign_mapping_id=cm.id and lm.lead_id=pe.lead_id and lm.status='synced' where cm.run_id=pe.run_id and cm.provider_deleted_at is null)) not_added_emails""")
        activity=await conn.fetch("""with days as(select generate_series(current_date-($1::int-1),current_date,'1 day')::date d),
            l as(select created_at::date d,count(*) n from public.leads where created_at>=now()-make_interval(days=>$1) group by 1),
            r as(select received_at::date d,count(*) n from public.replies where received_at>=now()-make_interval(days=>$1) group by 1),
            e as(select coalesce(sent_at,created_at)::date d,count(*) filter(where status in('sent','sent_test')) sent,
                count(*) filter(where status='queued' and exists(select 1 from public.instantly_campaign_mappings cm join public.instantly_lead_mappings lm on lm.campaign_mapping_id=cm.id and lm.lead_id=pe.lead_id and lm.status='synced' where cm.run_id=pe.run_id and cm.provider_deleted_at is null)) queued,
                count(*) filter(where status='queued' and not exists(select 1 from public.lead_release_queue q where q.run_id=pe.run_id and q.lead_id=pe.lead_id and q.release_day is null)
                  and not exists(select 1 from public.instantly_campaign_mappings cm where cm.run_id=pe.run_id and cm.provider_deleted_at is not null)
                  and not exists(select 1 from public.instantly_campaign_mappings cm join public.instantly_lead_mappings lm on lm.campaign_mapping_id=cm.id and lm.lead_id=pe.lead_id and lm.status='synced' where cm.run_id=pe.run_id and cm.provider_deleted_at is null)) not_added
                from public.personalized_emails pe where coalesce(sent_at,created_at)>=now()-make_interval(days=>$1) group by 1),
            b as(select event_at::date d,count(*) n from public.instantly_bounce_events where event_at>=now()-make_interval(days=>$1) group by 1)
            select days.d,coalesce(l.n,0) leads,coalesce(r.n,0) replies,coalesce(e.sent,0) sent,
              coalesce(e.queued,0) queued,coalesce(e.not_added,0) not_added,coalesce(b.n,0) bounced
              from days left join l using(d) left join r using(d) left join e using(d) left join b using(d) order by d""",activity_days)
        statuses=await conn.fetch("select status,count(*)::int n from public.campaigns group by status")
        email_status=await conn.fetch("""select case
                when pe.status='cancelled' and lower(coalesce(pe.send_error,'')) like 'stopped after recipient reply%'
                    then 'stopped_reply'
                when pe.status='queued' and not not exists(select 1 from public.lead_release_queue q where q.run_id=pe.run_id and q.lead_id=pe.lead_id and q.release_day is null) then 'waiting_capacity'
                when pe.status='queued' and not exists(select 1 from public.instantly_campaign_mappings cm
                    join public.instantly_lead_mappings lm on lm.campaign_mapping_id=cm.id
                        and lm.lead_id=pe.lead_id and lm.status='synced'
                    where cm.run_id=pe.run_id and cm.provider_deleted_at is null)
                    then 'not_added'
                else pe.status end status,count(*)::int n from public.personalized_emails pe
            where pe.status<>'queued' or not exists(select 1 from public.instantly_campaign_mappings cm
                where cm.run_id=pe.run_id and cm.provider_deleted_at is not null)
            group by 1""")
        recent=await conn.fetch("""select r.id,r.campaign_id,c.name,r.status,r.total_leads,r.created_at,
            case when m.provider_deleted_at is not null then 'deleted' else coalesce(m.status,'not_started') end sync_status,
            case when m.provider_deleted_at is not null then 'This campaign was deleted from Instantly.' else m.error_detail end sync_error
            from public.campaign_runs r join public.campaigns c on c.id=r.campaign_id
            left join public.instantly_campaign_mappings m on m.run_id=r.id order by r.created_at desc,r.id desc limit 12""")
        bounce=await conn.fetch("""select b.event_key,b.email,b.bounce_type,b.reason,b.step_number,b.email_account,b.event_at,b.match_status,
            l.business_name,c.name campaign_name from public.instantly_bounce_events b
            left join public.leads l on l.id=b.lead_id left join public.campaigns c on c.id=b.campaign_id
            order by b.event_at desc limit 10""")
        bounce_counts=await conn.fetchrow("select count(*) total,count(*) filter(where bounce_type='hard') hard,count(*) filter(where bounce_type='soft') soft,count(*) filter(where bounce_type='unknown') unknown from public.instantly_bounce_events")
        completed=await conn.fetch("""select c.name campaign_name,m.updated_at completed_at from public.instantly_campaign_mappings m
            join public.campaign_runs r on r.id=m.run_id join public.campaigns c on c.id=r.campaign_id
            where m.status='completed' order by m.updated_at desc limit 5""")
        latest_row=recent[0] if recent else None
    recent_runs=[{"run_id":str(x["id"]),"campaign_id":str(x["campaign_id"]),"campaign_name":x["name"],
        "status":x["status"],"total_leads":x["total_leads"],"created_at":x["created_at"],
        "sync_status":x["sync_status"],"sync_error":x["sync_error"]} for x in recent]
    activity_json={"days":[{"date":x["d"],"leads":x["leads"],"replies":x["replies"],"sent":x["sent"],"queued":x["queued"],"not_added":x["not_added"],"bounced":x["bounced"]} for x in activity],
        "campaign_status":[{"status":x["status"],"count":x["n"]} for x in statuses],
        "email_status":[{"status":x["status"],"count":x["n"]} for x in email_status],
        "delivery_totals":{"queued":counts["queued_not_sent"],"not_added":counts["not_added_emails"]}}
    latest=None
    if latest_row: latest=await get_dashboard_run_detail(pool,str(latest_row["id"]))
    waiting_leads = await pool.fetchval("""select count(*) from public.lead_release_queue q
        join public.instantly_campaign_mappings m on m.run_id=q.run_id
        left join public.instantly_lead_mappings lm on lm.campaign_mapping_id=m.id and lm.lead_id=q.lead_id
        where q.release_day is null and m.provider_deleted_at is null
          and m.status <> 'completed' and lm.id is null""")
    capacity=await load_active_sender_usage(pool)
    now=datetime.now(UTC)
    capacity_runs={item["run_id"]:item for campaigns in capacity["by_sender"].values()
        for item in campaigns if item.get("run_id")}
    active_capacity_runs={run_id:item for run_id,item in capacity_runs.items()
        if item.get("capacity_state")=="reserved"
        and (item.get("start_at") is None or item["start_at"]<=now)
        and (item.get("end_at") is None or item["end_at"]>=now)}
    reserved_capacity=sum(int(item.get("reserved_daily_emails") or 0)
        for item in active_capacity_runs.values())
    upcoming_capacity_runs=sorted((item for item in capacity_runs.values()
        if item.get("start_at") is not None and item["start_at"]>now
        and (item.get("end_at") is None or item["end_at"]>=now)),
        key=lambda item:item["start_at"])
    return {**dict(counts),"total_leads":counts["total_leads"],"total_campaigns":counts["total_campaigns"],
        "approved_campaigns":counts["approved_campaigns"],"pending_approvals":counts["pending_approvals"],
        "queued_not_sent":counts["queued_not_sent"],"not_added_emails":counts["not_added_emails"],
        "active_runs":counts["active_runs"],"total_replies":counts["total_replies"],"unread_replies":counts["unread_replies"],
        "instantly_campaigns":counts["instantly_campaigns"],"instantly_leads_synced":counts["instantly_leads_synced"],
        "instantly_active_campaigns":counts["instantly_active_campaigns"],"instantly_completed_campaigns":counts["instantly_completed_campaigns"],
        "instantly_auto_launch_enabled":settings.instantly_auto_launch and settings.send_mode=='live',
        "daily_email_capacity":settings.outreach_daily_email_capacity,
        "reserved_daily_emails":reserved_capacity,
        "remaining_daily_emails":max(0,settings.outreach_daily_email_capacity-reserved_capacity),
        "waiting_capacity_leads":waiting_leads,
        "queued_capacity_runs":capacity["queued_capacity_runs"],
        "upcoming_capacity_runs":[{"campaign_name":item["campaign_name"],
            "start_at":item["start_at"].isoformat(),"timezone":item.get("timezone") or "Europe/London",
            "capacity_state":item["capacity_state"],"provider_status":item.get("status") or "draft_created",
            "estimated_daily_emails":int(item.get("requested_daily_emails") or 0),
            "campaign_daily_cap":int(item.get("campaign_daily_cap") or 0)}
            for item in upcoming_capacity_runs],
        "upcoming_estimated_daily_emails":sum(int(item.get("requested_daily_emails") or 0)
            for item in upcoming_capacity_runs),
        "upcoming_campaign_daily_caps":sum(int(item.get("campaign_daily_cap") or 0)
            for item in upcoming_capacity_runs),
        "activity":activity_json,"latest_run":latest,"recent_runs":recent_runs,
        "recent_completed_campaigns":[dict(x) for x in completed],
        "bounce_activity":{"available":True,"total":bounce_counts["total"],"hard":bounce_counts["hard"],"soft":bounce_counts["soft"],"unknown":bounce_counts["unknown"],"recent":[dict(x) for x in bounce]}}
