# 🎓 College Event Planning Assistant

**Assignment:** Multi-Agent Systems with RAG  
A clean, beginner-friendly, end-to-end **College Event Planning Assistant** combining **CrewAI**, **LangGraph**, **real A2A Protocol (`a2a-sdk`)**, **ChromaDB RAG**, **n8n automation**, **SQLite**, **Streamlit**, and a **local Ollama / configurable free-tier LLM**.

> **Disclaimer:** The three policy/venue/cost PDFs in `documents/` are clearly labeled **SAMPLE COLLEGE DOCUMENTS** created solely for this academic demonstration.

---

## ✨ Features & Mandatory Integrations

- **Three Distinct Agents:**
  1. **Event Planner Agent** *(CrewAI)* — understands requirements, suggests venues, activities, and schedules.
  2. **Budget Reviewer Agent** *(CrewAI)* — collaborates using the Planner's output (`context=[plan_task]`), calculates exact INR costs from the Event Cost Catalogue, and recommends approved low-cost alternatives.
  3. **Policy Reviewer Agent** *(Separate OS process via official `a2a-sdk` v1.4 JSON-RPC)* — exposes an A2A Agent Card at `/.well-known/agent-card.json`, retrieves policy excerpts via ChromaDB, audits guidelines/venue rules, and returns structured compliance reports over A2A.
- **Real RAG with Citations (`app/rag.py`):**
  - Paginated PDFs generated from Markdown sources so citations include exact **Document Name, Page Number, and Section**.
  - Persistent ChromaDB vector store with local ONNX `all-MiniLM-L6-v2` embeddings.
  - Missing-evidence detection (e.g., *drone show*, *live cooking*, *VR headsets*, *low similarity*) automatically escalates to faculty instead of inventing rules or prices.
- **Automatic Conflict Detection & Resolution:**
  - Capacity exceeded → reallocates to a suitable venue.
  - Over budget → applies approved low-cost catalogue substitutions.
  - Curfew violation → adjusts end time within campus curfew.
  - Unresolvable/prohibited/undocumented → escalates to faculty.
- **LangGraph Workflow with SQLite Checkpointing (`app/workflow.py`):**
  - Conditional routing for conflicts, revisions, approvals, and rejections.
  - Human-in-the-loop pause (`interrupt()`) saved in `data/langgraph_checkpoints.db` so execution resumes cleanly after a genuine faculty decision.
- **n8n Automation & Verified Email (`n8n/*.json`):**
  - Three exported workflows: Event Request Intake, Faculty Decision Recording, and Approved Proposal Email Delivery.
  - Real SMTP delivery + **IMAP inbox receipt verification** (`app/n8n_client.py`). Never fabricates delivery or receipt.
- **Streamlit UI (`app/ui.py`):**
  - 6 pages: Dashboard, Create Event Request, Agent Activity (with live A2A wire traces), Generated Proposal, Faculty Approval, and Request History.

---

## 📁 Project Structure

```
college-event-planner/
├── app/
│   ├── config.py          # Environment config (.env)
│   ├── db.py              # SQLite persistence layer
│   ├── llm_factory.py     # Ollama / Gemini / Groq / OpenAI factory
│   ├── rag.py             # ChromaDB PDF ingestion, retrieval, citations
│   ├── domain_rules.py    # Exact sample catalogue tables & safety checks
│   ├── agents.py          # CrewAI Event Planner & Budget Reviewer crew
│   ├── a2a_server.py      # Standalone A2A Policy Reviewer server (port 9100)
│   ├── a2a_client.py      # Real a2a-sdk JSON-RPC client + wire tracer
│   ├── workflow.py        # LangGraph StateGraph + SqliteSaver HITL
│   ├── n8n_client.py      # n8n webhook client + IMAP receipt verifier
│   ├── api.py             # FastAPI bridge for n8n (port 8502)
│   └── ui.py              # Streamlit 6-page web app (port 8501)
├── documents/             # 3 sample college docs (MD + generated PDFs)
├── n8n/                   # Exported n8n workflow JSONs
├── docs/
│   ├── ARCHITECTURE.md    # Mermaid architecture diagram
│   ├── WORKFLOW.md        # Mermaid LangGraph workflow diagram
│   └── evidence/          # Captured real integration evidence JSONs
├── scripts/
│   ├── generate_sample_pdfs.py
│   ├── start_all.sh
│   └── run_evidence_demos.py
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## ⚙️ Installation & Setup

### 1. Python Environment
```bash
cd college-event-planner
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment
```bash
cp .env.example .env
# Edit .env to configure your LLM provider (defaults to local Ollama phi3:latest)
# and your SMTP/IMAP test inbox credentials.
```

Supported `LLM_PROVIDER` values:
- `ollama` (default, free & local — e.g. `ollama pull qwen2.5:1.5b` for fast CPU speed, or `phi3:latest`)
- `gemini` (free tier — set `GEMINI_API_KEY`)
- `groq` (free tier — set `GROQ_API_KEY`)
- `openai` (set `OPENAI_API_KEY`)

### 3. Generate Sample PDFs
```bash
python scripts/generate_sample_pdfs.py
```

### 4. Set Up n8n Workflows
```bash
# Install n8n (Node 20+ required)
npm install -g n8n
n8n start
```
In the n8n UI (`http://127.0.0.1:5678`):
1. Import all three JSON files from `n8n/`:
   - `event_request_intake.json`
   - `record_faculty_decision.json`
   - `proposal_approval_email.json`
2. Create an SMTP credential named **College Event SMTP** with your real test inbox (e.g., Gmail App Password, Mailtrap, or Ethereal Email).
3. Activate all three workflows.

---

## ▶️ Running the Application

Option A — One-command launcher (starts A2A Server, FastAPI Bridge, and Streamlit):
```bash
./scripts/start_all.sh
```

Option B — Separate terminals (great for viva demonstration!):
```bash
# Terminal 1: Remote Policy Reviewer Agent (A2A Server)
source .venv/bin/activate
python -m app.a2a_server

# Terminal 2: FastAPI Bridge (for n8n)
source .venv/bin/activate
python -m app.api

# Terminal 3: n8n Automation Server
n8n start

# Terminal 4: Streamlit UI
source .venv/bin/activate
streamlit run app/ui.py --server.port 8501
```

Open **`http://127.0.0.1:8501`** in your browser.  
Verify A2A Agent Card at **`http://127.0.0.1:9100/.well-known/agent-card.json`**.

---

## ☁️ Cloud & Docker Deployment

Deployment configs are included for **Render** (`render.yaml`), **Railway** (`railway.json`), and **Docker Compose** (`docker-compose.yml`):

- Single-container (Render / Railway): uses `Dockerfile.allinone` + `scripts/docker_entrypoint.sh` to auto-import/activate n8n workflows and run all 4 services.
- Multi-container (local / VPS): `docker compose up --build -d`.
- Full step-by-step guide: see [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

---

## 🧪 Running Live Evidence Demos

```bash
source .venv/bin/activate
python scripts/run_evidence_demos.py
```

All real outputs (A2A wire traces, RAG citations, conflict resolution, faculty approval/rejection, and email delivery + IMAP receipt verification) are saved under `docs/evidence/`.

---

## 🔒 Security Notes
- Never commit `.env`, API keys, or SMTP passwords.
- `.gitignore` excludes `.env`, `data/`, `logs/`, `*.db`, and `.n8n/`.
- All proposals require explicit **human faculty approval** before email delivery.
