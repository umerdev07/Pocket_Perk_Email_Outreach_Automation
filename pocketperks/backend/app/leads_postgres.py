"""Native PostgreSQL persistence for the lead-import workflow."""
import hashlib
import json
import re
from datetime import datetime

from app.automatic_campaign_templates import ensure_template_campaign
from app.campaign_runs_db import _campaign_window_estimate


def lead_template_category(category: str | None) -> str | None:
    """Map known sectors to standard templates and all others to stable custom keys."""
    raw = (category or "").strip()
    text = raw.casefold()
    if any(term in text for term in ("beauty", "salon", "aesthetic", "skin clinic", "nail")):
        return "salon"
    if any(term in text for term in ("pub", "freehouse", "free house", "ale house", "micropub", "tavern", "inn")):
        return "pub"
    if any(term in text for term in ("café", "cafe", "coffee shop", "coffeehouse", "coffee house", "coffee bar")):
        return "cafe"
    if not raw:
        return "custom:unspecified"
    slug = re.sub(r"[^a-z0-9]+", "-", raw.casefold()).strip("-") or "business"
    suffix = hashlib.sha1(raw.casefold().encode("utf-8")).hexdigest()[:8]
    return f"custom:{slug[:48]}-{suffix}"


async def existing_values(pool, emails: set[str], domains: set[str]) -> tuple[set[str], set[str]]:
    if not emails and not domains:
        return set(), set()
    rows = await pool.fetch(
        "select email, domain from public.leads where email = any($1::text[]) or domain = any($2::text[])",
        sorted(emails), sorted(domains),
    )
    return ({row["email"].lower() for row in rows if row["email"]},
            {row["domain"].lower() for row in rows if row["domain"]})


async def suppressed_emails(pool, emails: set[str]) -> set[str]:
    if not emails:
        return set()
    rows = await pool.fetch(
        "select email from public.email_suppressions where active and email = any($1::text[])",
        sorted(emails),
    )
    return {row["email"].lower() for row in rows}


async def _queue_automatic_personalization(connection, batch_id: str) -> list[dict]:
    imported = await connection.fetch(
        "select id,business_category from public.leads where batch_id=$1::uuid", batch_id)
    leads_by_category: dict[str, dict] = {}
    for lead in imported:
        category_label = str(lead["business_category"] or "").strip()
        template_category = lead_template_category(category_label)
        if template_category is None:
            continue
        standard = template_category in {"cafe", "pub", "salon"}
        filter_category = template_category if standard else category_label
        display_label = ({"cafe": "cafe", "pub": "pub", "salon": "beauty salon"}.get(template_category)
                         if standard else category_label or "general business")
        group = leads_by_category.setdefault(template_category, {
            "lead_ids": [], "filter_category": filter_category, "display_label": display_label})
        group["lead_ids"].append(str(lead["id"]))

    queued = []
    for template_category, group in leads_by_category.items():
        template_id, _created = await ensure_template_campaign(
            connection, template_category, group["display_label"])
        eligible_id = await connection.fetchval(
            """select c.id from public.campaigns c where c.id=$1::uuid
                 and exists(select 1 from public.campaign_steps s where s.campaign_id=c.id)
                 and not exists(select 1 from public.campaign_steps s
                   left join public.generic_drafts d on d.step_id=s.id
                   where s.campaign_id=c.id and (d.id is null or d.status<>'approved'))
                 and not exists(select 1 from public.campaign_runs r
                   where r.campaign_id=c.id and r.batch_id=$2::uuid and r.draft_only)
               limit 1""", template_id, batch_id)
        if eligible_id is None:
            continue
        campaign = await connection.fetchrow(
            """select c.id,c.start_at,c.end_at,c.timezone,c.daily_send_start,c.daily_send_end,
                      c.sending_days,c.daily_email_limit,
                      coalesce(jsonb_agg(jsonb_build_object('step_number',s.step_number,
                        'delay_days',s.delay_days,'delay_minutes',s.delay_minutes,
                        'trigger_type',s.trigger_type) order by s.step_number)
                        filter(where s.id is not null),'[]'::jsonb) as campaign_steps
                 from public.campaigns c left join public.campaign_steps s on s.campaign_id=c.id
                where c.id=$1::uuid group by c.id""", template_id)
        daily_limit = max(1, int(campaign["daily_email_limit"] or 100)) if campaign else 100
        estimate = _campaign_window_estimate(
            dict(campaign), len(group["lead_ids"]), [{"daily_limit": daily_limit, "sending_gap": 0}]
        ) if campaign else None
        if estimate is None or estimate.get("too_long"):
            raise RuntimeError("Could not calculate a valid campaign start and end window for the imported lead batch.")
        schedule_start = datetime.fromisoformat(estimate["recommended_start_at"].replace("Z", "+00:00"))
        schedule_end = datetime.fromisoformat(estimate["recommended_end_at"].replace("Z", "+00:00"))
        row = await connection.fetchrow(
            """insert into public.campaign_runs
                 (campaign_id,batch_id,status,total_leads,draft_only,lead_category,template_category,
                  schedule_start_at,schedule_end_at)
               values($1::uuid,$2::uuid,'running',$3,true,$4,$5,$6::timestamptz,$7::timestamptz)
               returning id,status,total_leads""",
            template_id, batch_id, len(group["lead_ids"]), group["filter_category"], template_category,
            schedule_start, schedule_end)
        queued.append({"run_id": str(row["id"]), "category": template_category,
                       "status": row["status"], "lead_count": row["total_leads"],
                       "schedule_start_at": schedule_start, "schedule_end_at": schedule_end,
                       "timezone": campaign["timezone"]})
    return queued


