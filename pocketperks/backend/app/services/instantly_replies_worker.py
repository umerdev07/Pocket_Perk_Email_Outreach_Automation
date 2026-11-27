"""Low-frequency background poller for received Instantly replies."""
import asyncio
import logging

from app.config import Settings
from app.instantly_replies_service import sync_recent_replies
from app.instantly_sent_sync_service import sync_sent_email_statuses
from app.services.instantly_campaign_lifecycle import reconcile_completed_campaigns

logger = logging.getLogger(__name__)
POLL_SECONDS = 60


async def run_instantly_replies_worker(settings: Settings, pool=None) -> None:
    campaign_offset = 0
    while True:
        try:
            if settings.instantly_api_key:
                try:
                    sent = await sync_sent_email_statuses(settings, campaign_offset=campaign_offset,pool=pool)
                    if sent["campaigns_available"]:
                        campaign_offset = (campaign_offset + sent["campaigns_scanned"]) % sent["campaigns_available"]
                    if sent["marked_sent"]:
                        logger.info("Reconciled %s confirmed Instantly sends into PocketPerks.", sent["marked_sent"])
                    if sent.get("unmatched_sends"):
                        logger.warning("Instantly sent-email sync saw %s provider record(s) and could not reconcile %s.",
                                       sent.get("provider_sends_seen", 0), sent["unmatched_sends"])
                except Exception as exc:
                    logger.warning("Instantly sent-email status sync will retry after %s.", type(exc).__name__)
                result = await sync_recent_replies(settings, max_pages=1,pool=pool)
                if result["saved"]:
                    logger.info("Saved %s new Instantly reply/replies.", result["saved"])
                    await reconcile_completed_campaigns(settings,pool=pool)
            await asyncio.sleep(POLL_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Instantly reply sync will retry after %s.", type(exc).__name__)
            await asyncio.sleep(POLL_SECONDS)
