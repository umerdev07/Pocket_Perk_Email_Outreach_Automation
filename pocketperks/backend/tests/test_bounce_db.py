from datetime import UTC, datetime

from app.bounce_db import _event_time, save_bounce_event
from app.config import Settings


def _run_immediate(coro):
    """Drive this DB unit test's async path without opening OS event-loop sockets."""
    iterator = coro.__await__()
    while True:
        try:
            yielded = iterator.send(None)
        except StopIteration as result:
            return result.value
        raise RuntimeError(f"Unexpected async suspension in fake DB test: {yielded!r}")


class FakeConnection:
    def __init__(self):
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    def transaction(self):
        return self

    async def fetchrow(self, query, *args):
        self.calls.append((query, args))
        if "insert into public.instantly_bounce_events" in query:
            return {"event_key": args[0]}
        return None

    async def fetchval(self, query, *args):
        self.calls.append((query, args))
        if "insert into public.instantly_bounce_events" in query:
            return args[0]
        if "select id from public.leads" in query:
            return None
        return 1


class FakePool:
    def __init__(self):
        self.connection = FakeConnection()

    def acquire(self):
        return self.connection

def test_event_time_returns_timezone_aware_datetime():
    parsed = _event_time({"timestamp": "2026-11-26T15:29:41.809Z"})
    assert isinstance(parsed, datetime)
    assert parsed == datetime(2026, 11, 26, 15, 29, 41, 809000, tzinfo=UTC)
    assert _event_time({"timestamp": "not-a-date"}).tzinfo is UTC


def test_save_bounce_event_passes_datetime_to_timestamptz_and_records_suppression():
    pool = FakePool()
    payload = {
        "event_type": "email_bounced",
        "timestamp": "2026-11-26T15:29:41.809Z",
        "campaign_id": "unmapped-campaign",
        "lead_email": "bounce-test@example.invalid",
        "reason": "550 5.1.1 user unknown",
    }

    _run_immediate(save_bounce_event(Settings(_env_file=None), "event-key", payload, pool=pool))

    insert = next(args for query, args in pool.connection.calls
                  if "insert into public.instantly_bounce_events" in query)
    assert isinstance(insert[11], datetime)
    assert insert[11].tzinfo is UTC
    suppression = next(args for query, args in pool.connection.calls
                       if "record_email_suppressions" in query)
    assert suppression[0][0]["email"] == "bounce-test@example.invalid"
    assert suppression[0][0]["source"] == "bounce_auto"
