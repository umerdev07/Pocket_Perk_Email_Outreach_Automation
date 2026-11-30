import pytest

from app.instantly_sync_service import _rank_sending_accounts, build_campaign_payload, build_lead_payload


def test_automatic_sender_selection_prefers_an_inbox_not_already_running_a_campaign():
    accounts = [
        {"email": "busy@example.co.uk", "daily_limit": 100, "status": "active"},
        {"email": "free@example.co.uk", "daily_limit": 50, "status": "active"},
    ]
    usage = {"by_sender": {"busy@example.co.uk": [
        {"status": "active", "capacity_state": "reserved", "reserved_daily_emails": 10},
    ]}}

    ranked = _rank_sending_accounts(accounts, usage)

    assert [account["email"] for account in ranked] == ["free@example.co.uk", "busy@example.co.uk"]


def approved_step(number: int) -> dict:
    return {
        "step_number": number,
        "draft": {"status": "approved"},
    }


def test_campaign_payload_uses_uk_dates_and_keeps_provider_campaign_inactive():
    campaign = {
        "name": "PocketPerks dummy recipient test",
        "start_at": "2026-11-05T00:30:00+00:00",
        "end_at": "2026-11-05T23:00:00+00:00",
        "timezone": "Europe/London",
        "daily_send_start": "09:00",
        "daily_send_end": "23:59",
    }

    payload = build_campaign_payload(campaign, [approved_step(1), approved_step(2)],
                                     schedule_timezone_name="Europe/Isle_of_Man")

    assert payload["campaign_schedule"]["start_date"] == "2026-11-05"
    assert payload["campaign_schedule"]["end_date"] == "2026-11-05"
    # Use Instantly's accepted UK-equivalent timezone for UK campaign rows.
    assert payload["campaign_schedule"]["schedules"][0]["timezone"] == "Europe/Isle_of_Man"
    assert payload["campaign_schedule"]["schedules"][0]["timing"] == {"from": "09:00", "to": "23:30"}
    # A step's saved wait is applied after the previous email in the provider sequence.
    assert payload["sequences"][0]["steps"][0]["delay"] == 3
    assert payload["sequences"][0]["steps"][0]["delay_unit"] == "days"
    assert payload["sequences"][0]["steps"][1]["delay"] == 0
    assert payload["sequences"][0]["steps"][1]["delay_unit"] == "days"
    assert "status" not in payload
    assert "activate" not in payload


def test_campaign_payload_converts_utc_to_bst_date_boundary():
    campaign = {
        "name": "UK summer-time test",
        "start_at": "2026-07-10T23:30:00+00:00",
        "end_at": "2026-07-11T22:30:00+00:00",
        "timezone": "Europe/London",
    }

    payload = build_campaign_payload(campaign, [approved_step(1)],
                                     schedule_timezone_name="Europe/Isle_of_Man")

    # Both UTC timestamps fall on July 11 in Europe/London (BST, UTC+1).
    assert payload["campaign_schedule"]["start_date"] == "2026-07-11"
    assert payload["campaign_schedule"]["end_date"] == "2026-07-11"


def test_pakistan_test_timezone_sets_provider_timezone_and_local_dates():
    campaign = {
        "name": "Pakistan timezone test",
        "start_at": "2026-11-05T00:30:00+00:00",
        "end_at": "2026-11-05T23:00:00+00:00",
        "timezone": "Europe/London",
        "daily_send_start": "09:00",
        "daily_send_end": "23:59",
    }

    payload = build_campaign_payload(campaign, [approved_step(1)],
                                     schedule_timezone_name="Asia/Karachi")
    schedule = payload["campaign_schedule"]
    assert schedule["start_date"] == "2026-11-05"
    assert schedule["end_date"] == "2026-11-06"
    assert schedule["schedules"][0]["timezone"] == "Asia/Karachi"
    assert schedule["schedules"][0]["timing"] == {"from": "09:00", "to": "23:30"}


def test_paced_campaign_keeps_daily_window_without_a_stop_date():
    campaign = {
        "name": "Paced local business run",
        "start_at": "2026-11-30T04:00:00+00:00",
        "end_at": "2026-12-09T18:30:00+00:00",
        "timezone": "Asia/Karachi",
        "daily_send_start": "09:00",
        "daily_send_end": "23:30",
    }

    payload = build_campaign_payload(campaign, [approved_step(1)], paced_release=True)

    assert payload["campaign_schedule"]["start_date"] == "2026-11-30"
    assert payload["campaign_schedule"]["end_date"] is None
    assert payload["campaign_schedule"]["schedules"][0]["timing"] == {
        "from": "09:00", "to": "23:30"
    }


def test_daily_window_times_align_to_half_hour_without_expanding_window():
    campaign = {
        "name": "Half-hour picker test",
        "start_date": "2026-11-05",
        "end_date": "2026-11-05",
        "daily_send_start": "09:15",
        "daily_send_end": "23:59",
    }

    payload = build_campaign_payload(campaign, [approved_step(1)])

    assert payload["campaign_schedule"]["schedules"][0]["timing"] == {
        "from": "09:30", "to": "23:30"
    }


def test_campaign_payload_refuses_any_unapproved_step():
    with pytest.raises(ValueError, match="approved generic draft"):
        build_campaign_payload(
            {"name": "Test", "start_date": "2026-11-05", "end_date": "2026-11-05"},
            [{"step_number": 1, "draft": {"status": "generated"}}],
        )


def test_sync_recovery_preserves_legacy_campaign_followup_delay():
    payload = build_campaign_payload(
        {"name": "Legacy campaign", "start_date": "2026-11-05", "end_date": "2026-11-10"},
        [approved_step(1), {**approved_step(2), "delay_minutes": 240}],
    )
    assert payload["sequences"][0]["steps"][0]["delay"] == 4
    assert payload["sequences"][0]["steps"][0]["delay_unit"] == "hours"


def test_close_loop_keeps_its_day_fifteen_timing():
    payload = build_campaign_payload(
        {"name": "Test", "start_date": "2026-11-05", "end_date": "2026-11-30"},
        [
            approved_step(1),
            {**approved_step(2), "delay_minutes": 4320},
            {**approved_step(3), "delay_minutes": 12 * 1440, "trigger_type": "close_loop"},
        ],
    )
    assert payload["sequences"][0]["steps"][0]["delay"] == 3
    assert payload["sequences"][0]["steps"][1]["delay"] == 12
    assert payload["sequences"][0]["steps"][2]["delay"] == 0


def test_lead_payload_maps_reviewed_personalized_email_variables():
    result = build_lead_payload(
        {"email": "owner@example.co.uk", "business_name": "Example Cafe", "website": "https://example.co.uk"},
        [{"step_number": 1, "status": "queued", "subject": "Hello Example Cafe", "body": "A short intro."}],
    )

    assert result["email"] == "owner@example.co.uk"
    assert result["custom_variables"] == {
        "pp_email_1_subject": "Hello Example Cafe",
        "pp_email_1_body": "A short intro.\n\nBest,\nThe PocketPerks Team\nPocketPerks | VenturesSky Ltd\nhttps://pocketperks.co.uk\n\nIf you would rather not hear from us, just reply 'no thanks'.",
        "pp_business_name": "Example Cafe",
    }