async def queue_automatic_personalization_for_batch(pool, batch_id: str) -> list[dict]:
    """Idempotently start draft-only personalization for an already imported batch."""
    async with pool.acquire() as connection:
        async with connection.transaction():
            return await _queue_automatic_personalization(connection, batch_id)


async def persist_import(pool, file_name: str, rows: list[dict], counts: dict) -> str:
    rejected = [{"row": index, "status": row["status"],
                 "data": {key: value for key, value in row.items() if key != "status"}}
                for index, row in enumerate(rows, start=2)
                if row["status"] in ("duplicate", "invalid", "rejected")]
    async with pool.acquire() as connection:
        async with connection.transaction():
            batch_id = await connection.fetchval(
                """insert into public.lead_batches
                   (file_name,total_rows,imported_count,duplicate_count,invalid_count,rejected_count,suppressed_count,reject_log)
                   values ($1,$2,$3,$4,$5,$6,$7,$8::jsonb) returning id""",
                file_name, len(rows), counts["imported"], counts["duplicate"], counts["invalid"],
                counts["rejected"], counts.get("suppressed", 0), rejected,
            )
            accepted = [row for row in rows if row["status"] == "imported"]
            await connection.executemany(
                """insert into public.leads
                   (batch_id,first_name,contact_role,business_name,business_category,email,phone,website,domain,city,full_address,
                    lead_source_url,email_source_url,verification_result,verification_tool,legal_form_subscriber_type,
                    personalization_evidence,quality_flags)
                   values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)""",
                [(batch_id, row.get("first_name") or None, row.get("contact_role") or None,
                  row["business_name"], row["business_category"],
                  row["email"], row["phone"], row["website"], row["domain"], row["city"], row["full_address"],
                  row.get("lead_source_url", ""), row["email_source_url"], row["verification_result"],
                  row["verification_tool"], row.get("legal_form_subscriber_type", ""),
                  row.get("personalization_evidence", ""), row["quality_flags"])
                 for row in accepted],
            )
            # Queue one draft-only personalization run per imported category.
            await _queue_automatic_personalization(connection, str(batch_id))
    return str(batch_id)


async def auto_draft_run_summary(pool, batch_id: str) -> dict:
    rows = await pool.fetch("""select r.id,r.campaign_id,r.lead_category,r.template_category,r.status,r.total_leads,
        r.schedule_start_at,r.schedule_end_at,c.name campaign_name,c.timezone
        from public.campaign_runs r join public.campaigns c on c.id=r.campaign_id
        where r.batch_id=$1::uuid and r.draft_only order by r.created_at,r.id""", batch_id)
    ready = {row["template_category"] for row in rows}
    leads = await pool.fetch("select business_category,count(*)::int amount from public.leads where batch_id=$1::uuid group by business_category", batch_id)
    unmatched: dict[tuple[str, str], int] = {}
    for lead in leads:
        label = str(lead["business_category"] or "Unspecified")
        category = lead_template_category(lead["business_category"])
        if category not in ready:
            reason = "template_not_found_or_not_ready" if category else "category_not_mapped"
            unmatched[(label, reason)] = unmatched.get((label, reason), 0) + int(lead["amount"])
    return {"runs": [{"run_id": str(row["id"]), "campaign_id": str(row["campaign_id"]),
            "category": row["template_category"], "campaign_name": row["campaign_name"],
                       "status": row["status"], "lead_count": row["total_leads"],
                       "schedule_start_at": row["schedule_start_at"],
                       "schedule_end_at": row["schedule_end_at"], "timezone": row["timezone"]} for row in rows],
            "unmatched_categories": [{"business_category": label, "lead_count": count, "reason": reason}
                                     for (label, reason), count in unmatched.items()]}


