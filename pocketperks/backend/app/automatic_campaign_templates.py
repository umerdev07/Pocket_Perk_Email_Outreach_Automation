"""Provision a safe, reusable campaign template for mixed-category lead batches."""
from datetime import UTC, datetime, timedelta


_STEPS = [
    ("Introduce a phone-based loyalty card and invite them to a short demo.", 0,
     "A simple loyalty card", "Hi there,\n\nPocketPerks gives local businesses a digital loyalty card customers can keep on their phone, as an alternative to paper stamp cards. Would you be open to a short demo to see whether it could suit your business?"),
    ("Three days later, politely follow up on the introduction and restate the simple demo invitation.", 4320,
     "Following up on PocketPerks", "Hi there,\n\nJust following up on my note about PocketPerks. It offers a phone-based alternative to paper loyalty cards for recognising regular customers. Would a short demo be useful?"),
    ("Send a short follow-up about PocketPerks and ask whether a 12-minute demo would be useful. Add no new product details.", 1440,
     "Would a short demo be useful?", "Hi there,\n\nJust following up on my note about PocketPerks. If a 12-minute demo would be useful, let me know. No pressure if the timing is not right."),
    ("Send a brief, polite check-in. Do not add product details or repeat the full pitch; leave room for the reader to reply when convenient.", 1440,
     "A quick check-in", "Hi there,\n\nI know you are busy, so I will keep this brief. No rush to reply; I am happy to follow up at a better time if that suits you."),
    ("Send a concise follow-up asking whether the reader would like more information before deciding about a demo. Add no new product claims.", 1440,
     "Would more information help?", "Hi there,\n\nJust checking whether you would like any more information before deciding if a demo makes sense. I am happy to keep it brief."),
    ("Send a short, low-pressure follow-up asking whether another time would be better to reconnect. Do not repeat the product pitch.", 1440,
     "Should I check back another time?", "Hi there,\n\nWould another time be better for me to get back in touch? If not, no need to reply; I will leave it there."),
    ("For this final follow-up, thank the reader, say we will leave it here, and leave the door open for future contact. Do not ask for another meeting.", 1440,
     "Should I leave it here?", "Hi there,\n\nI have sent a few notes about PocketPerks, so I will leave it here after this. If a phone-based loyalty card becomes relevant later, you are welcome to get in touch. Thank you for your time."),
]


GENERIC_TEMPLATE_CATEGORY = "custom:all-businesses"


def _instructions(category_label: str = "local business") -> str:
    return (
        f"Prepare a concise British-English outreach sequence for an independent {category_label}. "
        "Explain PocketPerks' phone-based digital loyalty card as an alternative to paper loyalty cards. "
        "Use only approved product facts, do not assume how the business operates, and invite the reader to a "
        "12-minute demo where appropriate. The core card has no monthly subscription; paid messaging is optional."
    )


async def ensure_template_campaign(connection, template_category: str, category_label: str) -> tuple[str, bool]:
    """Create a seven-step template once, with approved generic copy for safe personalization."""
    await connection.execute(
        "select pg_advisory_xact_lock(hashtext('pocketperks-category-template'), hashtext($1))",
        template_category,
    )
    existing = await connection.fetchval(
        "select id from public.campaigns where template_category=$1 limit 1", template_category)
    if existing:
        # Instantly's UI schedule picker offers half-hour increments only;
        # 23:59 is valid over its API but renders as a blank To selection.
        # Align our reusable category templates to the latest visible option.
        await connection.execute(
            "update public.campaigns set daily_send_end='23:30' "
            "where id=$1::uuid and daily_send_end='23:59'", existing)
        await connection.execute(
            "update public.campaigns set sending_days=array( "
            "select distinct day from unnest(sending_days || array[0,6]::smallint[]) as days(day) "
            "order by day) where id=$1::uuid and not (sending_days @> array[0,6]::smallint[])", existing)
        if template_category == GENERIC_TEMPLATE_CATEGORY:
            # Email 2 follows after three days; emails 3–7 follow daily.
            # Keep stored delays aligned with the shared template on startup.
            await connection.execute(
                """update public.campaign_steps
                      set delay_minutes=case step_number when 1 then 0 when 2 then 4320 else 1440 end,
                          delay_days=case step_number when 1 then 0 when 2 then 3 else 1 end
                    where campaign_id=$1::uuid and step_number between 1 and 7""",
                existing,
            )
        return str(existing), False

    now = datetime.now(UTC)
    campaign_id = await connection.fetchval(
        """insert into public.campaigns
             (name,total_emails,instructions,status,start_date,end_date,start_at,end_at,timezone,
              daily_send_start,daily_send_end,sending_days,template_category)
           values($1,7,$2,'approved',$3::timestamptz::date,$4::timestamptz::date,$3,$4,
           'Europe/London','09:00','23:30',array[0,1,2,3,4,5,6]::smallint[],$5)
           returning id""",
        f"{category_label.strip().title()} · PocketPerks automatic template",
        _instructions(category_label.strip() or "local business"), now, now + timedelta(days=3650), template_category,
    )
    for index, (context, delay, subject, body) in enumerate(_STEPS, start=1):
        step_id = await connection.fetchval(
            """insert into public.campaign_steps
                 (campaign_id,step_number,context,delay_days,delay_minutes,trigger_type)
               values($1,$2,$3,$4,$5,'scheduled') returning id""",
            campaign_id, index, context, delay // 1440, delay,
        )
        await connection.execute(
            """insert into public.generic_drafts
                 (step_id,subject,body,status,approved_at,generation_status,generation_finished_at)
               values($1,$2,$3,'approved',now(),'succeeded',now())""",
            step_id, subject, body,
        )
    return str(campaign_id), True


async def ensure_default_templates(pool) -> None:
    """Install the single mixed-category template during backend startup."""
    async with pool.acquire() as connection:
        async with connection.transaction():
            await ensure_template_campaign(connection, GENERIC_TEMPLATE_CATEGORY, "local business")
