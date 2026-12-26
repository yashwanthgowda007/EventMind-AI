"""Central configuration loaded from environment variables (.env)."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

# Load Streamlit Community Cloud secrets (if present) without overriding explicit env vars
try:
    import streamlit as _st  # type: ignore

    for _k, _v in dict(_st.secrets).items():
        if isinstance(_v, (str, int, float, bool)) and _k not in os.environ:
            os.environ[_k] = str(_v)
except Exception:
    pass

# Prevent CrewAI interactive tracing prompts and exit hangs in local/CLI runs
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

DOCUMENTS_DIR = ROOT_DIR / "documents"
DATA_DIR = ROOT_DIR / "data"
DOCS_DIR = ROOT_DIR / "docs"
EVIDENCE_DIR = DOCS_DIR / "evidence"

DATA_DIR.mkdir(parents=True, exist_ok=True)
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)


def _path(env_name: str, default_rel: str) -> Path:
    val = os.getenv(env_name, default_rel)
    p = Path(val)
    return p if p.is_absolute() else (ROOT_DIR / p)


# --- LLM settings ---
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

# --- Persistence ---
SQLITE_DB_PATH = _path("SQLITE_DB_PATH", "data/college_events.db")
CHECKPOINT_DB_PATH = _path("CHECKPOINT_DB_PATH", "data/langgraph_checkpoints.db")
CHROMA_PERSIST_DIR = _path("CHROMA_PERSIST_DIR", "data/chroma_db")

# --- A2A Policy Reviewer server ---
A2A_SERVER_HOST = os.getenv("A2A_SERVER_HOST", "127.0.0.1")
A2A_SERVER_PORT = int(os.getenv("A2A_SERVER_PORT", "9100"))
A2A_SERVER_URL = os.getenv("A2A_SERVER_URL", f"http://{A2A_SERVER_HOST}:{A2A_SERVER_PORT}").rstrip("/")

# --- FastAPI bridge for n8n ---
API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "8502"))
API_BASE_URL = os.getenv("API_BASE_URL", f"http://{API_HOST}:{API_PORT}").rstrip("/")

# --- n8n webhooks ---
N8N_BASE_URL = os.getenv("N8N_BASE_URL", "http://127.0.0.1:5678").rstrip("/")
N8N_INTAKE_WEBHOOK_URL = os.getenv(
    "N8N_INTAKE_WEBHOOK_URL", f"{N8N_BASE_URL}/webhook/event-request-intake"
)
N8N_APPROVAL_WEBHOOK_URL = os.getenv(
    "N8N_APPROVAL_WEBHOOK_URL", f"{N8N_BASE_URL}/webhook/proposal-approval-email"
)
N8N_DECISION_WEBHOOK_URL = os.getenv(
    "N8N_DECISION_WEBHOOK_URL", f"{N8N_BASE_URL}/webhook/record-faculty-decision"
)
N8N_ENABLED = os.getenv("N8N_ENABLED", "true").strip().lower() in ("1", "true", "yes")

# --- Email / SMTP & IMAP verification ---
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.ethereal.email")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASS = os.getenv("SMTP_PASS", "").strip()
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "event-assistant@college.edu")
TEST_INBOX_EMAIL = os.getenv("TEST_INBOX_EMAIL", "").strip()

IMAP_HOST = os.getenv("IMAP_HOST", "imap.ethereal.email")
IMAP_PORT = int(os.getenv("IMAP_PORT", "993"))
IMAP_USER = os.getenv("IMAP_USER", "").strip()
IMAP_PASS = os.getenv("IMAP_PASS", "").strip()

# --- Streamlit ---
STREAMLIT_PORT = int(os.getenv("STREAMLIT_PORT", "8501"))