async def list_batches(pool) -> list[dict]:
    rows = await pool.fetch("""select id,file_name,imported_count,suppressed_count,created_at
                              from public.lead_batches order by created_at desc,id desc""")
    return [dict(row) for row in rows]


async def delivery_progress(pool) -> dict:
    """Summarize the latest imported batch across campaign, personalization, and provider sync."""
    batch = await pool.fetchrow("""select id,file_name,imported_count,created_at
        from public.lead_batches order by created_at desc,id desc limit 1""")
    if not batch:
        return {"batch": None}
    batch_id = str(batch["id"])
    run = await pool.fetchrow("""select count(*)::int run_count,
        coalesce(sum(r.total_leads),0)::int assigned_leads,
        coalesce(sum(r.processed),0)::int processed_leads,
        coalesce(sum(r.failed),0)::int failed_leads,
        bool_or(r.status='running') as running,
        bool_or(r.status='failed') as failed,
        bool_and(r.draft_only) as draft_only,
        coalesce(sum(step_counts.steps*r.total_leads),0)::int email_target,
        coalesce(sum(r.total_leads) filter(where not r.draft_only or exists(
          select 1 from public.instantly_campaign_mappings cm where cm.run_id=r.id)),0)::int sync_target,
        (select count(*)::int from public.personalized_emails pe
          join public.campaign_runs er on er.id=pe.run_id where er.batch_id=$1::uuid) as emails_generated
        from public.campaign_runs r
        left join lateral (select count(*)::int steps from public.campaign_steps s
          where s.campaign_id=r.campaign_id) step_counts on true
        where r.batch_id=$1::uuid""", batch_id)
    sync = await pool.fetchrow("""select count(*)::int total,
        count(*) filter(where lm.status='synced')::int synced,
        count(*) filter(where lm.status='pending' or lm.status='unknown')::int pending,
        count(*) filter(where lm.status='failed' or lm.status='skipped')::int attention,
        count(distinct cm.run_id) as campaign_count,
        count(distinct cm.run_id) filter(where cm.status='active')::int active_campaigns,
        count(distinct cm.run_id) filter(where cm.status='scheduled')::int scheduled_campaigns
        from public.instantly_campaign_mappings cm
        join public.campaign_runs r on r.id=cm.run_id
        join public.instantly_lead_mappings lm on lm.campaign_mapping_id=cm.id
        where r.batch_id=$1::uuid""", batch_id)
    result = {"id": batch_id, "file_name": batch["file_name"], "imported_count": batch["imported_count"],
        "created_at": batch["created_at"], **dict(run), "sync": dict(sync)}
    return {"batch": result}


async def batch_details(pool, batch_id: str, *, view: str, limit: int, offset: int) -> dict:
    batch = await pool.fetchrow("""select id,file_name,total_rows,imported_count,duplicate_count,
        invalid_count,rejected_count,suppressed_count,reject_log,created_at
        from public.lead_batches where id=$1::uuid""", batch_id)
    if batch is None:
        raise LookupError("Import batch not found.")
    batch = dict(batch)
    if view == "not_imported":
        rows = batch["reject_log"] or []
        total = len(rows)
        page = rows[offset:offset + limit]
    else:
        total = await pool.fetchval("select count(*) from public.leads where batch_id=$1::uuid", batch_id)
        records = await pool.fetch("""select l.id,l.business_name,l.first_name,l.business_category,l.email,l.phone,l.website,
            contact_role,domain,city,full_address,lead_source_url,email_source_url,verification_result,
            verification_tool,legal_form_subscriber_type,personalization_evidence,quality_flags,
            count(distinct pe.step_id)::int as emails_generated,
            coalesce(max(target.step_count),0)::int as emails_expected,
            bool_or(lm.status='synced') as instantly_synced,
            bool_or(lm.status in ('failed','skipped')) as instantly_attention
            from public.leads l
            left join public.campaign_runs r on r.batch_id=l.batch_id and (
              (r.template_category='cafe' and (lower(coalesce(l.business_category,'')) like '%cafe%' or lower(coalesce(l.business_category,'')) like '%café%' or lower(coalesce(l.business_category,'')) like '%coffee%')) or
              (r.template_category='pub' and (lower(coalesce(l.business_category,'')) like '%pub%' or lower(coalesce(l.business_category,'')) like '%freehouse%' or lower(coalesce(l.business_category,'')) like '%free house%' or lower(coalesce(l.business_category,'')) like '%ale house%' or lower(coalesce(l.business_category,'')) like '%micropub%' or lower(coalesce(l.business_category,'')) like '%tavern%' or lower(coalesce(l.business_category,'')) like '%inn%')) or
              (r.template_category='salon' and (lower(coalesce(l.business_category,'')) like '%beauty%' or lower(coalesce(l.business_category,'')) like '%salon%' or lower(coalesce(l.business_category,'')) like '%aesthetic%' or lower(coalesce(l.business_category,'')) like '%skin clinic%' or lower(coalesce(l.business_category,'')) like '%nail%')) or
              (r.template_category like 'custom:%' and lower(coalesce(r.lead_category,''))=lower(coalesce(l.business_category,'')))
            )
            left join public.personalized_emails pe on pe.run_id=r.id and pe.lead_id=l.id
            left join lateral (select count(*)::int step_count from public.campaign_steps s where s.campaign_id=r.campaign_id) target on true
            left join public.instantly_campaign_mappings cm on cm.run_id=r.id
            left join public.instantly_lead_mappings lm on lm.campaign_mapping_id=cm.id and lm.lead_id=l.id
            where l.batch_id=$1::uuid
            group by l.id order by l.created_at,l.id limit $2 offset $3""",
            batch_id, limit, offset)
        page = [dict(row) for row in records]
    batch.pop("reject_log", None)
    return {"batch": batch, "view": view, "rows": page, "total": total, "limit": limit,
            "offset": offset, "has_more": offset + len(page) < total}


