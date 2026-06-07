from dataclasses import asdict, dataclass


@dataclass
class Company:
    domain: str
    name: str | None = None
    industry: str | None = None
    employee_count: str | None = None
    country: str | None = None
    is_seed: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Contact:
    first_name: str
    last_name: str
    full_name: str
    title: str
    linkedin_url: str
    company: Company
    person_id: str | None = None
    email: str | None = None
    email_verified: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class EmailDraft:
    contact_name: str
    contact_title: str
    contact_email: str
    company_name: str
    subject: str
    body_html: str
    body_text: str
    linkedin_url: str

    def to_dict(self) -> dict:
        return asdict(self)
