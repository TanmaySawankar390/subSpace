import os

import requests
from dotenv import load_dotenv

from config import _load_prospeo_api_keys
from pipeline.prospeo_client import ProspeoClient

load_dotenv()


def check(name, fn):
    try:
        ok, msg = fn()
        status = "OK" if ok else "FAIL"
        print(f"{name}: {status} - {msg}")
    except Exception as e:
        print(f"{name}: FAIL - {e}")


def ocean():
    r = requests.get(
        "https://api.ocean.io/v2/credits/balance",
        headers={"X-Api-Token": os.getenv("OCEAN_API_KEY", "")},
        timeout=15,
    )
    if r.status_code == 401:
        return False, "Invalid API key"
    r.raise_for_status()
    credits = r.json().get("credits", {})
    total = (credits.get("recurrent") or 0) + (credits.get("oneTime") or 0)
    return total > 0, f"Credits available: {total}"


def prospeo():
    keys = _load_prospeo_api_keys()
    if not keys:
        return False, "No Prospeo keys configured"
    client = ProspeoClient(keys)
    for url in ("https://api.prospeo.io/account-information", "https://api.prospeo.io/account"):
        try:
            r = requests.post(
                url,
                headers={"X-KEY": keys[0], "Content-Type": "application/json"},
                json={},
                timeout=15,
            ) if "information" in url else requests.get(
                url, headers={"X-KEY": keys[0]}, timeout=15
            )
            if r.status_code == 401:
                return False, "Invalid primary API key"
            if r.ok:
                break
        except Exception:
            pass
    else:
        return False, "Could not authenticate primary key"
    backup = f", backup key configured" if len(keys) > 1 else ""
    return True, f"{len(keys)} key(s) loaded{backup}"


def brevo():
    key = os.getenv("BREVO_API_KEY", "")
    if not key or key.startswith("your_"):
        return False, "Not configured in .env"
    r = requests.get("https://api.brevo.com/v3/account", headers={"api-key": key}, timeout=15)
    if r.status_code == 401:
        return False, "Invalid API key"
    r.raise_for_status()
    return True, f"Account email: {r.json().get('email', 'ok')}"


if __name__ == "__main__":
    check("Ocean.io", ocean)
    check("Prospeo", prospeo)
    check("Brevo", brevo)
