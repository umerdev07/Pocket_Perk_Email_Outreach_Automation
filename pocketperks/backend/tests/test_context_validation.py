import json

from app.context_validation import campaign_instructions_issue, context_alignment_issue, context_issue
from app.services.outreach_guidance import category_for_copy, verified_sector_for_lead, sector_guidance_for
from app.services.outreach_copy_guard import _copy_sector_issue
from app.services.personalization_service import _personalization_messages


def test_random_context_is_rejected_but_relevant_context_is_accepted():
    assert context_issue("sdnakj")
    assert context_issue("Introduce PocketPerks digital loyalty card and invite demo") is None


def test_campaign_instructions_need_a_relevant_topic_and_clear_action():
    assert campaign_instructions_issue("sdnakj")
    assert campaign_instructions_issue("Café loyalty stamps")
    assert campaign_instructions_issue(
        "Introduce the PocketPerks loyalty card to café owners and invite them to a demo."
    ) is None


def test_generated_copy_must_reflect_context_topics():
    context = "Mention no monthly subscription and invite a demo"
    assert context_alignment_issue(
        context, "A digital card", "PocketPerks helps businesses connect with customers."
    )
    assert context_alignment_issue(
        context,
        "A loyalty card with no monthly subscription",
        "Would you be open to a short demo?",
    ) is None


def test_explicit_business_name_resolves_conflicting_imported_category():
    assert verified_sector_for_lead("Barber Shop", "El's Cafe") == "cafe"
    assert category_for_copy("Barber Shop", "El's Cafe") == "cafe"
    messages = _personalization_messages(
        {"name": "Campaign", "instructions": "Introduce a loyalty card"},
        {"context": "Introduce the digital loyalty card", "draft": {"subject": "Hello", "body": "A loyalty card"}},
        {"business_name": "El's Cafe", "business_category": "Barber Shop"},
    )
    data = json.loads(messages[1]["content"])
    assert data["lead_data"]["business_category"] == "cafe"
    assert "For a café" in data["sector_guidance_for_verified_category"]


def test_common_barbar_shop_typo_does_not_reject_barber_copy():
    lead = {"business_name": "Umer on the Green", "business_category": "Barbar Shop"}
    assert verified_sector_for_lead(lead["business_category"], lead["business_name"]) == "barber"
    assert _copy_sector_issue(
        "A loyalty card for your barbershop",
        "A phone-based loyalty card for your barber shop customers.",
        campaign={"name": "Local Business", "instructions": "Introduce a loyalty card"},
        step={"context": "Invite them to a short demo"}, lead=lead,
    ) is None


def test_personalization_uses_sample_as_general_pattern_and_lead_research():
    messages = _personalization_messages(
        {"name": "Mixed Business Campaign", "instructions": "Introduce a loyalty card"},
        {"context": "Introduce the loyalty card and invite a short demo",
         "draft": {"subject": "A loyalty idea", "body": "A loyalty card for your business."}},
        {"business_name": "Example Salon", "business_category": "Beauty salon",
         "personalization_evidence": "Website lists hair and nail services.",
         "lead_source_url": "https://example.test/services"},
    )
    data = json.loads(messages[1]["content"])
    assert "five-email pattern" in data["personalization_pattern_reference"]
    assert "Never reuse The Craven Arms identity" in data["personalization_pattern_reference"]
    assert data["lead_data"]["personalization_evidence"] == "Website lists hair and nail services."
    assert data["lead_data"]["lead_source_url"] == "https://example.test/services"


def test_pub_and_salon_personalization_use_their_verified_business_categories():
    assert verified_sector_for_lead("Independent pub", "Example Inn") == "pub"
    assert verified_sector_for_lead("Beauty salon", "Example Beauty") == "salon"
    assert "For a pub" in sector_guidance_for("Independent pub", "Example Inn")
    assert "For a salon" in sector_guidance_for("Beauty salon", "Example Beauty")
    assert context_alignment_issue(
        "Introduce a loyalty card for pub customers", "A loyalty card for your pub",
        "A simple digital stamp card for your regular customers."
    ) is None
