from app import replies_postgres


def _run_immediate(coro):
    iterator = coro.__await__()
    while True:
        try:
            yielded = iterator.send(None)
        except StopIteration as result:
            return result.value
        raise RuntimeError(f"Unexpected async suspension in fake DB test: {yielded!r}")


class FakeConnection:
    def __init__(self):
        self.executed = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def fetchrow(self, query, *args):
        if "select id,email from public.leads" in query:
            return {"id": "lead-id", "email": "owner@example.co.uk"}
        if "select m.id mapping_id,m.run_id,r.campaign_id" in query:
            return {"mapping_id": "mapping-id", "run_id": "run-id", "campaign_id": "campaign-id"}
        return None

    async def fetchval(self, query, *args):
        if "insert into public.replies" in query:
            return "reply-id"
        return None

    async def execute(self, query, *args):
        self.executed.append((query, args))


class FakePool:
    def __init__(self):
        self.connection = FakeConnection()

    def acquire(self):
        return self.connection


def test_reply_cancels_locally_queued_automated_followups():
    pool = FakePool()
    item = {
        "id": "provider-reply-id",
        "from_address_email": "owner@example.co.uk",
        "lead": "owner@example.co.uk",
        "campaign_id": "provider-campaign-id",
        "subject": "Re: Hello",
        "body": {"text": "Thanks, please send more information."},
        "timestamp_created": "2026-11-27T10:00:00Z",
    }

    result = _run_immediate(replies_postgres.save_received_replies(pool, [item]))

    assert result == 1
    cancellation = next((query, args) for query, args in pool.connection.executed
                        if "set status='stopped_reply'" in query)
    assert "s.trigger_type<>'after_conversation'" in cancellation[0]
    assert cancellation[1] == ("run-id", "lead-id")
