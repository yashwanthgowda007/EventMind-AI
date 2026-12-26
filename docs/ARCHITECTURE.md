# Architecture Diagram — College Event Planning Assistant

This document explains the system architecture in a simple, viva-ready way.

## High-Level System Architecture

```mermaid
flowchart TB
    User["Student / Faculty User"] --> UI["Streamlit UI<br/>(Port 8501)<br/>6 Pages"]

    UI -->|"1. Submit Request"| N8N_In["n8n Intake Webhook<br/>(Port 5678)<br/>event_request_intake.json"]
    N8N_In -->|"2. Register & Trigger"| API["FastAPI Bridge<br/>(Port 8502)"]
    API --> LG["LangGraph Orchestrator<br/>(Shared State + SqliteSaver)"]
    UI -.->|"Direct Run / Resume HITL"| LG

    subgraph DataLayer["Local Persistence Layer"]
        DB[("SQLite DB<br/>data/college_events.db<br/>Requests, Proposals, Logs,<br/>A2A Traces, Decisions, Emails")]
        CKPT[("SQLite Checkpoints<br/>data/langgraph_checkpoints.db<br/>HITL Pause/Resume State")]
        CHROMA[("ChromaDB Vector Store<br/>ONNX all-MiniLM-L6-v2<br/>3 Sample College PDFs")]
    end

    LG --> DB
    LG --> CKPT
    LG -->|"3. RAG Query"| CHROMA

    subgraph CrewAI["CrewAI Multi-Agent Collaboration"]
        Planner["Event Planner Agent<br/>(CrewAI)"]
        Budget["Budget Reviewer Agent<br/>(CrewAI, context=[plan_task])"]
        Planner --> Budget
    end

    LG -->|"4. Run Collaborative Crew"| CrewAI
    CrewAI --> LLM["Configurable LLM<br/>Ollama Local (qwen2.5:1.5b)<br/>or Gemini / Groq / OpenAI"]

    subgraph A2AProcess["Separate OS Process (Port 9100)"]
        Policy["Policy Reviewer Agent<br/>(a2a-sdk v1.4 JSON-RPC Server)<br/>/.well-known/agent-card.json"]
        Policy --> CHROMA
        Policy --> LLM
    end

    LG -->|"5. Real A2A Protocol<br/>(AgentCard + JSON-RPC SendMessage)"| Policy

    LG -->|"6. Pause (interrupt)"| Faculty["Faculty Coordinator<br/>(Genuine Human Decision)"]
    Faculty -->|"Approve / Revise / Reject"| UI

    LG -->|"7. Record Decision"| N8N_Dec["n8n Decision Webhook<br/>record_faculty_decision.json"]
    LG -->|"8. If APPROVED"| N8N_Mail["n8n Email Workflow<br/>proposal_approval_email.json"]
    N8N_Mail -->|"Real SMTP"| Inbox["Test Inbox<br/>(SMTP + IMAP Verified)"]
```

## Component Responsibilities (Viva Quick Summary)

| Layer | Technology | Port / File | Purpose |
| :--- | :--- | :--- | :--- |
| **User Interface** | Streamlit | `8501` (`app/ui.py`) | 6 clean pages for students and faculty |
| **Workflow Orchestrator** | LangGraph + `SqliteSaver` | `app/workflow.py` | Coordinates RAG → Agents → A2A → Conflict Resolution → HITL pause/resume → Email |
| **Multi-Agent Collaboration** | CrewAI | `app/agents.py` | Event Planner + Budget Reviewer collaborate sequentially via task context |
| **Remote Agent Protocol** | Official `a2a-sdk` v1.4 | `9100` (`app/a2a_server.py`) | Separate OS process serving Policy Reviewer Agent Card + JSON-RPC endpoint |
| **RAG Knowledge Base** | ChromaDB + `pypdf` | `app/rag.py` | Indexes 3 sample college PDFs with page + section metadata and citations |
| **Automation & Email** | n8n + SMTP/IMAP | `5678` (`n8n/*.json`) | Registers requests, records decisions, sends approved emails, verifies receipt |
| **API Bridge** | FastAPI | `8502` (`app/api.py`) | Allows n8n HTTP Request nodes to invoke the Python LangGraph workflow |
| **Database** | SQLite | `data/college_events.db` | Persistent audit log for requests, proposals, A2A traces, decisions, emails |
| **LLM** | Ollama (`qwen2.5:1.5b`) or API | `app/llm_factory.py` | Local-first, configurable via `.env` (`ollama`, `gemini`, `groq`, `openai`) |
