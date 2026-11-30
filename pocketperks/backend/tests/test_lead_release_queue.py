import asyncio
import os
from collections import Counter
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.lead_release import release_count, reserve, sequence_dates


def test_workspace_capacity_and_weekend():
    friday = datetime(2026, 12, 4).date()
    days = [1, 2, 3, 4, 5]
    delays = [0, 3, 1, 1, 1, 1, 1]
    dates = list(sequence_dates(friday, delays, days))
    assert dates[1].isoweekday() == 1
    assert dates[-1].isoweekday() == 1
    assert release_count(friday, delays, days, [210], [Counter({friday: 190})], 0, 100) == 20
    assert release_count(friday, delays, days, [210], [Counter({dates[2]: 208})], 0, 100) == 2
    assert release_count(friday + timedelta(days=1), delays, days, [210], [Counter()], 0, 100) == 0
    all_days = [0, 1, 2, 3, 4, 5, 6]
    saturday = friday + timedelta(days=1)
    assert release_count(saturday, delays, all_days, [210], [Counter()], 0, 100) == 30
    assert release_count(saturday + timedelta(days=1), delays, all_days,
                         [210], [Counter()], 0, 100) == 30


@pytest.mark.skipif(not os.getenv("RELEASE_TEST_DB"), reason="requires isolated release-test database")
def test_two_runs_share_slots_and_resume_on_weekend():
    asyncio.run(check_database_queue())


async def check_database_queue():
    from app.postgres import open_pool, apply_migrations
    from app.leads_postgres import persist_import
    from app.instantly_sync_postgres import create_campaign_mapping, load_sync_run_context
    url = os.environ["RELEASE_TEST_DB"]
    await apply_migrations(url)
    pool = await open_pool(url)
    now = datetime(2026, 12, 4, 12, tzinfo=ZoneInfo("Europe/London"))
    sender = "queue@example.invalid"
    capacity = {"daily_email_capacity":210, "inbox_daily_limits":[{"email":sender,"daily_limit":210}]}
    jobs = []
    assert not await pool.fetchval("select exists(select 1 from lead_release_queue)"), "Use an empty disposable test database"
    try:
        for index in range(2):
            rows = [dict(status="imported", business_name="test", business_category="Test",
                         email=f"{uuid4()}@example.invalid", phone="", website="", domain=None,
                         city="", full_address="",email_source_url="",verification_result="Valid",
                         verification_tool="test",quality_flags="") for _ in range(30)]
            batch = await persist_import(pool,"test.csv",rows,dict(imported=30,duplicate=0,invalid=0,rejected=0))
            run = await pool.fetchval("""update campaign_runs set status='completed',
                schedule_start_at=$2,schedule_end_at=$3,paced_release=true
                where batch_id=$1 returning id""",
                batch,now-timedelta(days=2),now+timedelta(hours=1))
            await create_campaign_mapping(pool,run,[sender])
            await pool.execute("""insert into personalized_emails(run_id,lead_id,campaign_id,step_id,
                subject,body,status) select r.id,l.id,r.campaign_id,s.id,'Test','Test','queued'
                from campaign_runs r join leads l on l.batch_id=r.batch_id
                join campaign_steps s on s.campaign_id=r.campaign_id where r.id=$1""",run)
            ids = [str(r["id"]) for r in await pool.fetch("select id from leads where batch_id=$1",batch)]
            campaign = (await load_sync_run_context(pool,run))["campaign"]
            jobs.append((run,ids,campaign))
        async def claim(job,day):
            run,ids,campaign = job
            return await reserve(pool,run,ids,[sender],capacity,campaign,20,now=day)
        results = await asyncio.gather(*(claim(j,now) for j in jobs))
        assert sum(map(len,results)) == 20
        assert await pool.fetchval("select count(*) from lead_release_queue where release_day is null") == 40
        again = await asyncio.gather(*(claim(j,now) for j in jobs))
        assert results == again
        await asyncio.gather(*(claim(j,now+timedelta(days=1)) for j in jobs))
        # Leads retained by the queue still join their original campaigns
        # after the old fixed run end would have passed.
        assert await pool.fetchval("select count(*) from lead_release_queue where release_day=$1",
                                   (now+timedelta(days=1)).date()) == 20
        for j in jobs:
            await claim(j,now+timedelta(days=3))
        assert await pool.fetchval("select count(*) from lead_release_queue where release_day=$1",
                                   (now+timedelta(days=3)).date()) == 20
        # Re-enter the real sync service with approved drafts. Mock only the
        # provider boundary and clock; no external network is involved.
        from contextlib import ExitStack
        from unittest.mock import AsyncMock, patch
        from app.config import Settings
        from app.instantly_sync_service import sync_completed_run
        from app import instantly_sync_service as service
        provider = {}
        posted = []
        async def create(payload, settings):
            key = str(uuid4())
            provider[key] = payload
            return {"id":key,"status":0}
        async def add(key, leads, settings):
            posted.extend(l["email"] for l in leads)
            return {"created_leads":[{"index":i,"id":str(uuid4())} for i in range(len(leads))]}
        async def friday_claim(*args):
            return await reserve(*args,now=now)
        settings = Settings(send_mode="test", instantly_auto_launch=False,outreach_new_leads_per_day=20)
        with ExitStack() as stack:
            for name, mocked in {
                "fetch_workspace_capacity":AsyncMock(return_value=capacity),
                "create_campaign":create, "add_campaign_leads":add,
                "get_campaign":AsyncMock(side_effect=lambda k,s:provider[k]),
                "update_campaign_schedule":AsyncMock(), "reserve":friday_claim,
            }.items():
                stack.enter_context(patch.object(service,name,mocked))
            # Return to the Friday snapshot before exercising worker-level retry.
            await pool.execute("update lead_release_queue set release_day=null where release_day>$1",
                               now.date())
            for job in jobs:
                await sync_completed_run(settings,str(job[0]),pool=pool)
            assert len(posted) == len(set(posted)) == 20
            await pool.execute("""update personalized_emails pe set status='sent',sent_at=$1
                from campaign_steps s where s.id=pe.step_id and s.step_number=1
                and exists(select 1 from lead_release_queue q where q.run_id=pe.run_id
                and q.lead_id=pe.lead_id and q.release_day is not null)""",now)
            for job in jobs:
                await sync_completed_run(settings,str(job[0]),pool=pool)
            assert len(posted) == 20
            from app.dashboard_postgres import get_dashboard_summary
            dashboard = await get_dashboard_summary(pool, settings, activity_days=7)
            assert dashboard["waiting_capacity_leads"] == 40
    finally:
        await pool.close()

