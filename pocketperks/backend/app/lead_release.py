"""Reserve first touches and forecast the remaining sequence in UK sending days."""
from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def sending_day(day, allowed):
    while (day.weekday() + 1) % 7 not in allowed:
        day += timedelta(days=1)
    return day


def sequence_dates(start, delays, allowed):
    day = start
    for delay in delays:
        day = sending_day(day + timedelta(days=delay), allowed)
        yield day


def release_count(today, delays, allowed, capacities, loads, starts, target):
    """Each capacity/load pair is an independent workspace, sender or campaign limit."""
    if not delays or not allowed or sending_day(today, allowed) != today:
        return 0
    demand = Counter(sequence_dates(today, delays, allowed))
    limits = [target - starts, capacities[0] // len(delays) - starts]
    for capacity, used in zip(capacities, loads):
        limits.extend((capacity - used[day]) // count for day, count in demand.items())
    return max(0, min(limits))


async def reserve(pool, run_id, candidates, senders, capacity, campaign, target, *, now=None):
    zone = ZoneInfo("Europe/London")
    senders = {address.lower() for address in senders}
    delays = [(int(s["delay_minutes"]) + 1439) // 1440 for s in campaign["steps"]
              if s["trigger_type"] != "after_conversation"]
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("select pg_advisory_xact_lock(hashtext('pocketperks-daily-email-capacity'))")
        now = now or datetime.now(zone)
        today = now.date()
        await conn.executemany("""insert into public.lead_release_queue(run_id,lead_id)
            values($1::uuid,$2::uuid) on conflict do nothing""", [(run_id, key) for key in candidates])
        booked = await conn.fetch("""select lead_id from public.lead_release_queue where run_id=$1::uuid
            and lead_id=any($2::uuid[]) and release_day is not null""", run_id, candidates)
        existing = {str(row["lead_id"]) for row in booked}
        if now < campaign["start_at"] or now >= campaign["end_at"] or not candidates:
            return set()
        allowed = campaign["sending_days"] or [0,1,2,3,4,5,6]
        if (now.weekday() + 1) % 7 not in allowed or now.time() >= campaign["daily_send_end"]:
            return set()
        # Per-lead forecast includes pre-migration campaigns and reservations made
        # by another worker before its provider POST. Confirmed sends anchor later steps.
        rows = await conn.fetch("""select pe.run_id,pe.lead_id,pe.status,pe.sent_at,s.delay_minutes,
                c.sending_days,r.sender_account_emails,q.release_day,lm.synced_at,m.status provider_state
            from public.personalized_emails pe
            join public.campaign_steps s on s.id=pe.step_id
            join public.campaign_runs r on r.id=pe.run_id join public.campaigns c on c.id=r.campaign_id
            left join public.lead_release_queue q on q.run_id=r.id and q.lead_id=pe.lead_id
            left join public.instantly_campaign_mappings m on m.run_id=r.id
            left join public.instantly_lead_mappings lm on lm.campaign_mapping_id=m.id and lm.lead_id=pe.lead_id
            where s.trigger_type <> 'after_conversation' and
              (pe.sent_at >= ($1::date::timestamp at time zone 'Europe/London') or
               ((q.release_day is not null or lm.status in ('synced','unknown'))
                and coalesce(lm.status,'') not in ('skipped','failed')
                and m.provider_deleted_at is null and coalesce(m.status,'') <> 'completed'))
            order by pe.run_id,pe.lead_id,s.step_number""", today)
        loads = [Counter(), Counter(), Counter()]
        prior = None
        for row in rows:
            key = (row["run_id"], row["lead_id"])
            if key != prior:
                prior = key
                day = row["release_day"] or (row["synced_at"].astimezone(zone).date()
                        if row["synced_at"] else today)
            if row["sent_at"]:
                day = row["sent_at"].astimezone(zone).date()
            elif row["status"] in {"queued","approved","generated"}:
                delay = (int(row["delay_minutes"] or 0) + 1439) // 1440
                day = sending_day(max(today, day + timedelta(days=delay)), row["sending_days"] or range(7))
            else:
                continue
            loads[0][day] += 1
            if senders.intersection(str(s).lower() for s in row["sender_account_emails"] or []):
                loads[1][day] += 1
            if str(row["run_id"]) == str(run_id):
                loads[2][day] += 1
        starts = await conn.fetchval("""
            select count(*) from public.lead_release_queue q
            where q.release_day=$1 and not exists (
                select 1 from public.instantly_campaign_mappings m
                join public.instantly_lead_mappings lm on lm.campaign_mapping_id=m.id
                where m.run_id=q.run_id and lm.lead_id=q.lead_id and lm.status='skipped'
            )
        """, today)
        inbox_limits = {a["email"]: a["daily_limit"] for a in capacity["inbox_daily_limits"]}
        ramping = capacity.get("ramping_inboxes", [])
        # Instantly omits its effective ramp limit. Use a local conservative
        # budget of two additional sends per observed working day, bounded by
        # the configured inbox limit and the operator's workspace ceiling.
        await conn.execute("delete from public.release_inbox_budget where not(email=any($1::text[]))",ramping)
        for address in ramping:
            days = await conn.fetchval("""insert into public.release_inbox_budget as b
                (email,last_seen,observed_days) values($1,$2,1)
                on conflict(email) do update set observed_days=case
                    when excluded.last_seen-b.last_seen>3 then 1
                    when excluded.last_seen>b.last_seen then b.observed_days+1 else b.observed_days end,
                    last_seen=greatest(b.last_seen,excluded.last_seen) returning observed_days""",address,today)
            inbox_limits[address] = min(inbox_limits[address], 2 * days)
        limits = [min(capacity["daily_email_capacity"],sum(inbox_limits.values())),
                  sum(inbox_limits.get(sender,0) for sender in senders),
                  int(campaign["daily_email_limit"])]
        slots = release_count(today, delays, allowed, limits, loads, starts, target)
        if not slots:
            return existing
        # Pick only ready leads, oldest run first. Ineligible and paused rows cannot
        # block the workspace queue.
        picked = await conn.fetch("""with next_leads as (
            select q.run_id,q.lead_id from public.lead_release_queue q
            join public.campaign_runs r on r.id=q.run_id
            join public.instantly_campaign_mappings m on m.run_id=q.run_id
            where q.release_day is null and m.status not in ('paused','completed','failed')
            and m.provider_deleted_at is null and $5::timestamptz between r.schedule_start_at and r.schedule_end_at
            and (q.run_id=$1::uuid or not exists(select 1 from public.instantly_lead_mappings lm
                where lm.campaign_mapping_id=m.id and lm.lead_id=q.lead_id and lm.status in ('pending','failed','skipped','synced')))
            and (q.run_id<>$1::uuid or q.lead_id=any($2::uuid[]))
            order by r.created_at,q.queue_order limit $3)
            update public.lead_release_queue q set release_day=$4
            from next_leads n where q.run_id=n.run_id and q.lead_id=n.lead_id
            and q.run_id=$1::uuid returning q.lead_id""",run_id,candidates,slots,today,now)
        return existing | {str(row["lead_id"]) for row in picked}

