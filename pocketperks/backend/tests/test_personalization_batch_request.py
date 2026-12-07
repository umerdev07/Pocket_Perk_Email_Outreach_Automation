import asyncio
from unittest.mock import AsyncMock, patch

from app.config import Settings
from app.integrations.claude_client import ClaudeAuthenticationError
from app.services.personalization_service import _process_lead


def _inputs():
    settings = Settings(_env_file=None, claude_api_key="test-key", claude_model="test-model")
    campaign = {"id": "campaign-1", "name": "Local outreach", "instructions": "Use approved facts"}
    steps = [
        {"id": f"step-{number}", "step_number": number,
         "context": "Introduce a digital loyalty card and invite a demo" if number == 1
                    else "Follow up briefly about the digital loyalty card",
         "draft": {"subject": "Loyalty card", "body": "A phone-based loyalty card."}}
        for number in range(1, 6)
    ]
    lead = {"id": "lead-1", "business_name": "Example Cafe", "business_category": "Cafe"}
    return settings, campaign, steps, lead


def test_five_emails_are_generated_in_one_request():
    settings, campaign, steps, lead = _inputs()
    response = {"emails": [
        {"step_number": number, "subject": f"Subject {number}", "body": f"Body {number}"}
        for number in range(1, 6)
    ]}
    with patch("app.services.personalization_service.chat_completion_json",
               new=AsyncMock(return_value=response)) as generate, \
         patch("app.services.personalization_service.validate_outreach_copy", return_value=None), \
         patch("app.services.personalization_service.assess_personalized_emails",
               new=AsyncMock(return_value=[{"risk_level": "LOW", "risk_reason": "Clear"}] * 5)), \
         patch("app.services.personalization_service.save_personalized_email",
               new=AsyncMock()) as save:
        status, failures = asyncio.run(_process_lead(
            settings, "run-1", campaign, steps, lead, asyncio.Semaphore(1), set()))

    assert status == "processed"
    assert failures is None
    generate.assert_awaited_once()
    assert generate.await_args.kwargs == {"allow_correction": False}
    assert save.await_count == 5


def test_authentication_failure_does_not_retry_each_email():
    settings, campaign, steps, lead = _inputs()
    with patch("app.services.personalization_service.chat_completion_json",
               new=AsyncMock(side_effect=ClaudeAuthenticationError("Claude API authentication failed."))) as generate, \
         patch("app.services.personalization_service.save_personalized_email",
               new=AsyncMock()) as save:
        status, failures = asyncio.run(_process_lead(
            settings, "run-1", campaign, steps, lead, asyncio.Semaphore(1), set()))

    assert status == "failed"
    assert [item["step_number"] for item in failures] == [1, 2, 3, 4, 5]
    generate.assert_awaited_once()
    save.assert_not_awaited()
