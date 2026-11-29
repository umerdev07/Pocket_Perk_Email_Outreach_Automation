"""Instantly API v2 client.

Endpoint and bearer authentication follow the official API docs:
https://developer.instantly.ai/api-reference/account/list-account

Campaign creation and lead sync use the API v2 campaign and bulk-add-leads
endpoints. Campaign activation and pause are separate explicit API calls;
the sync service gates activation behind reviewed data, schedule, and runtime
configuration so draft creation alone never starts outreach.
"""
import asyncio
import html
from typing import Any
from uuid import UUID

import httpx

from app.config import Settings, get_settings

ACCOUNTS_URL = "https://api.instantly.ai/api/v2/accounts"
CAMPAIGNS_URL = "https://api.instantly.ai/api/v2/campaigns"
EMAILS_URL = "https://api.instantly.ai/api/v2/emails"
ADD_LEADS_URL = "https://api.instantly.ai/api/v2/leads/add"
LIST_LEADS_URL = "https://api.instantly.ai/api/v2/leads/list"
PAGE_SIZE = 100
MAX_LEADS_PER_REQUEST = 1000
MAX_RETRIES = 2
RETRY_BASE_SECONDS = 0.5
# This mailbox belongs to an external team and must not be exposed or assigned
# by PocketPerks. Instantly's account-list API has no server-side email filter.
EXCLUDED_SENDING_ACCOUNT_EMAILS = {"praveen@takeawaymax.co.uk"}


class InstantlyError(Exception):
    """Safe base error; messages never include credentials or raw provider payloads."""


class MissingAPIKeyError(InstantlyError):
    pass


class AuthenticationError(InstantlyError):
    pass


class PlanAccessError(InstantlyError):
    pass


class RateLimitedError(InstantlyError):
    pass


class InstantlyTimeoutError(InstantlyError):
    pass


class BadResponseError(InstantlyError):
    pass


class InstantlyRequestError(InstantlyError):
    pass


