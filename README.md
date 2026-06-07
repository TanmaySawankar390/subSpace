# Cold Outreach Pipeline

Automated cold outreach: enter a company domain, run the pipeline with live progress, review or edit email drafts, and send via Brevo.

## Stack

- **Backend:** Python, FastAPI, SSE
- **Frontend:** HTML, CSS, vanilla JavaScript
- **APIs:** Ocean.io, Prospeo, Brevo

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # Windows: copy .env.example .env
# Edit .env with your API keys
uvicorn main:app --reload --port 8000
```

Open http://localhost:8000

## Usage

1. Enter a company domain (e.g. `stripe.com`)
2. Choose **Preview & send** or **Send directly** (top right)
3. Click **Run Pipeline**
4. In preview mode: edit emails, select recipients, click **Send Selected Emails**

## Pipeline

| Stage | Service | Description |
|-------|---------|-------------|
| 1 | Ocean.io | Seed company + lookalike companies |
| 2 | Prospeo | Decision-maker search |
| 3 | Prospeo | Verified email enrichment |
| 4 | Composer | Email drafts (Brevo send on confirm) |

## Environment

Copy `.env.example` to `.env`. Never commit `.env`.

| Variable | Required | Description |
|----------|----------|-------------|
| `OCEAN_API_KEY` | Yes | Ocean.io API token |
| `PROSPEO_API_KEY` | Yes | Prospeo API key |
| `PROSPEO_API_KEY_2` | No | Second Prospeo key for rate-limit failover |
| `BREVO_API_KEY` | Yes | Brevo transactional email API key |
| `SENDER_NAME` | Yes | Outgoing email display name |
| `SENDER_EMAIL` | Yes | Verified Brevo sender address |
| `EMAIL_SEND_DELAY_SECONDS` | No | Delay between sends (default: 2) |
| `PROSPEO_MAX_CONTACTS_PER_RUN` | No | Max contacts per pipeline run (default: 10) |
| `PROSPEO_SEED_CONTACTS_TARGET` | No | Min seed-company contacts to prioritize (default: 2) |

## Project layout

```
├── main.py
├── config.py
├── check_keys.py
├── pipeline/
│   ├── constants.py
│   ├── models.py
│   ├── email_composer.py
│   ├── prospeo_client.py
│   ├── stage1_ocean.py
│   ├── stage2_prospeo.py
│   ├── stage3_prospeo_enrich.py
│   └── stage4_brevo.py
├── static/
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── .env.example
└── requirements.txt
```

## API

| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | Frontend |
| GET | `/api/run-pipeline?domain=` | SSE pipeline stream |
| POST | `/api/send-emails` | Send email drafts |
| GET | `/api/health` | Health check |
