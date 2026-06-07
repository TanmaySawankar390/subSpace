import asyncio
import json
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from config import load_config
from pipeline.email_composer import compose_email
from pipeline.models import Contact, EmailDraft
from pipeline.prospeo_client import ProspeoClient
from pipeline.stage1_ocean import find_lookalike_companies
from pipeline.stage2_prospeo import find_decision_makers
from pipeline.stage3_prospeo_enrich import resolve_emails
from pipeline.stage4_brevo import send_all_emails

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

app = FastAPI(title="SCM")
cfg = load_config()

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def normalize_domain(domain: str) -> str:
    cleaned = domain.strip().lower()
    if cleaned.startswith("http"):
        cleaned = cleaned.split("//", 1)[-1].split("/")[0]
    if cleaned.startswith("www."):
        cleaned = cleaned[4:]
    return cleaned


def sse_event(event_type: str, data: dict) -> dict:
    return {"event": event_type, "data": json.dumps(data)}


def build_drafts(contacts: list[Contact], sender_name: str) -> list[EmailDraft]:
    drafts: list[EmailDraft] = []
    for contact in contacts:
        content = compose_email(contact, sender_name)
        company = contact.company
        drafts.append(
            EmailDraft(
                contact_name=contact.full_name,
                contact_title=contact.title,
                contact_email=contact.email or "",
                company_name=company.name or company.domain,
                subject=content["subject"],
                body_html=content["body_html"],
                body_text=content["body_text"],
                linkedin_url=contact.linkedin_url,
            )
        )
    return drafts


@app.get("/app", response_class=HTMLResponse)
async def serve_app() -> str:
    return (STATIC_DIR / "app.html").read_text(encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
async def serve_frontend() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/api/run-pipeline")
async def run_pipeline(domain: str):
    async def events():
        try:
            domain_clean = normalize_domain(domain)
            if "." not in domain_clean:
                yield sse_event("pipeline_error", {"message": f"Invalid domain: {domain}"})
                return

            yield sse_event(
                "stage_start",
                {"stage": 1, "label": "Finding lookalike companies", "tool": "Ocean.io"},
            )
            companies = await asyncio.to_thread(
                find_lookalike_companies, domain_clean, cfg.ocean_api_key
            )
            if not companies:
                yield sse_event(
                    "pipeline_error",
                    {"message": "No lookalike companies found for this domain."},
                )
                return

            yield sse_event(
                "stage_done",
                {
                    "stage": 1,
                    "label": "Lookalike companies found",
                    "count": len(companies),
                    "data": [c.to_dict() for c in companies],
                },
            )

            prospeo = ProspeoClient(cfg.prospeo_api_keys)
            max_contacts = cfg.prospeo_max_contacts_per_run
            seed_target = cfg.prospeo_seed_contacts_target

            yield sse_event(
                "stage_start",
                {"stage": 2, "label": "Finding decision-makers", "tool": "Prospeo"},
            )
            contacts = await asyncio.to_thread(
                find_decision_makers,
                companies,
                prospeo,
                max_contacts,
                seed_target,
            )
            if not contacts:
                yield sse_event(
                    "pipeline_error",
                    {"message": "No decision-makers found across any company."},
                )
                return

            yield sse_event(
                "stage_done",
                {
                    "stage": 2,
                    "label": "Decision-makers found",
                    "count": len(contacts),
                    "data": [c.to_dict() for c in contacts],
                },
            )

            yield sse_event(
                "stage_start",
                {"stage": 3, "label": "Enriching verified emails", "tool": "Prospeo"},
            )
            resolved = await asyncio.to_thread(
                resolve_emails,
                contacts,
                prospeo,
                domain_clean,
                max_contacts,
                seed_target,
            )
            if not resolved:
                yield sse_event(
                    "pipeline_error",
                    {"message": "Could not resolve any work emails."},
                )
                return

            yield sse_event(
                "stage_done",
                {
                    "stage": 3,
                    "label": "Emails resolved",
                    "count": len(resolved),
                    "data": [c.to_dict() for c in resolved],
                },
            )

            yield sse_event(
                "stage_start",
                {"stage": 4, "label": "Composing email drafts", "tool": "Composer"},
            )
            drafts = build_drafts(resolved, cfg.sender_name)
            yield sse_event(
                "stage_done",
                {
                    "stage": 4,
                    "label": "Email drafts ready",
                    "count": len(drafts),
                    "data": [d.to_dict() for d in drafts],
                },
            )

            resolved_urls = {c.linkedin_url.rstrip("/").lower() for c in resolved}
            unresolved = [
                c for c in contacts if c.linkedin_url.rstrip("/").lower() not in resolved_urls
            ]

            yield sse_event(
                "pipeline_complete",
                {
                    "total_companies": len(companies),
                    "total_contacts": len(contacts),
                    "total_emails_ready": len(drafts),
                    "total_unresolved": len(unresolved),
                    "companies": [c.to_dict() for c in companies],
                    "contacts": [c.to_dict() for c in contacts],
                    "resolved": [c.to_dict() for c in resolved],
                    "unresolved": [c.to_dict() for c in unresolved],
                    "drafts": [d.to_dict() for d in drafts],
                    "sender_email": cfg.sender_email,
                },
            )

        except RuntimeError as exc:
            yield sse_event("pipeline_error", {"message": str(exc)})
        except Exception as exc:
            logging.exception("Pipeline error")
            yield sse_event("pipeline_error", {"message": f"Pipeline error: {exc}"})

    return EventSourceResponse(events())


@app.post("/api/send-emails")
async def send_emails(request: Request):
    body = await request.json()
    drafts = [EmailDraft(**item) for item in body.get("drafts", [])]

    result = await asyncio.to_thread(
        send_all_emails,
        drafts,
        cfg.sender_name,
        cfg.sender_email,
        cfg.brevo_api_key,
        cfg.email_send_delay,
    )

    return JSONResponse(
        {
            "sent_count": len(result["sent"]),
            "failed_count": len(result["failed"]),
            "sent": result["sent"],
            "failed": result["failed"],
        }
    )


@app.get("/api/health")
async def health():
    return {"status": "ok"}
