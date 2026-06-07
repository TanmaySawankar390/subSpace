import logging
import random
import re
from dataclasses import dataclass

from pipeline.constants import (
    CONTACTS_PER_COMPANY_MAX,
    CONTACTS_PER_COMPANY_MIN,
    MAX_CONTACTS_PER_RUN,
    SEED_CONTACTS_TARGET,
)
from pipeline.models import Company, Contact
from pipeline.prospeo_client import ProspeoAPIError, ProspeoClient, ProspeoRateLimited

logger = logging.getLogger(__name__)

DEFAULT_MAX_CONTACTS = MAX_CONTACTS_PER_RUN
DEFAULT_SEED_CONTACTS_TARGET = SEED_CONTACTS_TARGET

SENIORITY_INCLUDE = [
    "C-Suite",
    "Vice President",
    "Director",
    "Founder/Owner",
    "Head",
]

TITLE_KEYWORDS = re.compile(
    r"\b(CEO|CTO|CFO|COO|CMO|CRO|VP|Vice President|Chief|Head of|Director)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _SearchStrategy:
    label: str
    use_website: bool = True
    use_name: bool = False
    company_name: str = ""
    use_seniority_filter: bool = True
    require_decision_maker: bool = True
    require_linkedin: bool = True


def _is_decision_maker(person: dict) -> bool:
    seniority = (person.get("seniority") or person.get("current_seniority") or "").lower()
    if seniority:
        for level in SENIORITY_INCLUDE:
            if level.lower() in seniority or seniority in level.lower():
                return True

    for job in person.get("job_history") or []:
        if not job.get("current"):
            continue
        job_seniority = (job.get("seniority") or "").lower()
        for level in SENIORITY_INCLUDE:
            if level.lower() in job_seniority:
                return True

    title = person.get("current_job_title") or person.get("headline") or ""
    return bool(TITLE_KEYWORDS.search(title))


def _parse_contact(
    person: dict,
    company: Company,
    *,
    require_linkedin: bool = True,
) -> Contact | None:
    linkedin_url = (person.get("linkedin_url") or "").strip()
    person_id = (person.get("person_id") or "").strip()

    if require_linkedin and not linkedin_url:
        return None
    if not linkedin_url and not person_id:
        return None

    first_name = person.get("first_name") or ""
    last_name = person.get("last_name") or ""
    full_name = person.get("full_name") or f"{first_name} {last_name}".strip()
    title = person.get("current_job_title") or person.get("headline") or "Decision Maker"

    if not full_name:
        return None

    return Contact(
        first_name=first_name or full_name.split()[0],
        last_name=last_name or (full_name.split()[-1] if " " in full_name else ""),
        full_name=full_name,
        title=title,
        linkedin_url=linkedin_url,
        company=company,
        person_id=person_id or None,
    )


def _contact_dedupe_key(contact: Contact) -> str:
    if contact.person_id:
        return f"id:{contact.person_id}"
    if contact.linkedin_url:
        return f"li:{contact.linkedin_url.rstrip('/').lower()}"
    return f"name:{contact.full_name.lower()}:{contact.company.domain}"


def _build_search_filters(
    company: Company,
    *,
    use_website: bool,
    use_name: bool,
    company_name: str = "",
    use_seniority_filter: bool,
) -> dict | None:
    company_filter: dict = {}
    if use_website and company.domain:
        company_filter["websites"] = {"include": [company.domain]}
    name = (company_name or company.name or "").strip()
    if use_name and name:
        company_filter["names"] = {"include": [name]}

    if not company_filter:
        return None

    filters: dict = {"company": company_filter}
    if use_seniority_filter:
        filters["person_seniority"] = {"include": SENIORITY_INCLUDE}
    return filters


def _search_contacts(
    client: ProspeoClient,
    company: Company,
    limit: int,
    strategy: _SearchStrategy,
) -> tuple[list[Contact], int]:
    filters = _build_search_filters(
        company,
        use_website=strategy.use_website,
        use_name=strategy.use_name,
        company_name=strategy.company_name,
        use_seniority_filter=strategy.use_seniority_filter,
    )
    if not filters:
        return [], 0

    data = client.post("/search-person", {"page": 1, "filters": filters})
    if data.get("error"):
        error_code = data.get("error_code", "UNKNOWN")
        if error_code == "NO_RESULTS":
            logger.info(
                "Prospeo no results for %s via %s",
                company.domain,
                strategy.label,
            )
            return [], 0
        raise ProspeoAPIError(400, data.get("filter_error") or error_code)

    raw_results = data.get("results") or []
    contacts: list[Contact] = []
    filtered_out = 0

    for result in raw_results:
        person = result.get("person") or result
        if strategy.require_decision_maker and not _is_decision_maker(person):
            filtered_out += 1
            continue
        contact = _parse_contact(person, company, require_linkedin=strategy.require_linkedin)
        if contact:
            contacts.append(contact)
        else:
            filtered_out += 1
        if len(contacts) >= limit:
            break

    if raw_results and not contacts:
        logger.warning(
            "Prospeo returned %d people for %s via %s but none passed filters (%d filtered out)",
            len(raw_results),
            company.domain,
            strategy.label,
            filtered_out,
        )
    elif contacts:
        logger.info(
            "Prospeo matched %d/%d people for %s via %s",
            len(contacts),
            len(raw_results),
            company.domain,
            strategy.label,
        )

    return contacts, len(raw_results)


def _fetch_for_domain(
    client: ProspeoClient,
    company: Company,
    limit: int,
    *,
    use_seniority_filter: bool = True,
) -> list[Contact]:
    strategy = _SearchStrategy(
        label="domain",
        use_website=True,
        use_seniority_filter=use_seniority_filter,
    )
    contacts, _ = _search_contacts(client, company, limit, strategy)
    return contacts


def _seed_search_names(company: Company) -> list[str]:
    base = (company.name or company.domain.split(".")[0].replace("-", " ").title()).strip()
    return list(dict.fromkeys([base, f"{base} Corporation"]))


def _fetch_seed_contacts(
    client: ProspeoClient,
    company: Company,
    limit: int,
) -> list[Contact]:
    strategies: list[_SearchStrategy] = [
        _SearchStrategy("domain+seniority", use_website=True, use_seniority_filter=True),
        _SearchStrategy("domain+broad", use_website=True, use_seniority_filter=False),
    ]
    for name in _seed_search_names(company):
        strategies.extend(
            [
                _SearchStrategy(
                    f"name+seniority ({name})",
                    use_website=False,
                    use_name=True,
                    company_name=name,
                    use_seniority_filter=True,
                ),
                _SearchStrategy(
                    f"name+broad ({name})",
                    use_website=False,
                    use_name=True,
                    company_name=name,
                    use_seniority_filter=False,
                    require_decision_maker=False,
                    require_linkedin=False,
                ),
            ]
        )

    collected: list[Contact] = []
    seen_keys: set[str] = set()

    for strategy in strategies:
        if len(collected) >= limit:
            break
        remaining = limit - len(collected)
        try:
            batch, raw_count = _search_contacts(client, company, remaining, strategy)
        except ProspeoRateLimited as e:
            logger.warning(
                "Seed search for %s paused on '%s': %s",
                company.domain,
                strategy.label,
                e,
            )
            continue
        for contact in batch:
            key = _contact_dedupe_key(contact)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            collected.append(contact)
            if len(collected) >= limit:
                break

        if collected:
            logger.info(
                "Seed search for %s: %d contact(s) found using strategy '%s'",
                company.domain,
                len(collected),
                strategy.label,
            )
            if len(collected) >= limit:
                break

    return collected


def _append_contacts(
    results: list[Contact],
    seen_keys: set[str],
    contacts: list[Contact],
    company: Company,
    max_total: int,
) -> None:
    for contact in contacts:
        if len(results) >= max_total:
            break
        key = _contact_dedupe_key(contact)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        results.append(contact)
        logger.info(
            "Prospeo found contact: %s (%s) at %s%s",
            contact.full_name,
            contact.title,
            company.domain,
            " [seed]" if company.is_seed else "",
        )


def find_decision_makers(
    companies: list[Company],
    client: ProspeoClient,
    max_total: int = DEFAULT_MAX_CONTACTS,
    seed_contacts_target: int = DEFAULT_SEED_CONTACTS_TARGET,
) -> list[Contact]:
    seen_keys: set[str] = set()
    results: list[Contact] = []
    seed_companies = [c for c in companies if c.is_seed]
    lookalike_companies = [c for c in companies if not c.is_seed]
    seed_contacts_target = max(1, min(seed_contacts_target, max_total))
    contacts_per_company = random.randint(CONTACTS_PER_COMPANY_MIN, CONTACTS_PER_COMPANY_MAX)

    logger.info(
        "Reserving up to %d contacts for seed company, then up to %d from lookalikes (max %d total)",
        seed_contacts_target,
        max_total - seed_contacts_target,
        max_total,
    )

    for company in seed_companies:
        if len(results) >= seed_contacts_target:
            break
        try:
            remaining_seed = seed_contacts_target - len(results)
            contacts = _fetch_seed_contacts(client, company, remaining_seed)
            _append_contacts(results, seen_keys, contacts, company, seed_contacts_target)
        except Exception as e:
            logger.warning("Prospeo failed for seed %s: %s", company.domain, e)

    seed_found = len(results)
    if seed_found < seed_contacts_target:
        logger.warning(
            "Only found %d/%d seed contacts for %s (domain and name search exhausted)",
            seed_found,
            seed_contacts_target,
            seed_companies[0].domain if seed_companies else "unknown",
        )
    else:
        logger.info("Found %d seed contacts (target %d)", seed_found, seed_contacts_target)

    for company in lookalike_companies:
        if len(results) >= max_total:
            break
        try:
            remaining = max_total - len(results)
            limit = min(contacts_per_company, remaining)
            contacts = _fetch_for_domain(client, company, limit)
            _append_contacts(results, seen_keys, contacts, company, max_total)
        except ProspeoRateLimited as e:
            logger.warning("Prospeo rate limited for %s: %s, skipping", company.domain, e)
            continue
        except Exception as e:
            logger.warning("Prospeo failed for %s: %s", company.domain, e)
            continue

    logger.info("Prospeo usage after search: %s", client.usage_summary())
    return results