class InstantlyWriteError(InstantlyRequestError):
    """A provider-side write failed; messages contain no raw response data."""

    def __init__(self, message: str, *, status_code: int | None = None,
                 outcome_unknown: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.outcome_unknown = outcome_unknown


def _safe_account(account: dict[str, Any]) -> dict[str, Any]:
    """Return only sender account fields needed for a safe connection review."""
    allowed = (
        "email", "status", "warmup_status", "provider_code", "setup_pending",
        "is_managed_account", "daily_limit", "sending_gap", "enable_slow_ramp",
    )
    return {key: account[key] for key in allowed if key in account}


async def _get_page(session: httpx.AsyncClient, headers: dict[str, str], cursor: str | None) -> dict:
    params: dict[str, Any] = {"limit": PAGE_SIZE}
    if cursor:
        params["starting_after"] = cursor

    for attempt in range(MAX_RETRIES + 1):
        try:
            response = await session.get(ACCOUNTS_URL, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise InstantlyTimeoutError("Instantly account check timed out.") from exc
        except httpx.HTTPError as exc:
            raise InstantlyRequestError("Could not communicate with Instantly.") from exc

        if response.status_code == 429 or 500 <= response.status_code <= 599:
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_BASE_SECONDS * (2 ** attempt))
                continue
            if response.status_code == 429:
                raise RateLimitedError("Instantly rate limit persisted after retries.")
            raise InstantlyRequestError("Instantly service error persisted after retries.")
        if response.status_code in (401, 403):
            raise AuthenticationError("Instantly rejected the API key or its accounts:read permission.")
        if response.status_code == 402:
            raise PlanAccessError("The Instantly workspace plan does not allow this API request.")
        if not response.is_success:
            raise InstantlyRequestError(f"Instantly returned HTTP {response.status_code}.")

        try:
            payload = response.json()
        except (ValueError, TypeError) as exc:
            raise BadResponseError("Instantly returned invalid JSON for the account list.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise BadResponseError("Instantly returned an unexpected account-list response.")
        if any(not isinstance(item, dict) for item in payload["items"]):
            raise BadResponseError("Instantly returned an invalid account entry.")
        next_cursor = payload.get("next_starting_after")
        if next_cursor is not None and not isinstance(next_cursor, str):
            raise BadResponseError("Instantly returned an invalid account pagination cursor.")
        return payload

    raise InstantlyRequestError("Instantly account check failed.")


async def list_sending_accounts(settings: Settings | None = None) -> list[dict[str, Any]]:
    """List connected accounts with accounts:read; this function never sends email."""
    config = settings or get_settings()
    if not config.instantly_api_key:
        raise MissingAPIKeyError("Instantly API key is not configured.")

    headers = {"Authorization": f"Bearer {config.instantly_api_key}", "Accept": "application/json"}
    accounts: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()

    async with httpx.AsyncClient(timeout=30.0) as session:
        while True:
            payload = await _get_page(session, headers, cursor)
            accounts.extend(
                _safe_account(account) for account in payload["items"]
                if str(account.get("email", "")).strip().lower() not in EXCLUDED_SENDING_ACCOUNT_EMAILS
            )
            cursor = payload.get("next_starting_after")
            if not cursor:
                return accounts
            if cursor in seen_cursors:
                raise BadResponseError("Instantly repeated an account pagination cursor.")
            seen_cursors.add(cursor)


async def get_campaign(campaign_id: str, settings: Settings | None = None) -> dict[str, Any] | None:
    """Read one campaign for local/provider lifecycle reconciliation.

    A provider 404 is an affirmative missing-campaign result. Authentication,
    transport, and other provider errors are raised so callers fail closed.
    """
    config = settings or get_settings()
    try:
        UUID(campaign_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly campaign ID is required.") from exc
    headers = _write_headers(config)
    try:
        async with httpx.AsyncClient(timeout=25.0) as session:
            response = await session.get(f"{CAMPAIGNS_URL}/{campaign_id}", headers=headers)
    except httpx.TimeoutException as exc:
        raise InstantlyTimeoutError("Instantly campaign status check timed out.") from exc
    except httpx.HTTPError as exc:
        raise InstantlyRequestError("Could not communicate with Instantly to check campaign status.") from exc
    if response.status_code == 404:
        return None
    if response.status_code in (401, 403):
        raise AuthenticationError("Instantly rejected the API key or its campaigns:read permission.")
    if response.status_code == 402:
        raise PlanAccessError("The Instantly workspace plan does not allow reading campaigns.")
    if response.status_code == 429:
        raise RateLimitedError("Instantly rate limited the campaign status check; retry later.")
    if not response.is_success:
        raise InstantlyRequestError(f"Instantly returned HTTP {response.status_code} for campaign status.")
    try:
        result = response.json()
    except (ValueError, TypeError) as exc:
        raise BadResponseError("Instantly returned invalid JSON for campaign status.") from exc
    if not isinstance(result, dict) or result.get("id") != campaign_id:
        raise BadResponseError("Instantly returned unexpected campaign details.")
    status = result.get("status")
    if not isinstance(status, (int, str)) or isinstance(status, bool):
        raise BadResponseError("Instantly returned an invalid campaign status.")
    # Keep the schedule in the read model so callers can verify that provider
    # writes actually persisted (the campaign API can otherwise silently
    # normalize/drop nested schedule fields).
    return {"id": campaign_id, "status": status,
            "campaign_schedule": result.get("campaign_schedule")}


async def list_received_emails(*, settings: Settings | None = None, limit: int = 100,
                               cursor: str | None = None,
                               min_timestamp_created: str | None = None) -> dict[str, Any]:
    """Read one bounded page of received Instantly Unibox messages only."""
    config = settings or get_settings()
    headers = _write_headers(config)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Email page size must be between 1 and 100.")
    params: dict[str, Any] = {"limit": limit, "email_type": "received", "sort_order": "desc"}
    if cursor:
        params["starting_after"] = cursor
    if min_timestamp_created:
        params["min_timestamp_created"] = min_timestamp_created
    for attempt in range(MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=30.0) as session:
                response = await session.get(EMAILS_URL, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise InstantlyTimeoutError("Instantly reply sync timed out.") from exc
        except httpx.HTTPError as exc:
            raise InstantlyRequestError("Could not communicate with Instantly reply inbox.") from exc
        if response.status_code == 429 or 500 <= response.status_code <= 599:
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_BASE_SECONDS * (2 ** attempt))
                continue
            if response.status_code == 429:
                raise RateLimitedError("Instantly reply sync rate limit persisted after retries.")
            raise InstantlyRequestError("Instantly reply inbox service error persisted after retries.")
        if response.status_code in (401, 403):
            raise AuthenticationError("Instantly rejected the API key or its emails:read permission.")
        if response.status_code == 402:
            raise PlanAccessError("The Instantly workspace plan does not allow reading inbox emails.")
        if not response.is_success:
            raise InstantlyRequestError(f"Instantly returned HTTP {response.status_code} for inbox replies.")
        try:
            payload = response.json()
        except (ValueError, TypeError) as exc:
            raise BadResponseError("Instantly returned invalid JSON for inbox replies.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise BadResponseError("Instantly returned an unexpected inbox reply list.")
        items = payload["items"]
        if any(not isinstance(item, dict) for item in items):
            raise BadResponseError("Instantly returned an invalid inbox reply entry.")
        next_cursor = payload.get("next_starting_after")
        if next_cursor is not None and not isinstance(next_cursor, str):
            raise BadResponseError("Instantly returned an invalid inbox pagination cursor.")
        return {"items": items, "next_starting_after": next_cursor}
    raise InstantlyRequestError("Instantly reply sync failed.")


async def delete_email(email_id: str, *, settings: Settings | None = None) -> dict[str, Any]:
    """Delete an email record from Instantly Unibox using the emails:delete scope."""
    config = settings or get_settings()
    try:
        UUID(email_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly email ID is required.") from exc
    try:
        async with httpx.AsyncClient(timeout=30.0) as session:
            response = await session.delete(f"{EMAILS_URL}/{email_id}", headers=_write_headers(config))
    except httpx.TimeoutException as exc:
        raise InstantlyTimeoutError("Instantly email deletion timed out; refresh Unibox before retrying.") from exc
    except httpx.HTTPError as exc:
        raise InstantlyRequestError("Could not communicate with Instantly to delete the email.") from exc
    if response.status_code == 404:
        return {"id": email_id, "already_deleted": True}
    if response.status_code in (401, 403):
        raise AuthenticationError("Instantly rejected the API key or its emails:delete permission.")
    if not response.is_success:
        _write_error(response, "email deletion")
    return {"id": email_id, "already_deleted": False}


async def get_email(email_id: str, *, settings: Settings | None = None) -> dict[str, Any]:
    """Read one existing Unibox email for safe thread reply reconciliation."""
    config = settings or get_settings()
    try:
        UUID(email_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly email ID is required.") from exc
    try:
        async with httpx.AsyncClient(timeout=25.0) as session:
            response = await session.get(f"{EMAILS_URL}/{email_id}", headers=_write_headers(config))
    except httpx.TimeoutException as exc:
        raise InstantlyTimeoutError("Instantly email lookup timed out.") from exc
    except httpx.HTTPError as exc:
        raise InstantlyRequestError("Could not communicate with Instantly to look up the email.") from exc
    if response.status_code in (401, 403):
        raise AuthenticationError("Instantly rejected the API key or its emails:read permission.")
    if response.status_code == 402:
        raise PlanAccessError("The Instantly workspace plan does not allow reading this email.")
    if response.status_code == 404:
        raise InstantlyRequestError("Instantly no longer has this email in Unibox.")
    if response.status_code == 429:
        raise RateLimitedError("Instantly rate limited the email lookup; retry later.")
    if not response.is_success:
        raise InstantlyRequestError(f"Instantly returned HTTP {response.status_code} while looking up the email.")
    try:
        result = response.json()
    except (ValueError, TypeError) as exc:
        raise BadResponseError("Instantly returned invalid email details.") from exc
    if not isinstance(result, dict) or result.get("id") != email_id:
        raise BadResponseError("Instantly returned unexpected email details.")
    return result


async def reply_to_email(email_id: str, sender_email: str, subject: str, body: str,
                         *, settings: Settings | None = None) -> dict[str, Any]:
    """Reply to one existing Unibox email; cannot address arbitrary recipients."""
    config = settings or get_settings()
    try:
        UUID(email_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly email ID is required to reply.") from exc
    if not isinstance(sender_email, str) or "@" not in sender_email:
        raise ValueError("A valid connected sending mailbox is required.")
    text = body.strip() if isinstance(body, str) else ""
    if not text or len(text) > 20_000:
        raise ValueError("Reply text must contain 1 to 20,000 characters.")
    clean_subject = subject.strip() if isinstance(subject, str) else ""
    reply_subject = clean_subject if clean_subject.casefold().startswith("re:") else f"Re: {clean_subject or 'your email'}"
    payload = {
        "eaccount": sender_email.strip().lower(), "reply_to_uuid": email_id,
        "subject": reply_subject[:500],
        "body": {"text": text, "html": "<br>".join(html.escape(line) for line in text.splitlines())},
    }
    result = await _post_write(f"{EMAILS_URL}/reply", payload, settings=config, action="email reply")
    provider_id = result.get("id")
    if provider_id is not None and not isinstance(provider_id, str):
        raise BadResponseError("Instantly returned an invalid reply identifier.")
    return {"id": provider_id}


async def list_campaign_sent_emails(campaign_id: str, *, settings: Settings | None = None,
                                    limit: int = 100,
                                    min_timestamp_created: str | None = None) -> list[dict[str, Any]]:
    """Read a bounded page of confirmed sent emails for one mapped campaign."""
    config = settings or get_settings()
    headers = _write_headers(config)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Email page size must be between 1 and 100.")
    params: dict[str, Any] = {
        "limit": limit, "email_type": "sent", "campaign_id": campaign_id,
        "sort_order": "desc",
    }
    if min_timestamp_created:
        params["min_timestamp_created"] = min_timestamp_created
    for attempt in range(MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=30.0) as session:
                response = await session.get(EMAILS_URL, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise InstantlyTimeoutError("Instantly sent-email status check timed out.") from exc
        except httpx.HTTPError as exc:
            raise InstantlyRequestError("Could not communicate with Instantly sent-email history.") from exc
        if response.status_code == 429 or 500 <= response.status_code <= 599:
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_BASE_SECONDS * (2 ** attempt))
                continue
            if response.status_code == 429:
                raise RateLimitedError("Instantly sent-email status check was rate limited after retries.")
            raise InstantlyRequestError("Instantly sent-email status check failed after retries.")
        if response.status_code in (401, 403):
            raise AuthenticationError("Instantly rejected the API key or its emails:read permission.")
        if response.status_code == 402:
            raise PlanAccessError("The Instantly workspace plan does not allow reading sent emails.")
        if not response.is_success:
            raise InstantlyRequestError(f"Instantly returned HTTP {response.status_code} for sent-email history.")
        try:
            payload = response.json()
        except (ValueError, TypeError) as exc:
            raise BadResponseError("Instantly returned invalid JSON for sent-email history.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise BadResponseError("Instantly returned an unexpected sent-email list.")
        if any(not isinstance(item, dict) for item in payload["items"]):
            raise BadResponseError("Instantly returned an invalid sent-email entry.")
        return payload["items"]
    raise InstantlyRequestError("Instantly sent-email status check failed.")


def _write_headers(settings: Settings) -> dict[str, str]:
    if not settings.instantly_api_key:
        raise MissingAPIKeyError("Instantly API key is not configured.")
    return {
        "Authorization": f"Bearer {settings.instantly_api_key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _write_error(response: httpx.Response, action: str) -> None:
    if response.status_code in (401, 403):
        raise AuthenticationError(f"Instantly rejected the API key or its permission for {action}.")
    if response.status_code == 402:
        raise PlanAccessError(f"The Instantly workspace plan does not allow {action}.")
    if response.status_code == 429:
        raise RateLimitedError(f"Instantly rate limited {action}; retry the operation later.")
    if response.status_code >= 500:
        raise InstantlyWriteError(
            f"Instantly returned HTTP {response.status_code} while attempting {action}; provider outcome may be unknown.",
            status_code=response.status_code,
            outcome_unknown=True,
        )
    provider_reason = None
    try:
        error_payload = response.json()
    except (ValueError, TypeError):
        error_payload = None
    if isinstance(error_payload, dict):
        for field in ("message", "detail", "error"):
            value = error_payload.get(field)
            if isinstance(value, str) and value.strip():
                provider_reason = " ".join(value.split())[:160]
                break
    reason = f": {provider_reason}" if provider_reason else ""
    raise InstantlyWriteError(
        f"Instantly rejected {action} (HTTP {response.status_code}){reason}.",
        status_code=response.status_code,
    )


def _count_from_response(result: dict[str, Any], field: str) -> int:
    value = result.get(field, 0)
    if value is None:
        return 0
    if type(value) is not int or value < 0:
        raise BadResponseError("Instantly returned an invalid lead-sync summary.")
    return value


async def _post_write(url: str, payload: dict[str, Any], *, settings: Settings,
                      action: str) -> dict[str, Any]:
    """Make one non-retried POST. Ambiguous timeouts must not duplicate writes."""
    headers = _write_headers(settings)
    try:
        async with httpx.AsyncClient(timeout=30.0) as session:
            response = await session.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise InstantlyTimeoutError(f"Instantly {action} timed out; check provider state before retrying.") from exc
    except httpx.HTTPError as exc:
        raise InstantlyRequestError(f"Could not communicate with Instantly while attempting {action}.") from exc
    if not response.is_success:
        _write_error(response, action)
    try:
        result = response.json()
    except (ValueError, TypeError) as exc:
        raise BadResponseError(f"Instantly returned invalid JSON after {action}.") from exc
    if not isinstance(result, dict):
        raise BadResponseError(f"Instantly returned an unexpected response after {action}.")
    return result


async def create_campaign(payload: dict[str, Any], settings: Settings | None = None) -> dict[str, Any]:
    """Create an Instantly campaign draft. This does not activate or send it."""
    config = settings or get_settings()
    if not isinstance(payload, dict) or not isinstance(payload.get("name"), str) or not payload["name"].strip():
        raise ValueError("Campaign payload requires a non-empty name.")
    result = await _post_write(CAMPAIGNS_URL, payload, settings=config, action="campaign creation")
    campaign_id = result.get("id")
    if not isinstance(campaign_id, str):
        raise BadResponseError("Instantly created a campaign but returned no campaign ID.")
    try:
        UUID(campaign_id)
    except ValueError as exc:
        raise BadResponseError("Instantly returned an invalid campaign ID.") from exc
    return {"id": campaign_id, "name": result.get("name", payload["name"]),
            "status": result.get("status", "draft")}


async def update_campaign_schedule(campaign_id: str, name: str, campaign_schedule: dict[str, Any],
                                   settings: Settings | None = None) -> None:
    """Keep an existing inactive campaign's schedule aligned with PocketPerks."""
    config = settings or get_settings()
    try:
        UUID(campaign_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly campaign ID is required.") from exc
    if not isinstance(name, str) or not name.strip() or not isinstance(campaign_schedule, dict):
        raise ValueError("Campaign schedule update needs a name and schedule.")
    try:
        async with httpx.AsyncClient(timeout=30.0) as session:
            response = await session.patch(
                f"{CAMPAIGNS_URL}/{campaign_id}", headers=_write_headers(config),
                json={"name": name.strip(), "campaign_schedule": campaign_schedule},
            )
    except httpx.TimeoutException as exc:
        raise InstantlyTimeoutError("Instantly schedule update timed out; check campaign settings before retrying.") from exc
    except httpx.HTTPError as exc:
        raise InstantlyRequestError("Could not communicate with Instantly while updating the campaign schedule.") from exc
    if not response.is_success:
        _write_error(response, "campaign schedule update")


async def set_campaign_sending_accounts(campaign_id: str, emails: list[str],
                                        settings: Settings | None = None) -> None:
    """Replace a draft/active campaign's sender list with selected workspace accounts."""
    config = settings or get_settings()
    try:
        UUID(campaign_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly campaign ID is required.") from exc
    if not emails or any(not isinstance(email, str) or not email.strip() for email in emails):
        raise ValueError("Select at least one valid sending account.")
    try:
        async with httpx.AsyncClient(timeout=30.0) as session:
            response = await session.patch(
                f"{CAMPAIGNS_URL}/{campaign_id}", headers=_write_headers(config),
                json={"email_list": list(dict.fromkeys(email.strip().lower() for email in emails))},
            )
    except httpx.TimeoutException as exc:
        raise InstantlyTimeoutError("Instantly sender assignment timed out; check campaign settings before retrying.") from exc
    except httpx.HTTPError as exc:
        raise InstantlyRequestError("Could not communicate with Instantly while assigning campaign senders.") from exc
    if not response.is_success:
        _write_error(response, "campaign sender assignment")


async def activate_campaign(campaign_id: str, settings: Settings | None = None) -> dict[str, Any]:
    """Activate one fully synced campaign; the caller must enforce send-mode and timing gates."""
    config = settings or get_settings()
    try:
        UUID(campaign_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly campaign ID is required.") from exc
    try:
        async with httpx.AsyncClient(timeout=30.0) as session:
            response = await session.post(f"{CAMPAIGNS_URL}/{campaign_id}/activate",
                                          headers=_write_headers(config))
    except httpx.TimeoutException as exc:
        raise InstantlyTimeoutError("Instantly campaign activation timed out; outcome is unknown.") from exc
    except httpx.HTTPError as exc:
        raise InstantlyTimeoutError("Instantly campaign activation connection failed; outcome is unknown.") from exc
    if not response.is_success:
        _write_error(response, "campaign activation")
    try:
        result = response.json()
    except (ValueError, TypeError) as exc:
        raise BadResponseError("Instantly returned an invalid response after campaign activation.") from exc
    if not isinstance(result, dict) or result.get("id") != campaign_id:
        raise BadResponseError("Instantly did not confirm which campaign was activated.")
    status = result.get("status")
    if status not in (1, "1", "active", "running"):
        raise BadResponseError("Instantly did not confirm the campaign is active.")
    return {"id": campaign_id, "status": "active"}


async def pause_campaign(campaign_id: str, settings: Settings | None = None) -> None:
    """Pause one campaign after its configured end time."""
    config = settings or get_settings()
    try:
        UUID(campaign_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly campaign ID is required.") from exc
    try:
        async with httpx.AsyncClient(timeout=30.0) as session:
            response = await session.post(f"{CAMPAIGNS_URL}/{campaign_id}/pause",
                                          headers=_write_headers(config))
    except httpx.TimeoutException as exc:
        raise InstantlyTimeoutError("Instantly campaign pause timed out; outcome is unknown.") from exc
    except httpx.HTTPError as exc:
        raise InstantlyRequestError("Could not communicate with Instantly to pause the campaign.") from exc
    if not response.is_success:
        _write_error(response, "campaign pause")


async def add_campaign_leads(campaign_id: str, leads: list[dict[str, Any]],
                             settings: Settings | None = None) -> dict[str, Any]:
    """Sync leads into a campaign in API-sized chunks; never activates the campaign.

    The caller must supply already-approved/eligible rows and include a valid
    email. The provider validates emails and checks blocklists/existing records
    on this endpoint. Provider response detail is intentionally not logged.
    """
    config = settings or get_settings()
    try:
        UUID(campaign_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly campaign ID is required.") from exc
    if not isinstance(leads, list):
        raise ValueError("Leads must be provided as a list.")
    if not leads:
        return {"attempted": 0, "batches": 0}
    if any(not isinstance(row, dict) or not isinstance(row.get("email"), str)
           or not row["email"].strip() for row in leads):
        raise ValueError("Every lead must include a non-empty email address.")

    batches = 0
    created_leads: list[dict[str, Any]] = []
    skipped = reported_skipped = invalid = blocked = duplicates = already_in_campaign = uploaded_total = 0
    has_uploaded_count = False
    for offset in range(0, len(leads), MAX_LEADS_PER_REQUEST):
        lead_batch = leads[offset:offset + MAX_LEADS_PER_REQUEST]
        payload = {
            "campaign_id": campaign_id,
            # PocketPerks removes leads from its own database without deleting
            # historical/active contacts from Instantly. Ask Instantly to
            # suppress those workspace-wide duplicates at the provider edge.
            "skip_if_in_workspace": True,
            "skip_if_in_campaign": True,
            "leads": lead_batch,
        }
        result = await _post_write(ADD_LEADS_URL, payload, settings=config, action="lead sync")
        # Current Instantly API v2 documents aggregate counters (not a
        # created_leads ID array). Keep supporting the older ID-array shape,
        # but let the caller reconcile aggregate-only responses by reading the
        # campaign back before deciding a lead was skipped.
        provider_leads = result.get("created_leads", [])
        if provider_leads is None and "leads_uploaded" in result:
            provider_leads = []
        if not isinstance(provider_leads, list):
            raise BadResponseError("Instantly returned an invalid lead mapping after lead sync.")
        seen_indexes: set[int] = set()
        for provider_lead in provider_leads:
            if not isinstance(provider_lead, dict):
                raise BadResponseError("Instantly returned an invalid lead mapping.")
            local_index, provider_id = provider_lead.get("index"), provider_lead.get("id")
            if (not isinstance(local_index, int) or isinstance(local_index, bool)
                    or local_index < 0 or local_index >= len(lead_batch)
                    or not isinstance(provider_id, str) or not provider_id
                    or local_index in seen_indexes):
                raise BadResponseError("Instantly returned an invalid lead mapping.")
            seen_indexes.add(local_index)
            created_leads.append({
                "index": offset + local_index,
                "id": provider_id,
                "email": lead_batch[local_index]["email"].strip().lower(),
            })
        uploaded = _count_from_response(result, "leads_uploaded")
        has_uploaded_count = has_uploaded_count or "leads_uploaded" in result
        uploaded_total += uploaded
        skipped_reported = _count_from_response(result, "skipped_count")
        reported_skipped += skipped_reported
        invalid_reported = _count_from_response(result, "invalid_email_count")
        blocked_reported = _count_from_response(result, "in_blocklist")
        skipped += max(skipped_reported, len(lead_batch) - uploaded) if "leads_uploaded" in result else skipped_reported
        invalid += invalid_reported
        blocked += blocked_reported
        # Instantly API versions have returned either name for duplicate
        # outcomes. Treat them as aliases rather than adding and double-counting.
        duplicates += max(_count_from_response(result, "duplicated_leads"),
                          _count_from_response(result, "duplicate_email_count"))
        already_in_campaign += _count_from_response(result, "already_in_campaign")
        batches += 1
    return {"attempted": len(leads), "created": uploaded_total if has_uploaded_count else len(created_leads),
            "skipped": skipped,
            "skipped_count": reported_skipped,
            "invalid": invalid, "blocked": blocked, "duplicates": duplicates,
            "already_in_campaign": already_in_campaign,
            "batches": batches, "created_leads": created_leads}


async def list_campaign_leads(campaign_id: str, emails: list[str],
                              settings: Settings | None = None) -> dict[str, str]:
    """Read back campaign leads for safe reconciliation after an ambiguous write.

    Instantly requires the leads:read scope for this endpoint. Keep each lookup
    bounded to 100 contacts, its documented maximum, and return only email IDs.
    """
    config = settings or get_settings()
    try:
        UUID(campaign_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Instantly campaign ID is required.") from exc
    contacts = list(dict.fromkeys(email.strip().lower() for email in emails
                                  if isinstance(email, str) and email.strip()))
    if not contacts:
        return {}
    if len(contacts) > 100:
        raise ValueError("Instantly lead reconciliation supports at most 100 contacts per lookup.")
    headers = _write_headers(config)
    try:
        async with httpx.AsyncClient(timeout=30.0) as session:
            response = await session.post(LIST_LEADS_URL, headers=headers, json={
                "campaign": campaign_id, "contacts": contacts, "limit": 100,
            })
    except httpx.TimeoutException as exc:
        raise InstantlyTimeoutError("Instantly lead reconciliation timed out; no leads were resent.") from exc
    except httpx.HTTPError as exc:
        raise InstantlyRequestError("Could not read campaign leads from Instantly for reconciliation.") from exc
    if not response.is_success:
        _write_error(response, "lead reconciliation (leads:read permission required)")
    try:
        payload = response.json()
    except (ValueError, TypeError) as exc:
        raise BadResponseError("Instantly returned invalid JSON for campaign lead reconciliation.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise BadResponseError("Instantly returned an unexpected campaign lead list.")
    requested = set(contacts)
    found: dict[str, str] = {}
    for item in payload["items"]:
        if not isinstance(item, dict):
            raise BadResponseError("Instantly returned an invalid campaign lead entry.")
        email, lead_id = item.get("email"), item.get("id")
        if isinstance(email, str) and email.strip().lower() in requested and isinstance(lead_id, str) and lead_id:
            found[email.strip().lower()] = lead_id
    return found