async def batch_report(pool, batch_id: str, limit: int) -> dict:
    batch = await pool.fetchrow("""select id,file_name,total_rows,imported_count,duplicate_count,
        invalid_count,rejected_count,suppressed_count,reject_log,created_at
        from public.lead_batches where id=$1::uuid""", batch_id)
    if batch is None:
        raise LookupError("Import batch not found.")
    rows = await pool.fetch("""select business_name,business_category,email,city,verification_result,quality_flags
        from public.leads where batch_id=$1::uuid order by created_at limit $2""", batch_id, limit)
    data = dict(batch)
    data.pop("reject_log", None)
    leads = [dict(row) for row in rows]
    return {"batch": data, "leads": leads, "shown": len(leads)}


async def personalized_emails_for_batch_lead(pool, batch_id: str, lead_id: str) -> dict:
    lead = await pool.fetchrow("""select id,batch_id,business_name,first_name,business_category,email,city,website
        from public.leads where id=$1::uuid and batch_id=$2::uuid""", lead_id, batch_id)
    if lead is None:
        raise LookupError("Lead not found in this import batch.")
    rows = await pool.fetch("""select e.id,e.lead_id,e.campaign_id,e.step_id,e.run_id,e.subject,e.body,e.status,
        e.risk_level,e.risk_reason,e.created_at,c.name as campaign_name,s.step_number,s.context
        from public.personalized_emails e
        join public.campaign_runs r on r.id=e.run_id
        join public.campaigns c on c.id=e.campaign_id
        join public.campaign_steps s on s.id=e.step_id
        where r.batch_id=$1::uuid and e.lead_id=$2::uuid
        order by c.name,s.step_number,e.created_at desc limit 1000""", batch_id, lead_id)
    items = []
    for row in rows:
        item = dict(row)
        item["campaign"] = {"id": str(item["campaign_id"]), "name": item.pop("campaign_name")}
        item["step"] = {"id": str(item["step_id"]), "step_number": item.pop("step_number"),
                        "context": item.pop("context")}
        item["id"] = str(item["id"])
        item["lead_id"] = str(item["lead_id"])
        item["campaign_id"] = str(item["campaign_id"])
        item["step_id"] = str(item["step_id"])
        item["run_id"] = str(item["run_id"])
        items.append(item)
    return {"lead": dict(lead), "items": items}


async def cleanup_preview(pool, batch_id: str) -> dict:
    result = await pool.fetchval("select public.preview_lead_batch_cleanup($1::uuid)", batch_id)
    if isinstance(result, str):
        result = json.loads(result)
    if not result or result.get("found") is not True:
        raise LookupError("Import batch not found.")
    return result


async def delete_batch(pool, batch_id: str) -> None:
    result = await pool.fetchval("select public.delete_lead_batch_and_related_data($1::uuid)", batch_id)
    if isinstance(result, str):
        result = json.loads(result)
    reason = (result or {}).get("reason")
    if reason == "not_found":
        raise LookupError("Lead batch not found.")
    if reason == "active_run":
        raise RuntimeError("This batch has a campaign run in progress. Wait for it to finish before deleting.")
    if reason == "active_provider_campaign":
        raise RuntimeError("An Instantly campaign linked to this batch is still active. Pause or stop it before cleaning this activity.")
    if (result or {}).get("deleted") is not True:
        raise RuntimeError("Could not confirm lead batch cleanup.")
