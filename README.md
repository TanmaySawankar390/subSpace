# SCM — Send Cold Mails

Automated cold outreach: enter a company domain, run the pipeline with live progress, review or edit email drafts, and send via Brevo.

## Stack

- **Backend:** Python, FastAPI, SSE
- **Frontend:** HTML, CSS, vanilla JavaScript
- **APIs:** Ocean.io, Prospeo, Brevo

## Setup (local)

```bash
pip install -r requirements.txt
cp .env.example .env   # Windows: copy .env.example .env
# Edit .env with your API keys
uvicorn main:app --reload --port 8000
```

- Landing: http://localhost:8000/
- App: http://localhost:8000/app

## Deploy (Render — recommended)

Your repo is already on GitHub: `https://github.com/TanmaySawankar390/subSpace`

### 1. Push latest code

```bash
git add .
git commit -m "Prepare for deployment"
git push origin main
```

### 2. Create a Render web service

1. Go to [render.com](https://render.com) and sign in with GitHub.
2. **New → Web Service** → connect `TanmaySawankar390/subSpace`.
3. Settings:
   - **Runtime:** Python 3
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - **Health check path:** `/api/health`
4. Or use **New → Blueprint** and point at `render.yaml` in the repo.

### 3. Add environment variables

In Render → your service → **Environment**, add every variable from `.env.example` with your real values:

| Variable | Required |
|----------|----------|
| `OCEAN_API_KEY` | Yes |
| `PROSPEO_API_KEY` | Yes |
| `PROSPEO_API_KEY_2` | No |
| `BREVO_API_KEY` | Yes |
| `SENDER_NAME` | Yes |
| `SENDER_EMAIL` | Yes |
| `EMAIL_SEND_DELAY_SECONDS` | No |
| `PROSPEO_MAX_CONTACTS_PER_RUN` | No |
| `PROSPEO_SEED_CONTACTS_TARGET` | No |

**Never** commit `.env` — set secrets only in Render.

### 4. Deploy

Click **Deploy**. When the build finishes, open your `*.onrender.com` URL.

> **Note:** Render’s free tier sleeps after ~15 min idle. First request after sleep may take 30–60s to wake up. Pipeline runs use SSE and can take 1–3 minutes — that’s normal.

## Deploy (Docker / Railway / Fly.io)

```bash
docker build -t scm .
docker run -p 8000:8000 --env-file .env scm
```

Railway and Fly.io also work with the included `Procfile` / `Dockerfile` — set the same env vars in their dashboards.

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
| GET | `/` | Landing page |
| GET | `/app` | Campaign UI |
| GET | `/api/run-pipeline?domain=` | SSE pipeline stream |
| POST | `/api/send-emails` | Send email drafts |
| GET | `/api/health` | Health check |
