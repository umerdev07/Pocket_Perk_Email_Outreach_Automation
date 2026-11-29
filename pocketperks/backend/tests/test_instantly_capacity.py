from app.config import Settings
from app.instantly_capacity import get_workspace_capacity


def test_capacity_reports_configured_max_and_ramp_status_without_claiming_effective_cap():
    settings = Settings(_env_file=None, outreach_daily_email_capacity=0)
    accounts = [
        {"email": "one@example.test", "status": 1, "daily_limit": 50, "enable_slow_ramp": True},
        {"email": "two@example.test", "status": "active", "daily_limit": 40, "enable_slow_ramp": False},
    ]

    result = get_workspace_capacity(settings, accounts)

    assert result["daily_email_capacity"] == 90
    assert result["daily_email_capacity_is_configured_maximum"] is True
    assert result["effective_daily_email_capacity"] is None
    assert result["ramp_status_available"] is True
    assert result["ramp_enabled_inbox_count"] == 1


def test_capacity_marks_ramp_status_unavailable_when_provider_omits_toggle():
    settings = Settings(_env_file=None, outreach_daily_email_capacity=0)
    accounts = [{"email": "one@example.test", "status": 1, "daily_limit": 50}]

    result = get_workspace_capacity(settings, accounts)

    assert result["daily_email_capacity"] == 50
    assert result["ramp_status_available"] is False
    assert result["ramp_enabled_inbox_count"] == 0
