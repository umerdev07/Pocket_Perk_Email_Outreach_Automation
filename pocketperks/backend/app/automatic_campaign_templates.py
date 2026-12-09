"""Provision a safe, reusable campaign template for mixed-category lead batches."""
from datetime import UTC, datetime, timedelta


_STEPS = [
    ("Use one specific, verified business detail from the lead research when available. Connect it to a relevant digital loyalty-card idea and offer to prepare a sample card. If no specific research evidence exists, keep the observation general and do not pretend to have reviewed the business.", 0,
     "A loyalty idea for your business", "Hi there,\n\nI thought a digital stamp card might be a useful way to recognise your regular customers. PocketPerks cards can be saved to Apple or Google Wallet as an alternative to paper stamp cards. Would you like me to prepare a sample card for your business?"),
    ("Three days after Email 1, reply in its email thread and retain its subject. Suggest one clearly hypothetical reward idea relevant to the verified business category. Make clear the business chooses the reward and qualifying purchase; ask whether the idea would suit its customers. Do not imply it is an existing offer.", 4320,
     "A loyalty idea for your business", "Hi there,\n\nYou could choose a qualifying purchase and a reward that suits your customers. A complimentary item or service add-on could be one possible approach, depending on what works for your business. Would that type of reward fit?"),
    ("Four days after Email 2, briefly explain the customer flow using only approved product facts: scan a QR sign, save the digital stamp card to Apple or Google Wallet, and receive a stamp for a qualifying purchase. Offer to share a sample QR sign.", 5760,
     "How customers use the card", "Hi there,\n\nCustomers can scan a QR sign to save the digital stamp card to Apple or Google Wallet, then show it when making a qualifying purchase to collect a stamp. Would you like me to share a sample QR sign?"),
    ("Six days after Email 3, describe the verified low-risk trial: one location and up to 50 customers on the free plan. Invite them to a 10-minute walkthrough. Do not promise business results.", 8640,
     "A simple way to try the card", "Hi there,\n\nPocketPerks has a free plan for one location and up to 50 customers, so you can try the card before deciding whether it suits your business. Would a 10-minute walkthrough be useful?"),
    ("Seven days after Email 4, politely close the sequence, leave the door open and offer to send a short setup checklist if they reply. Do not ask for another meeting. Keep the subject in the Email 4 thread.", 10080,
     "A simple way to try the card", "Hi there,\n\nI’ll leave the loyalty-card idea with you after this. If you would like to explore it later, reply ‘setup’ and I can send a short checklist. Thank you for your time."),
]


GENERIC_TEMPLATE_CATEGORY = "custom:all-businesses"


def _instructions(category_label: str = "local business") -> str:
    return (
        f"Prepare a concise British-English outreach sequence for an independent {category_label}. "
        "Use a five-email sequence: business-specific loyalty idea and sample card; a relevant hypothetical reward; "
        "the QR-to-wallet customer flow; a low-risk trial and short walkthrough; then a polite close. "
        "Adapt examples to the lead's verified business category and research evidence. Never copy sample business details. "
        "Use only approved product facts, and do not imply a hypothetical reward is an existing offer. "
        "The core card has no monthly subscription; paid messaging is optional."
    )


async def ensure_template_campaign(connection, template_category: str, category_label: str) -> tuple[str, bool]:
    """Create a five-step template for new runs; keep historical runs unchanged."""
    await connection.execute(
        "select pg_advisory_xact_lock(hashtext('pocketperks-category-template'), hashtext($1))",
        template_category,
    )
    existing = await connection.fetchrow(
        "select id,total_emails from public.campaigns where template_category=$1 limit 1", template_category)
    if existing:
        if template_category == GENERIC_TEMPLATE_CATEGORY and existing["total_emails"] != len(_STEPS):
            raise RuntimeError("Apply the five-step template migration before starting the backend.")
        existing_id = existing["id"]
        # Instantly's UI schedule picker offers half-hour increments only;
        # 23:59 is valid over its API but renders as a blank To selection.
        # Align our reusable category templates to the latest visible option.
        await connection.execute(
            "update public.campaigns set daily_send_end='23:30' "
            "where id=$1::uuid and daily_send_end='23:59'", existing_id)
        if template_category == GENERIC_TEMPLATE_CATEGORY:
            await connection.execute(
                "update public.campaigns set instructions=$2 where id=$1::uuid",
                existing_id, _instructions("local business"),
            )
            await connection.execute(
                "update public.campaigns set timezone='Europe/London', "
                "sending_days=array[0,1,2,3,4,5,6]::smallint[] "
                "where id=$1::uuid", existing_id)
            # Keep the saved campaign source aligned with the approved five-part pattern.
            # Historical personalized email rows are not rewritten; future/retried generation
            # reads the refreshed step contexts and approved drafts.
            for index, (context, delay, subject, body) in enumerate(_STEPS, start=1):
                await connection.execute(
                    """update public.campaign_steps
                          set context=$3, delay_minutes=$4, delay_days=$5
                        where campaign_id=$1::uuid and step_number=$2""",
                    existing_id, index, context, delay, delay // 1440,
                )
                await connection.execute(
                    """update public.generic_drafts d
                          set subject=$3, body=$4, status='approved', approved_at=coalesce(d.approved_at,now()),
                              generation_status='succeeded', generation_finished_at=now()
                         from public.campaign_steps s
                        where s.campaign_id=$1::uuid and s.step_number=$2 and d.step_id=s.id""",
                    existing_id, index, subject, body,
                )
        return str(existing_id), False

    now = datetime.now(UTC)
    campaign_id = await connection.fetchval(
        """insert into public.campaigns
             (name,total_emails,instructions,status,start_date,end_date,start_at,end_at,timezone,
              daily_send_start,daily_send_end,sending_days,template_category)
           values($1,5,$2,'approved',$3::timestamptz::date,$4::timestamptz::date,$3,$4,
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
