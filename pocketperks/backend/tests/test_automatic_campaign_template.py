from app.automatic_campaign_templates import (
    GENERIC_TEMPLATE_CATEGORY, _STEPS, ensure_template_campaign,
)
from app.instantly_sync_service import build_campaign_payload


class TemplateConnection:
    def __init__(self, existing=None):
        self.executed = []
        self.inserted = []
        self.existing = existing

    async def execute(self, query, *args):
        self.executed.append((query, args))

    async def fetchrow(self, query, *args):
        return self.existing

    async def fetchval(self, query, *args):
        self.inserted.append((query, args))
        return f"id-{len(self.inserted)}"


def test_new_automatic_template_has_five_steps_and_uk_schedule():
    connection = TemplateConnection()
    # The fake connection completes every await immediately; no event loop or
    # external database is needed for this template contract test.
    operation = ensure_template_campaign(connection, GENERIC_TEMPLATE_CATEGORY, "local business")
    try:
        operation.send(None)
    except StopIteration as result:
        campaign_id, created = result.value
    else:
        raise AssertionError("The fake connection unexpectedly yielded")

    assert created is True
    assert campaign_id == "id-1"
    assert len(_STEPS) == 5
    assert [step[1] for step in _STEPS] == [0, 4320, 5760, 8640, 10080]
    assert "politely close the sequence" in _STEPS[-1][0]
    assert "verified business detail" in _STEPS[0][0]
    assert "hypothetical reward" in _STEPS[1][0]
    assert "QR sign" in _STEPS[2][0]
    assert "free plan" in _STEPS[3][0]
    assert "values($1,5" in connection.inserted[0][0]
    assert "Europe/London" in connection.inserted[0][0]
    assert len(connection.inserted) == 6  # Campaign plus five steps.
    assert len([q for q, _ in connection.executed if "generic_drafts" in q]) == 5

    steps = [
        {"step_number": index, "delay_minutes": step[1],
         "draft": {"status": "approved"}}
        for index, step in enumerate(_STEPS, 1)
    ]
    payload = build_campaign_payload(
        {"name": "UK test", "start_at": "2026-07-10T23:30:00+00:00",
         "end_at": "2026-07-20T22:30:00+00:00", "timezone": "Europe/London",
         "daily_send_start": "09:00", "daily_send_end": "23:30"},
        steps, schedule_timezone_name="Europe/Isle_of_Man", paced_release=True,
    )
    assert payload["campaign_schedule"]["start_date"] == "2026-07-11"
    assert payload["campaign_schedule"]["schedules"][0]["timezone"] == "Europe/Isle_of_Man"
    assert len(payload["sequences"][0]["steps"]) == 5


def test_existing_automatic_template_refreshes_copy_and_context_for_future_runs():
    connection = TemplateConnection(existing={"id": "existing-template", "total_emails": 5})
    operation = ensure_template_campaign(connection, GENERIC_TEMPLATE_CATEGORY, "local business")
    try:
        operation.send(None)
    except StopIteration as result:
        campaign_id, created = result.value
    else:
        raise AssertionError("The fake connection unexpectedly yielded")

    assert campaign_id == "existing-template"
    assert created is False
    step_updates = [(query, args) for query, args in connection.executed if "update public.campaign_steps" in query]
    draft_updates = [(query, args) for query, args in connection.executed if "update public.generic_drafts" in query]
    assert len(step_updates) == 5
    assert len(draft_updates) == 5
    assert any("update public.campaigns set instructions" in query
               and "five-email sequence" in args[1] for query, args in connection.executed)
    assert step_updates[2][1][2:4] == (_STEPS[2][0], _STEPS[2][1])
    assert draft_updates[2][1][2:] == (_STEPS[2][2], _STEPS[2][3])
