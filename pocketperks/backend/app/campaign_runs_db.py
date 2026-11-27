"""PostgreSQL persistence facade for campaign runs."""

import math
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.config import Settings


def _campaign_window_estimate(campaign: dict, total_leads: int, sender_accounts: list[dict],
                              now: datetime | None = None) -> dict | None:
    """Move stale/out-of-window starts forward and estimate a feasible end date."""
    try:
        configured_start = datetime.fromisoformat(str(campaign["start_at"]).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(campaign["end_at"]).replace("Z", "+00:00"))
        if configured_start.tzinfo is None or end.tzinfo is None or end <= configured_start:
            return None
        zone = ZoneInfo(str(campaign.get("timezone") or "UTC"))
        local_start, local_end = configured_start.astimezone(zone), end.astimezone(zone)
        current = (now or datetime.now(UTC))
        if current.tzinfo is None:
            return None
        local_now = current.astimezone(zone)
        if local_now.second or local_now.microsecond:
            local_now += timedelta(minutes=1)
        local_now = local_now.replace(second=0, microsecond=0)
        daily_start = str(campaign.get("daily_send_start") or "09:00")[:5]
        daily_end = str(campaign.get("daily_send_end") or "17:00")[:5]
        start_hour, start_min = (int(part) for part in daily_start.split(":"))
        end_hour, end_min = (int(part) for part in daily_end.split(":"))
        daily_start_time = time(start_hour, start_min)
        daily_end_time = time(end_hour, end_min)
        window_minutes = end_hour * 60 + end_min - (start_hour * 60 + start_min)
        if window_minutes <= 0:
            return None
        allowed_weekdays = {(int(day) - 1) % 7 for day in (campaign.get("sending_days") or [1, 2, 3, 4, 5])}
        if not allowed_weekdays:
            return None

        candidate = max(local_start, local_now).replace(second=0, microsecond=0)
        while True:
            candidate_time = candidate.timetz().replace(tzinfo=None)
            if candidate.weekday() not in allowed_weekdays:
                candidate = datetime.combine(candidate.date() + timedelta(days=1), daily_start_time, zone)
                continue
            if candidate_time < daily_start_time:
                candidate = datetime.combine(candidate.date(), daily_start_time, zone)
                continue
            if candidate_time >= daily_end_time:
                candidate = datetime.combine(candidate.date() + timedelta(days=1), daily_start_time, zone)
                continue
            break
        effective_start = candidate
        steps = sorted(campaign.get("campaign_steps") or [], key=lambda row: row.get("step_number", 0))
        steps = [step for step in steps if step.get("trigger_type", "scheduled") != "after_conversation"]
        if not steps:
            return None
        followup_days = sum(math.ceil(max(0, int(step.get("delay_minutes") if step.get("delay_minutes") is not None
                    else (step.get("delay_days") or 0) * 1440)) / 1440) for step in steps[1:])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    capacity = 0
    for account in sender_accounts:
        try:
            limit, gap = int(float(account.get("daily_limit"))), float(account.get("sending_gap") or 0)
        except (TypeError, ValueError):
            continue
        if limit > 0:
            capacity += max(1, min(limit, math.floor(window_minutes / gap) if gap > 0 else limit))
    if capacity <= 0:
        return None
    campaign_daily_limit = int(campaign.get("daily_email_limit") or 0)
    if campaign_daily_limit > 0:
        capacity = min(capacity, campaign_daily_limit)
    windows = max(1, math.ceil(total_leads * len(steps) / capacity))
    # Follow-up delays overlap with the daily sending windows; add the sequence
    # span and the volume capacity as parallel constraints, not serial durations.
    required_windows, required_days = windows + 1, max(1, followup_days + 1)
    candidate = datetime.combine(effective_start.date(), daily_end_time, zone)
    while True:
        days = (candidate.date() - effective_start.date()).days + 1
        allowed = sum((effective_start.date() + timedelta(days=n)).weekday() in allowed_weekdays for n in range(max(0, days)))
        if days >= required_days and allowed >= required_windows and candidate.weekday() in allowed_weekdays:
            break
        candidate += timedelta(days=1)
        if (candidate.date() - effective_start.date()).days > 730:
            return {"required_days": required_days, "available_days": 730, "sending_windows": windows,
                    "recommended_start_at": effective_start.isoformat(), "recommended_end_at": None,
                    "too_short": True, "too_long": True}
    available_days = max(0, (local_end.date() - effective_start.date()).days + 1)
    available_windows = sum((effective_start.date() + timedelta(days=n)).weekday() in allowed_weekdays
                            for n in range(max(0, available_days)))
    return {"required_days": required_days, "available_days": available_days, "sending_windows": windows,
            "recommended_start_at": effective_start.isoformat(),
            "recommended_end_at": candidate.isoformat(),
            "start_adjusted": effective_start != local_start, "too_short": candidate > local_end}


def _require_pool(pool):
    if pool is None:
        raise HTTPException(status_code=503, detail="PostgreSQL is unavailable.")
    return pool


async def start_campaign_run(settings: Settings, campaign_id: str, batch_id: str,
                             sender_emails: list[str] | None = None,
                             sender_accounts: list[dict] | None = None, pool=None,
                             daily_capacity: int | None = None) -> dict:
    from app.campaign_runs_postgres import start_campaign_run as fn
    return await fn(_require_pool(pool), campaign_id, batch_id, sender_emails,
                    sender_accounts, daily_capacity if daily_capacity is not None
                    else settings.outreach_daily_email_capacity)


async def get_campaign_run(settings: Settings, run_id: str, pool=None) -> dict | None:
    from app.campaign_runs_postgres import get_campaign_run as fn
    return await fn(_require_pool(pool), run_id)


async def get_campaign_run_instantly_status(settings: Settings, run_id: str, pool=None) -> dict:
    from app.campaign_runs_postgres import get_campaign_run_instantly_status as fn
    return await fn(_require_pool(pool), run_id)
