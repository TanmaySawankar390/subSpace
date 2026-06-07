import logging

from pipeline.constants import MAX_CONTACTS_PER_RUN, SEED_CONTACTS_TARGET
from pipeline.models import Contact
from pipeline.prospeo_client import (
    ProspeoClient,
    ProspeoCreditsExhausted,
    ProspeoRateLimited,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_CONTACTS = MAX_CONTACTS_PER_RUN
DEFAULT_SEED_CONTACTS_TARGET = SEED_CONTACTS_TARGET


def _order_contacts_for_enrich(
    contacts: list[Contact],
    seed_domain: str,
    max_total: int,
    seed_contacts_target: int,
) -> list[Contact]:
    seed_domain = seed_domain.strip().lower()
    seed_contacts = [c for c in contacts if c.company.is_seed or c.company.domain == seed_domain]
    lookalike_contacts = [c for c in contacts if c not in seed_contacts]

    seed_contacts_target = max(1, min(seed_contacts_target, max_total))
    seed_for_enrich = seed_contacts[:seed_contacts_target]
    remaining = max(0, max_total - len(seed_for_enrich))
    lookalike_for_enrich = lookalike_contacts[:remaining]

    return seed_for_enrich + lookalike_for_enrich


def _build_enrich_payload(contact: Contact) -> dict:
    if contact.person_id:
        return {
            "only_verified_email": True,
            "data": {"person_id": contact.person_id},
        }

    data = {
        "linkedin_url": contact.linkedin_url,
        "first_name": contact.first_name,
        "last_name": contact.last_name,
        "company_website": contact.company.domain,
    }
    if contact.company.name:
        data["company_name"] = contact.company.name

    return {"only_verified_email": True, "data": data}


def _extract_verified_email(response: dict) -> str | None:
    if response.get("error"):
        error_code = response.get("error_code", "")
        if error_code == "INSUFFICIENT_CREDITS":
            raise ProspeoCreditsExhausted("Prospeo credits exhausted")
        if error_code == "RATE_LIMITED":
            raise ProspeoRateLimited("Rate limited")
        return None

    person = response.get("person") or {}
    email_obj = person.get("email")
    if not isinstance(email_obj, dict):
        return None

    email = email_obj.get("email")
    if not email or "*" in email:
        return None

    status = (email_obj.get("status") or "").upper()
    if status == "VERIFIED" or email_obj.get("revealed"):
        return email

    return None


def _resolve_single(contact: Contact, client: ProspeoClient) -> str | None:
    data = client.post("/enrich-person", _build_enrich_payload(contact))
    return _extract_verified_email(data)


def _enrich_contacts(contacts: list[Contact], client: ProspeoClient) -> list[Contact]:
    resolved: list[Contact] = []
    for contact in contacts:
        try:
            email = _resolve_single(contact, client)
            if email:
                contact.email = email
                contact.email_verified = True
                resolved.append(contact)
                logger.info("Resolved email for %s: %s", contact.full_name, email)
            else:
                logger.info("No verified email for %s", contact.full_name)
        except ProspeoCreditsExhausted:
            raise
        except ProspeoRateLimited as exc:
            logger.warning("Rate limited enriching %s: %s", contact.full_name, exc)
        except Exception as exc:
            logger.warning("Enrich failed for %s: %s", contact.full_name, exc)

    logger.info("Prospeo usage after enrich: %s", client.usage_summary())
    return resolved


def resolve_emails(
    contacts: list[Contact],
    client: ProspeoClient,
    seed_domain: str = "",
    max_total: int = DEFAULT_MAX_CONTACTS,
    seed_contacts_target: int = DEFAULT_SEED_CONTACTS_TARGET,
) -> list[Contact]:
    ordered = _order_contacts_for_enrich(contacts, seed_domain, max_total, seed_contacts_target)
    seed_count = sum(
        1 for c in ordered if c.company.is_seed or c.company.domain == seed_domain.strip().lower()
    )

    logger.info(
        "Enriching %d contacts (%d seed, %d lookalike), key %d/%d",
        len(ordered),
        seed_count,
        len(ordered) - seed_count,
        client.active_key_index + 1,
        len(client.keys),
    )
    return _enrich_contacts(ordered, client)
