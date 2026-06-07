import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

_REQUIRED = (
    "OCEAN_API_KEY",
    "PROSPEO_API_KEY",
    "BREVO_API_KEY",
    "SENDER_NAME",
    "SENDER_EMAIL",
)


def _prospeo_keys() -> list[str]:
    keys = []
    for name in ("PROSPEO_API_KEY", "PROSPEO_API_KEY_2"):
        value = os.getenv(name, "").strip()
        if value and not value.startswith("your_"):
            keys.append(value)
    return keys


@dataclass(frozen=True)
class Config:
    ocean_api_key: str
    prospeo_api_keys: list[str]
    brevo_api_key: str
    sender_name: str
    sender_email: str
    email_send_delay: int
    prospeo_max_contacts_per_run: int
    prospeo_seed_contacts_target: int


def load_config() -> Config:
    missing = [key for key in _REQUIRED if not os.getenv(key)]
    if missing:
        raise ValueError(f"Missing required env vars: {', '.join(missing)}")

    prospeo_keys = _prospeo_keys()
    if not prospeo_keys:
        raise ValueError("Set PROSPEO_API_KEY in .env")

    return Config(
        ocean_api_key=os.environ["OCEAN_API_KEY"],
        prospeo_api_keys=prospeo_keys,
        brevo_api_key=os.environ["BREVO_API_KEY"],
        sender_name=os.environ["SENDER_NAME"],
        sender_email=os.environ["SENDER_EMAIL"],
        email_send_delay=int(os.getenv("EMAIL_SEND_DELAY_SECONDS", "2")),
        prospeo_max_contacts_per_run=int(os.getenv("PROSPEO_MAX_CONTACTS_PER_RUN", "10")),
        prospeo_seed_contacts_target=int(os.getenv("PROSPEO_SEED_CONTACTS_TARGET", "2")),
    )
