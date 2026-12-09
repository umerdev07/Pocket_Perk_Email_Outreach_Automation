"""Approved PocketPerks facts and Harrogate-kit sector guidance for AI prompts."""
import re

APPROVED_PRODUCT_FACTS = (
    "PocketPerks provides a digital loyalty card customers keep on their phone; "
    "customers can save the stamp card to Apple or Google Wallet via a QR sign and show it for a stamp on a qualifying purchase; "
    "it is an alternative to paper loyalty cards. The free plan supports one location and up to 50 customers. The core loyalty card has no "
    "monthly subscription. Paid email, SMS, or app-message marketing is optional "
    "and must never be described as part of the free core card. Setup can include "
    "agreeing a simple reward and preparing personalised QR launch materials."
)

# Structural guidance adapted from Sir's Craven Arms example. This is a pattern,
# not copy to reuse verbatim; lead-specific details must come from supplied evidence.
PERSONALIZATION_PATTERN_REFERENCE = (
    "Use this five-email pattern as a personalization guide, not as fixed copy: "
    "(1) use a real, lead-specific business signal when research evidence supplies one, connect it to a relevant loyalty-card idea, and offer a sample card; "
    "(2) suggest one clearly hypothetical reward idea that fits the business, without implying it is currently offered; "
    "(3) explain the QR-to-wallet customer flow and offer a sample QR sign; "
    "(4) explain the low-risk free-plan trial and invite a short walkthrough; "
    "(5) close politely and offer a setup checklist, without asking for another meeting. "
    "Adapt each email to the lead's verified business category and supplied research evidence. "
    "Never reuse The Craven Arms identity or its specific lunch, sandwich, dessert, till, sender, contact, or registration details. "
    "Use the lead's own verified category (including pub, café, restaurant, salon, or other local business) where it helps. "
    "If a pattern element conflicts with the approved email-step context or draft, follow the approved context and draft. "
    "Do not invent a business signal, current offer, customer behaviour, product feature, plan limit, or business result. "
    "A reward example is allowed only when clearly framed as a hypothetical idea for the business to choose or reject."
)

_SECTOR_GUIDANCE = {
    "sandwich_shop": (
        "For a sandwich shop, focus on making a familiar loyalty card easier to "
        "keep on a phone and on recognising regular lunch customers. Do not promise "
        "more weekday trade or suggest a specific reward unless the campaign brief "
        "has approved it."
    ),
    "cafe": (
        "For a café, focus on a phone-based alternative to paper stamp cards and "
        "rewarding regular customers. Do not mention reviews, review journeys, "
        "activity reporting, or pilot results unless a client has separately confirmed them."
    ),
    "barber": (
        "For a barber, focus on a simple digital loyalty card for regular clients. "
        "Do not assume visit frequency, make birthday or win-back messaging claims, "
        "or promise that a client will return by a particular date."
    ),
    "restaurant": (
        "For a restaurant, describe a phone-based alternative to paper loyalty cards "
        "for its customers. Do not assume the restaurant's service style, visit frequency, "
        "or reward, and do not promise a particular business outcome."
    ),
    "pub": (
        "For a pub, focus on a phone-based loyalty card for regular customers. Use a specific food, drink, or visit detail only when it appears in the supplied research; do not assume opening patterns, menu items, or rewards."
    ),
    "salon": (
        "For a salon, focus on a phone-based loyalty card for repeat clients. Use a service detail only when it appears in supplied research; do not assume appointment frequency, treatments, or rewards."
    ),
    "general": (
        "Use the general digital-loyalty-card description. Do not force a café, "
        "sandwich-shop, or barber-specific problem onto another business."
    ),
}


def _sector_from_text(value: object) -> str | None:
    normalized = " ".join(str(value or "").casefold().replace("&", "and").split())
    found = set()
    if any(term in normalized for term in ("sandwich", "takeaway sandwich")):
        found.add("sandwich_shop")
    if any(term in normalized for term in ("barber", "barbershop", "barber shop", "barbar shop")):
        found.add("barber")
    if any(term in normalized for term in ("cafe", "café", "coffee shop", "coffeehouse")):
        found.add("cafe")
    if any(term in normalized for term in ("restaurant", "bistro", "dining")):
        found.add("restaurant")
    if re.search(r"\bpub\b|public\s+house|free\s*house|ale\s*house|\btavern\b|\binn\b", normalized):
        found.add("pub")
    if any(term in normalized for term in ("salon", "beauty salon", "hair salon", "nail salon")):
        found.add("salon")
    return next(iter(found)) if len(found) == 1 else None


def verified_sector_for_lead(category: object, business_name: object = "") -> str | None:
    """Prefer an explicit sector in the business name over a conflicting import label."""
    category_sector = _sector_from_text(category)
    name_sector = _sector_from_text(business_name)
    if name_sector:
        return name_sector
    return category_sector or name_sector


def category_for_copy(category: object, business_name: object = "") -> object:
    """Use a clear business-name sector when the imported category contradicts it."""
    name_sector = _sector_from_text(business_name)
    category_sector = _sector_from_text(category)
    if name_sector and category_sector and name_sector != category_sector:
        return name_sector
    return category


def sector_guidance_for(category: object, business_name: object = "") -> str:
    """Choose a sector lens only when the lead data is internally consistent."""
    sector = verified_sector_for_lead(category, business_name)
    return _SECTOR_GUIDANCE.get(sector or "general", _SECTOR_GUIDANCE["general"])
