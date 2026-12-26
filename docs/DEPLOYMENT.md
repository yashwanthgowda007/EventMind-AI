# Cloud & Docker Deployment Guide

Because this project runs **four real components** (Streamlit UI, standalone A2A Policy Reviewer server, FastAPI bridge, and n8n automation), three deployment options are provided.

> **Important (Cloud LLM):** Cloud containers typically do not run Ollama locally. Set `LLM_PROVIDER=gemini` (free tier) + `GEMINI_API_KEY`, or `LLM_PROVIDER=groq` (free tier) + `GROQ_API_KEY`, in your platform's Environment Variables panel.

---

## Option 1: Render Blueprint (Recommended Cloud Deploy)

Uses [`render.yaml`](../render.yaml) and [`Dockerfile.allinone`](../Dockerfile.allinone) to launch all 4 services inside one container and expose the Streamlit UI on Render's HTTPS URL.

1. Go to https://dashboard.render.com → **New** → **Blueprint**.
2. Connect the GitHub repository: `https://github.com/aadhi454/college-event-planning-assistant`.
3. Render detects `render.yaml` automatically. Fill in the secret environment variables:
   - `GEMINI_API_KEY` *(or switch `LLM_PROVIDER=groq` and set `GROQ_API_KEY`)*
   - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM_EMAIL`, `TEST_INBOX_EMAIL`
   - `IMAP_HOST`, `IMAP_PORT`, `IMAP_USER`, `IMAP_PASS` *(for automatic inbox receipt verification)*
4. Click **Apply**. On first boot, [`docker_entrypoint.sh`](../scripts/docker_entrypoint.sh) automatically:
   - Imports and activates all 3 n8n workflows
   - Imports the **College Event SMTP** credential (if `SMTP_*` env vars are set)
   - Starts A2A Policy Reviewer (`:9100`), FastAPI Bridge (`:8502`), n8n (`:5678`), and Streamlit (`$PORT`)

> *Tip:* For SQLite/ChromaDB persistence across redeploys, attach a Render Persistent Disk mounted at `/app/data` (and optionally `/app/.n8n`).

---

## Option 2: Railway (One-Click Docker Deploy)

Uses [`railway.json`](../railway.json) and [`Dockerfile.allinone`](../Dockerfile.allinone).

1. Go to https://railway.com → **New Project** → **Deploy from GitHub repo**.
2. Select `aadhi454/college-event-planning-assistant`.
3. Railway automatically reads `railway.json` and builds `Dockerfile.allinone`.
4. Add the same environment variables as Option 1 (`LLM_PROVIDER`, `GEMINI_API_KEY` or `GROQ_API_KEY`, `SMTP_*`, `IMAP_*`, `TEST_INBOX_EMAIL`).
5. Optionally mount a Railway Volume at `/app/data` to persist SQLite requests and ChromaDB.
6. Railway exposes the Streamlit UI over HTTPS (health check: `/_stcore/health`).

---

## Option 3: Multi-Container Docker Compose (Local or VPS)

Uses [`docker-compose.yml`](../docker-compose.yml) and [`Dockerfile`](../Dockerfile), running each service in its own isolated container with shared volumes (`app_data`, `n8n_data`).

```bash
cp .env.example .env
# Edit .env with your LLM key (or host Ollama URL) and SMTP/IMAP settings
docker compose up --build -d
```

Services exposed:
- **Streamlit UI:** http://localhost:8501
- **A2A Policy Reviewer:** http://localhost:9100/.well-known/agent-card.json
- **FastAPI Bridge:** http://localhost:8502/health
- **n8n UI:** http://localhost:5678

> **One-time n8n setup in Docker Compose:** Open http://localhost:5678, import the 3 JSON files from `/workflows` (`event_request_intake.json`, `record_faculty_decision.json`, `proposal_approval_email.json`), update the HTTP Request node URL in `event_request_intake.json` from `http://127.0.0.1:8502/events/register` to `http://api:8502/events/register`, add your **College Event SMTP** credential, and activate all 3 workflows.

---

## Verification Note

Docker is not installed in the build environment used to create these files, so the container images could not be built locally here. All YAML (`docker-compose.yml`, `render.yaml`), JSON (`railway.json`), and shell entrypoint scripts (`docker_entrypoint.sh`) were syntax-validated before pushing to GitHub.
