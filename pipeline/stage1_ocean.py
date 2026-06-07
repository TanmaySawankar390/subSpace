import logging
import random

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from pipeline.models import Company

logger = logging.getLogger(__name__)

OCEAN_BASE_URL = "https://api.ocean.io"
NON_RETRYABLE_STATUS = {401, 402, 404}
LOOKALIKE_MIN = 3
LOOKALIKE_MAX = 4


class OceanAPIError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        super().__init__(message)


@retry(
    retry=retry_if_exception_type(requests.exceptions.RequestException),
    wait=wait_exponential(multiplier=1, min=2, max=16),
    stop=stop_after_attempt(3),
    reraise=True,
)
def _call_ocean(api_key: str, payload: dict) -> dict:
    headers = {
        "X-Api-Token": api_key,
        "Content-Type": "application/json",
    }
    resp = requests.post(
        f"{OCEAN_BASE_URL}/v3/search/companies",
        headers=headers,
        json=payload,
        timeout=30,
    )
    if resp.status_code == 429:
        raise requests.exceptions.RequestException("Rate limited")
    if resp.status_code in NON_RETRYABLE_STATUS:
        raise OceanAPIError(resp.status_code, resp.text)
    resp.raise_for_status()
    return resp.json()


def _parse_company(item: dict) -> Company | None:
    company_data = item.get("company") or item
    domain = (company_data.get("domain") or "").strip().lower()
    if not domain:
        return None

    industries = company_data.get("industries") or company_data.get("industryCategories") or []
    industry = industries[0] if industries else company_data.get("linkedinIndustry")

    return Company(
        domain=domain,
        name=company_data.get("name") or company_data.get("legalName"),
        industry=industry,
        employee_count=company_data.get("companySize"),
        country=company_data.get("primaryCountry"),
    )


def _seed_company(seed_domain: str) -> Company:
    label = seed_domain.split(".")[0].replace("-", " ").title()
    return Company(domain=seed_domain, name=label, is_seed=True)


def find_lookalike_companies(seed_domain: str, api_key: str) -> list[Company]:
    seed_domain = seed_domain.strip().lower()
    lookalike_limit = random.randint(LOOKALIKE_MIN, LOOKALIKE_MAX)
    companies: list[Company] = []
    seen_domains: set[str] = {seed_domain}
    search_after = None

    seed = _seed_company(seed_domain)
    logger.info("Fetching %d lookalike companies for seed %s", lookalike_limit, seed_domain)

    try:
        while len(companies) < lookalike_limit:
            payload = {
                "size": min(100, lookalike_limit - len(companies)),
                "companiesFilters": {
                    "lookalikeDomains": [seed_domain],
                    "companyMatchingMode": "precise",
                },
            }
            if search_after:
                payload["searchAfter"] = search_after

            data = _call_ocean(api_key, payload)
            items = data.get("companies") or []

            for item in items:
                company = _parse_company(item)
                if not company or company.domain in seen_domains:
                    continue
                seen_domains.add(company.domain)
                companies.append(company)
                logger.info("Ocean.io found company: %s (%s)", company.name, company.domain)
                if len(companies) >= lookalike_limit:
                    break

            search_after = data.get("searchAfter")
            if not search_after or not items:
                break

    except OceanAPIError as e:
        logger.error("Ocean.io API error (%s): %s", e.status_code, e)
        return [seed]
    except Exception as e:
        logger.error("Ocean.io failed: %s", e)
        return [seed]

    logger.info(
        "Including seed company: %s (%s) plus %d lookalikes",
        seed.name,
        seed.domain,
        len(companies),
    )
    return [seed] + companies
