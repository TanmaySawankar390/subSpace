import logging
import time

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from pipeline.models import EmailDraft

logger = logging.getLogger(__name__)

BREVO_BASE_URL = "https://api.brevo.com/v3"
_NON_RETRYABLE = {401, 402, 404}


@retry(
    retry=retry_if_exception_type(requests.exceptions.RequestException),
    wait=wait_exponential(multiplier=1, min=2, max=16),
    stop=stop_after_attempt(3),
    reraise=True,
)
def _post_brevo(api_key: str, payload: dict) -> dict:
    resp = requests.post(
        f"{BREVO_BASE_URL}/smtp/email",
        headers={
            "api-key": api_key,
            "Content-Type": "application/json",
            "accept": "application/json",
        },
        json=payload,
        timeout=30,
    )
    if resp.status_code == 429:
        raise requests.exceptions.RequestException("Rate limited")
    if resp.status_code in _NON_RETRYABLE:
        resp.raise_for_status()
    resp.raise_for_status()
    return resp.json()


def _send_payload(draft: EmailDraft, sender_name: str, sender_email: str) -> dict:
    return {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": draft.contact_email, "name": draft.contact_name}],
        "subject": draft.subject,
        "htmlContent": draft.body_html,
        "textContent": draft.body_text,
    }


def send_email(
    draft: EmailDraft,
    sender_name: str,
    sender_email: str,
    api_key: str,
) -> dict:
    try:
        data = _post_brevo(api_key, _send_payload(draft, sender_name, sender_email))
        return {
            "success": True,
            "messageId": data.get("messageId", ""),
            "email": draft.contact_email,
        }
    except Exception as exc:
        logger.error("Brevo send failed for %s: %s", draft.contact_email, exc)
        return {"success": False, "error": str(exc), "email": draft.contact_email}


def send_all_emails(
    drafts: list[EmailDraft],
    sender_name: str,
    sender_email: str,
    api_key: str,
    delay: int = 2,
) -> dict:
    sent, failed = [], []

    for draft in drafts:
        result = send_email(draft, sender_name, sender_email, api_key)
        (sent if result["success"] else failed).append(result)
        time.sleep(delay)

    return {"sent": sent, "failed": failed}
