<div align="center">

# 🎓 EventMind-AI
### College Event Planning Assistant — Multi-Agent Systems with RAG

*A clean, beginner-friendly, end-to-end engineering assignment built with **CrewAI**, **LangGraph**, **real A2A Protocol (`a2a-sdk`)**, **ChromaDB RAG**, **n8n Automation**, **SQLite**, and **Streamlit**.*

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![CrewAI](https://img.shields.io/badge/CrewAI-1.15-FF6B35?style=for-the-badge)
![LangGraph](https://img.shields.io/badge/LangGraph-1.3-1C3C3C?style=for-the-badge)
![A2A Protocol](https://img.shields.io/badge/A2A_Protocol-v1.0_(a2a--sdk)-4285F4?style=for-the-badge)
![ChromaDB](https://img.shields.io/badge/ChromaDB-RAG-6366F1?style=for-the-badge)
![n8n](https://img.shields.io/badge/n8n-Automation-EA4B71?style=for-the-badge&logo=n8n&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-UI-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)

[![Live Demo](https://img.shields.io/badge/Live_Demo-Streamlit_Cloud-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](https://eventmind-ai-3jkte9qiow6ihd4iht46hx.streamlit.app/)

**🌐 Live App:** https://eventmind-ai-3jkte9qiow6ihd4iht46hx.streamlit.app/

</div>

> **Live Deployment Note:** The Streamlit Community Cloud URL above hosts the interactive **Streamlit UI (`app/ui.py`) + ChromaDB RAG + SQLite + LangGraph workflow**. Because Streamlit Community Cloud runs a single Python process, the separate `a2a_server.py` (`:9100`), `n8n` (`:5678`), and local Ollama LLM are shown as offline unless connected to cloud-hosted endpoints and an API key (`GEMINI_API_KEY` or `GROQ_API_KEY`) via **Streamlit Secrets**. For the full 4-service stack, use [`scripts/start_all.sh`](scripts/start_all.sh) locally or [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) (Docker / Render / Railway).

> **Disclaimer:** The three policy, venue, and cost catalogue PDFs inside [`documents/`](documents/) are clearly labeled **SAMPLE COLLEGE DOCUMENTS** created exclusively for academic demonstration. They do not represent official policies of any real institution.

---

## 📌 Overview

**EventMind-AI** helps student organizers and faculty coordinators plan, audit, resolve conflicts for, approve, and distribute college event proposals automatically — **without fabricating rules, prices, approvals, or email receipts**.

Users enter event details *(name, type, date/time, participants, budget, preferred venue, requirements)* and the system generates a cited proposal including:
- Suitable venue recommendation (capacity & noise compliant)
- Time-slot schedule (with setup/cleanup buffers & campus curfew check)
- Grounded INR expense breakdown with 10% contingency reserve
- Mandatory permissions checklist & approval tier (Tier 1 / 2 / 3)
- Policy compliance report from a **remote Policy Reviewer Agent over real A2A JSON-RPC**
- Automatic conflict detection & resolution (or escalation to faculty when unresolvable / missing evidence)
- Genuine **Human-in-the-Loop (HITL) Faculty Approval** saved in SQLite checkpoints before real SMTP email delivery via **n8n**

---

## 🏗️ System Architecture

```mermaid
flowchart TB
    User["Student / Faculty User"] --> UI["Streamlit UI<br/>(Port 8501 · 6 Pages)"]
    UI -->|"Submit Request"| N8N_In["n8n Intake Webhook<br/>(Port 5678)"]
    N8N_In -->|"Register & Trigger"| API["FastAPI Bridge<br/>(Port 8502)"]
    API --> LG["LangGraph Orchestrator<br/>(StateGraph + SqliteSaver)"]
    UI -.->|"Direct Run / HITL Resume"| LG

    subgraph Persistence["Persistence & Knowledge Layer"]
        DB[("SQLite DB<br/>Requests · Proposals · Logs<br/>A2A Traces · Decisions · Emails")]
        CKPT[("SQLite Checkpointer<br/>HITL Pause / Resume State")]
        CHROMA[("ChromaDB Vector Store<br/>ONNX all-MiniLM-L6-v2<br/>3 Sample College PDFs")]
    end

    LG --> DB
    LG --> CKPT
    LG --> CHROMA

    subgraph Crew["CrewAI Multi-Agent Collaboration"]
        Planner["Event Planner Agent"]
        Budget["Budget Reviewer Agent<br/>(context=[plan_task])"]
        Planner --> Budget
    end

    LG --> Crew
    Crew --> LLM["Configurable LLM<br/>Ollama (qwen2.5:1.5b)<br/>or Gemini / Groq / OpenAI"]

    subgraph A2A["Separate OS Process (Port 9100)"]
        Policy["Policy Reviewer Agent<br/>a2a-sdk v1.4 JSON-RPC Server<br/>/.well-known/agent-card.json"]
        Policy --> CHROMA
        Policy --> LLM
    end

    LG -->|"Real A2A Protocol<br/>AgentCard + SendMessage"| Policy
    LG -->|"interrupt()"| Faculty["Faculty Coordinator<br/>(Approve / Revise / Reject)"]
    Faculty --> UI
    LG --> N8N_Dec["n8n Decision Webhook"]
    LG -->|"If APPROVED"| N8N_Mail["n8n SMTP Email Workflow"]
    N8N_Mail -->|"Real SMTP + IMAP Check"| Inbox["Configured Test Inbox"]
```

Detailed diagrams: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/WORKFLOW.md`](docs/WORKFLOW.md)

---

## 🔄 LangGraph Workflow

```mermaid
flowchart TD
    S(["Event Request"]) --> DR["document_retrieval<br/>(ChromaDB RAG)"]
    DR --> EP["event_planner<br/>(CrewAI)"]
    EP --> BR["budget_reviewer<br/>(CrewAI)"]
    BR --> PR["policy_reviewer_a2a<br/>(Remote A2A JSON-RPC)"]
    PR --> C1{"Budget or<br/>policy conflict?"}
    C1 -->|"Yes"| CR["conflict_resolution<br/>(Venue · Budget · Curfew · Escalation)"]
    C1 -->|"No"| FP["final_proposal<br/>(Saved to SQLite)"]
    CR --> FP
    FP --> FA["faculty_approval<br/>(HITL interrupt() Checkpoint)"]
    FA --> C2{"Faculty Decision?"}
    C2 -->|"APPROVED"| EM["email_delivery<br/>(n8n SMTP + IMAP Receipt Check)"]
    C2 -->|"REVISION_REQUESTED"| EP
    C2 -->|"REJECTED"| RE["rejected_end<br/>(Email Skipped)"]
    EM --> E(["END"])
    RE --> E
```

---

## 🤖 Three Distinct Agents

| Agent | Framework / Process | Role & Responsibilities |
| :--- | :--- | :--- |
| **Event Planner Agent** | CrewAI (`app/agents.py`) | Interprets event requirements, proposes venues, activities, and schedules using retrieved RAG excerpts. |
| **Budget Reviewer Agent** | CrewAI (`app/agents.py`, `context=[plan_task]`) | Collaborates on the planner's draft, computes exact INR expenses from the Event Cost Catalogue, adds 10% contingency, and suggests approved low-cost substitutions when over budget. |
| **Policy Reviewer Agent** | **Separate OS process** via official **`a2a-sdk` v1.4** (`app/a2a_server.py`, port `9100`) | Exposes an A2A Agent Card (`/.well-known/agent-card.json`) and JSON-RPC endpoint, retrieves policy passages from ChromaDB, audits capacity/curfews/prohibited items/permissions, and escalates undocumented activities. |

---

## 📚 RAG Implementation & Sample Documents

Three clearly labeled **SAMPLE COLLEGE DOCUMENTS** (Markdown sources + generated multi-page PDFs) are ingested page-by-page using `pypdf`, chunked by section heading, embedded locally with ChromaDB's ONNX `all-MiniLM-L6-v2` model, and stored persistently:

| Sample Document | PDF File | Key Content |
| :--- | :--- | :--- |
| **College Event Guidelines (2026–2027)** | [`College_Event_Guidelines_2026_27.pdf`](documents/College_Event_Guidelines_2026_27.pdf) | Approval tiers, advance notice, curfews, fire/security/medical rules, prohibited items, permissions, escalation rules |
| **Venue Rules and Capacity (2026–2027)** | [`Venue_Rules_and_Capacity_2026_27.pdf`](documents/Venue_Rules_and_Capacity_2026_27.pdf) | 7 campus venues (capacities 50–800), acoustic & weather-backup rules, accessibility, prohibited equipment |
| **Event Cost Catalogue (2026–2027)** | [`Event_Cost_Catalogue_2026_27.pdf`](documents/Event_Cost_Catalogue_2026_27.pdf) | Internal venue rates, AV/stage/decor, catering, security, certificates, approved low-cost alternatives |

- Every recommendation cites **`[Document Name, Page X, Section Y]`**.
- Missing evidence (e.g., *drone shows, live cooking, VR headsets*, or low retrieval similarity `< 0.20`) triggers **mandatory escalation to faculty** instead of fabricating rules or prices.

---

## 🎬 How It Works — Live Walkthrough (3 Real Demos)

Try the live UI at **https://eventmind-ai-3jkte9qiow6ihd4iht46hx.streamlit.app/** using the three one-click preset buttons on **➕ Create Request**, or inspect the real captured outputs under [`docs/evidence/`](docs/evidence/).

### Flow Summary
```text
Event Request
  → 1. ChromaDB RAG (3 Sample College PDFs with page & section citations)
  → 2. Event Planner Agent (CrewAI)
  → 3. Budget Reviewer Agent (CrewAI, collaborating via context=[plan_task])
  → 4. Policy Reviewer Agent (Separate OS process via real A2A JSON-RPC)
  → 5. Conflict Resolution (Venue · Budget · Curfew · Escalation)
  → 6. Final Proposal (Saved to SQLite)
  → 7. Faculty Approval (LangGraph interrupt() checkpoint pause)
  → 8. n8n SMTP Email + Real IMAP Inbox Receipt Verification
```

### Demo 1 — ✅ Compliant Workshop (`EVT-259AB817`)
| Step | Result |
| :--- | :--- |
| **Input** | *AI & RAG Hands-On Workshop* · `65` participants · `₹18,000` budget · `CS Seminar Hall` · `10:00–16:30` |
| **RAG + CrewAI** | Calculates **`₹15,290`** *(Subtotal `₹13,900` + 10% contingency `₹1,390`)* — within budget |
| **Remote A2A (`:9100`)** | Task `7ba250a4-b927-40be-af2d-5d025f11f41a` → **`COMPLIANT`** |
| **HITL Pause** | Stops at `faculty_approval` (`has_interrupt: true`, saved in SQLite — no auto-approval) |
| **Approve + Email** | `Dr. Meera Nair` approves → n8n sends real SMTP email → IMAP verifies receipt (`verified: true`, `Message-ID: <e879b4ea-dba6-7484-9db7-4d72a27cf831@college.edu>`) → **`EMAILED`** |

### Demo 2 — ⚠️ Automatic Conflict Resolution (`EVT-F762319A`)
- **Input:** *Annual TechFest Hackathon* · `220` participants · `₹60,000` budget · `CS Seminar Hall` (max `80`) · `10:00–22:30` (past `21:00` weekday curfew) · *Full lunch, LED wall, pro photos, printed certificates, trophies, stage lighting*

| Conflict Detected | Automatic Resolution Applied | Source Citation |
| :--- | :--- | :--- |
| `CAPACITY_EXCEEDED` (`80 < 220`) | Reallocated **`CS Seminar Hall` → `Basketball Court Arena`** (cap `400`, fee `₹7,500`) | Venue Rules, Page 1 Sec 1.1 & Page 3 Sec 3.3 |
| `CURFEW_VIOLATION` (`22:30 > 21:00`) | Adjusted end time **`22:30` → `21:00`** | Guidelines, Page 1 Sec 1.3 |
| `BUDGET_EXCEEDED` (`₹1,33,650`) | Applied approved low-cost swaps → **`₹54,670`** (**saved `₹78,980`!**) | Cost Catalogue, Page 3 Sec 3.2 |

- **Result:** Resolved cleanly (`needs_escalation: false`) → paused at **`AWAITING_APPROVAL`** for faculty decision.

### Demo 3 — 🚨 Missing Evidence & Prohibited Item Escalation (`EVT-58142E3E`)
- **Input:** *SkyTech Innovation Night* · `250` participants · `₹45,000` · **`Aerial drone show, fog machine`**
- **What happens:** ChromaDB RAG flags `drone` and `aerial` as **undocumented** (`Guidelines, Page 3 Sec 3.2; Cost Catalogue, Page 1 Sec 1.2`) and the A2A Policy Reviewer flags `fog machine` as **prohibited**. Instead of inventing rules or prices, the system sets status to **`ESCALATED`**.
- **Faculty Decision:** `Dr. Meera Nair` clicks **Reject** → stored in SQLite & n8n → **email delivery is skipped** → final status **`REJECTED`**.

---

## ✅ Verified Integration Evidence

Real outputs captured from live runs are committed under [`docs/evidence/`](docs/evidence/):

| Requirement | Evidence File | Verified Result |
| :--- | :--- | :--- |
| **RAG Citations & Escalation** | [`rag_citations.json`](docs/evidence/rag_citations.json) | 26 chunks indexed across 3 sample PDFs; `drone` / `aerial` flagged as missing evidence |
| **Real A2A Communication** | [`a2a_communication.json`](docs/evidence/a2a_communication.json) | Official `a2a-sdk` v1.4 Agent Card discovery + JSON-RPC `SendMessage` wire traces (`:9100`) |
| **Conflict Resolution** | [`conflict_resolution_demo.json`](docs/evidence/conflict_resolution_demo.json) | `EVT-F762319A`: `CS Seminar Hall` → `Basketball Court Arena`, `22:30` → `21:00`, `₹1,33,650` → `₹54,670` *(saved ₹78,980)*; `EVT-58142E3E` escalated for `fog machine` + `drone` |
| **Faculty Approval & Rejection** | [`faculty_approval_rejection_demo.json`](docs/evidence/faculty_approval_rejection_demo.json) | SQLite checkpoint paused (`has_interrupt: true`); `EVT-58142E3E` rejected (no email); `EVT-259AB817` approved via n8n |
| **Real Email + IMAP Receipt** | [`email_delivery_evidence.json`](docs/evidence/email_delivery_evidence.json) | Sent via n8n SMTP node and verified by polling `imap.ethereal.email:993` (`verified: true`, matching `Message-ID`) |
| **Live CrewAI + Local LLM** | [`live_llm_agent_outputs.json`](docs/evidence/live_llm_agent_outputs.json) | Actual outputs from local Ollama `qwen2.5:1.5b` across Planner, Budget Reviewer, and remote A2A Policy Reviewer |

---

## 🖥️ Streamlit Interface (6 Pages)

1. **Dashboard** — Live metrics, service health indicators (A2A, n8n, LLM), recent requests, sample PDFs
2. **Create Event Request** — Full input form + 3 one-click viva demo presets (Compliant, Conflict Resolution, Escalation)
3. **Agent Activity** — Step-by-step execution logs + expandable live **A2A JSON-RPC wire traces**
4. **Generated Proposal** — Venue, schedule, INR expense table, permissions, conflicts/resolutions, citations, Markdown download
5. **Faculty Approval** — Genuine HITL panel (**Approve**, **Request Revision**, **Reject**) resuming persisted LangGraph SQLite checkpoints
6. **Request History** — Audit log of all requests, faculty decisions, and verified email deliveries

---

## ⚙️ Quick Start (Local)

### 1. Clone & Install
```bash
git clone https://github.com/yashwanthgowda007/EventMind-AI.git
cd EventMind-AI
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment
```bash
cp .env.example .env
```
Supported `LLM_PROVIDER` values in `.env`:
- `ollama` *(default, free & local)* — e.g. `ollama pull qwen2.5:1.5b` (fast on CPU) or `phi3:latest`
- `gemini` *(free tier)* — set `GEMINI_API_KEY`
- `groq` *(free tier)* — set `GROQ_API_KEY`
- `openai` — set `OPENAI_API_KEY`

For real email delivery & inbox verification, configure `SMTP_*`, `IMAP_*`, and `TEST_INBOX_EMAIL` (works with Ethereal Email, Mailtrap, or a Gmail App Password).

### 3. Generate Sample PDFs & Launch All Services
```bash
python scripts/generate_sample_pdfs.py
./scripts/start_all.sh
```
Or start each component in its own terminal *(great for viva demos!)*:
```bash
python -m app.a2a_server                      # Terminal 1: A2A Policy Reviewer (:9100)
python -m app.api                             # Terminal 2: FastAPI Bridge (:8502)
N8N_USER_FOLDER="$PWD/.n8n" n8n start         # Terminal 3: n8n Automation (:5678)
streamlit run app/ui.py --server.port 8501    # Terminal 4: Streamlit UI (:8501)
```

### 4. Import n8n Workflows *(one-time)*
Open http://127.0.0.1:5678, import all 3 JSON files from [`n8n/`](n8n/):
- `event_request_intake.json`
- `record_faculty_decision.json`
- `proposal_approval_email.json`

Create an SMTP credential named **`College Event SMTP`** and activate all three workflows.

### 5. Run End-to-End Evidence Script
```bash
python scripts/run_evidence_demos.py
```

---

## ☁️ Cloud & Docker Deployment

Deployment configurations are included for **Render**, **Railway**, and **Docker Compose**:

- **Render Blueprint:** [`render.yaml`](render.yaml) + [`Dockerfile.allinone`](Dockerfile.allinone)
- **Railway:** [`railway.json`](railway.json) + [`Dockerfile.allinone`](Dockerfile.allinone)
- **Docker Compose:** [`docker-compose.yml`](docker-compose.yml) + [`Dockerfile`](Dockerfile)

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for complete setup steps. *(Use `LLM_PROVIDER=gemini` or `groq` in cloud deployments since free containers don't run local Ollama.)*

---

## 📁 Project Structure

```text
EventMind-AI/
├── app/
│   ├── config.py             # Environment config (.env loader)
│   ├── db.py                 # SQLite persistence layer
│   ├── llm_factory.py        # Ollama / Gemini / Groq / OpenAI factory
│   ├── rag.py                # ChromaDB PDF ingestion, retrieval & citations
│   ├── domain_rules.py       # Exact sample catalogue tables & compliance checks
│   ├── agents.py             # CrewAI Event Planner & Budget Reviewer crew
│   ├── a2a_server.py         # Remote Policy Reviewer (a2a-sdk v1.4, port 9100)
│   ├── a2a_client.py         # Official A2A JSON-RPC client & wire tracer
│   ├── workflow.py           # LangGraph StateGraph + SqliteSaver HITL
│   ├── n8n_client.py         # n8n webhook client & IMAP receipt verifier
│   ├── api.py                # FastAPI bridge for n8n (port 8502)
│   └── ui.py                 # 6-page Streamlit web interface (port 8501)
├── documents/                # 3 sample college documents (MD + generated PDFs)
├── n8n/                      # 3 exported n8n workflow JSON files
├── docs/
│   ├── ARCHITECTURE.md       # System architecture diagram & summary
│   ├── WORKFLOW.md           # LangGraph state machine diagram
│   ├── DEPLOYMENT.md         # Render, Railway & Docker Compose guide
│   └── evidence/             # Live verified integration evidence JSONs
├── scripts/
│   ├── generate_sample_pdfs.py
│   ├── start_all.sh
│   ├── docker_entrypoint.sh
│   └── run_evidence_demos.py
├── Dockerfile                # Multi-container Python image
├── Dockerfile.allinone       # Single-container image (Python + Node + n8n)
├── docker-compose.yml
├── render.yaml
├── railway.json
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 💡 Viva Quick Q&A

- **Why use both CrewAI and LangGraph?** CrewAI handles *agent collaboration* (Event Planner → Budget Reviewer sharing task context), while LangGraph handles *workflow orchestration* (shared state, conditional routing, conflict loop, and SQLite HITL checkpointing).
- **How is A2A genuine and not simulated?** `app/a2a_server.py` runs as its own separate OS process on port `9100` built with Google's official `a2a-sdk` v1.4, exposing `/.well-known/agent-card.json` and a JSON-RPC `SendMessage` endpoint. `app/a2a_client.py` discovers the Agent Card and logs full wire traces to SQLite (`docs/evidence/a2a_communication.json`).
- **How does the system prevent hallucinated rules or prices?** Exact venue capacities, INR prices, and safety formulas live in grounded sample documents (`documents/*.pdf`) and `app/domain_rules.py`. Undocumented requests (*drone shows, live cooking, VR headsets*) automatically escalate to faculty instead of guessing.
- **How is email delivery actually verified?** After n8n sends via SMTP, `app/n8n_client.py` connects to the destination inbox over **IMAP** and matches the exact `Subject` and `Message-ID` (`verified: true`). A send-node success alone is never treated as proof of receipt.

---

## 🔒 Security & Integrity Notes

- `.env`, API keys, SMTP/IMAP passwords, `data/`, `logs/`, and `.n8n/` are excluded via [`.gitignore`](.gitignore) and [`.dockerignore`](.dockerignore).
- No proposal is ever auto-approved — faculty approval is enforced by LangGraph's `interrupt()` + SQLite checkpoint.
- Email delivery is verified by checking the actual destination inbox over IMAP rather than trusting SMTP send-node status alone.
