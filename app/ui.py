"""EventMind-AI — Modern Streamlit UI for the College Event Planning Assistant.

Run locally with:
    streamlit run app/ui.py --server.port 8501
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
import sys

# Ensure project root is on sys.path when invoked via `streamlit run app/ui.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st

from app import config
from app.a2a_client import check_a2a_server_health
from app.db import (
    create_event_request,
    get_a2a_traces,
    get_agent_logs,
    get_dashboard_stats,
    get_email_deliveries,
    get_event_request,
    get_faculty_decisions,
    get_latest_proposal,
    init_db,
    list_event_requests,
)
from app.domain_rules import VENUES
from app.llm_factory import get_active_llm_label
from app.n8n_client import check_n8n_health, trigger_n8n_intake
from app.rag import ingest_documents
from app.workflow import get_workflow_checkpoint_state, resume_event_workflow, start_event_workflow

init_db()

st.set_page_config(
    page_title="EventMind-AI · College Event Planning Assistant",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ---------------------------------------------------------------------------
# Custom Modern SaaS Styling (dark obsidian-indigo glass theme)
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', system-ui, -apple-system, sans-serif;
    }

    /* Tighten top padding and keep wide breathing room */
    .block-container {
        padding-top: 1.2rem !important;
        padding-bottom: 2.5rem !important;
        max-width: 1320px;
    }

    /* Soft ambient backdrop */
    .stApp {
        background:
            radial-gradient(ellipse 80% 45% at 15% -5%, rgba(99, 102, 241, 0.16), transparent 60%),
            radial-gradient(ellipse 65% 40% at 88% 0%, rgba(14, 165, 233, 0.12), transparent 55%),
            #0b1120;
    }

    /* Hide default Streamlit deploy footer clutter cleanly */
    footer { visibility: hidden; }

    /* Hero banner */
    .hero {
        background: linear-gradient(135deg, rgba(30, 41, 59, 0.88) 0%, rgba(17, 24, 39, 0.94) 55%, rgba(49, 46, 129, 0.55) 100%);
        border: 1px solid rgba(148, 163, 184, 0.18);
        border-radius: 18px;
        padding: 1.35rem 1.65rem;
        margin-bottom: 1rem;
        box-shadow: 0 12px 32px rgba(2, 6, 23, 0.45);
        backdrop-filter: blur(12px);
    }
    .hero-top {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 0.75rem;
    }
    .hero-title {
        font-size: 1.65rem;
        font-weight: 800;
        letter-spacing: -0.03em;
        background: linear-gradient(90deg, #f8fafc 0%, #c7d2fe 55%, #7dd3fc 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin: 0;
        line-height: 1.2;
    }
    .hero-sub {
        color: #94a3b8;
        font-size: 0.88rem;
        margin: 0.3rem 0 0;
    }
    .pill-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin-top: 0.8rem;
    }
    .tech-pill {
        background: rgba(99, 102, 241, 0.14);
        border: 1px solid rgba(129, 140, 248, 0.32);
        color: #c7d2fe;
        padding: 0.18rem 0.62rem;
        border-radius: 999px;
        font-size: 0.73rem;
        font-weight: 600;
    }
    .status-strip {
        display: flex;
        flex-wrap: wrap;
        gap: 0.45rem;
    }
    .status-dot-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.38rem;
        background: rgba(15, 23, 42, 0.78);
        border: 1px solid rgba(148, 163, 184, 0.22);
        border-radius: 999px;
        padding: 0.26rem 0.68rem;
        font-size: 0.75rem;
        font-weight: 500;
        color: #cbd5e1;
    }
    .dot-green { width: 8px; height: 8px; border-radius: 50%; background: #22c55e; box-shadow: 0 0 8px #22c55e; display: inline-block; }
    .dot-red   { width: 8px; height: 8px; border-radius: 50%; background: #ef4444; box-shadow: 0 0 6px rgba(239,68,68,0.6); display: inline-block; }
    .dot-amber { width: 8px; height: 8px; border-radius: 50%; background: #f59e0b; box-shadow: 0 0 6px rgba(245,158,11,0.6); display: inline-block; }

    /* KPI cards */
    .kpi-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 0.8rem;
        margin: 0.6rem 0 1.2rem;
    }
    .kpi-card {
        background: linear-gradient(180deg, rgba(17, 24, 39, 0.92), rgba(15, 23, 42, 0.82));
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 14px;
        padding: 0.95rem 1.05rem;
        transition: transform 0.18s ease, border-color 0.18s ease;
    }
    .kpi-card:hover {
        transform: translateY(-2px);
        border-color: rgba(99, 102, 241, 0.45);
    }
    .kpi-label {
        color: #94a3b8;
        font-size: 0.74rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }
    .kpi-value {
        color: #f8fafc;
        font-size: 1.65rem;
        font-weight: 800;
        margin-top: 0.25rem;
        line-height: 1.1;
    }
    .kpi-accent-indigo { border-top: 2px solid #6366f1; }
    .kpi-accent-amber  { border-top: 2px solid #f59e0b; }
    .kpi-accent-green  { border-top: 2px solid #22c55e; }
    .kpi-accent-rose   { border-top: 2px solid #f43f5e; }
    .kpi-accent-sky    { border-top: 2px solid #0ea5e9; }
    .kpi-accent-violet { border-top: 2px solid #a855f7; }

    /* Glass section cards */
    .glass-card {
        background: rgba(17, 24, 39, 0.72);
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 14px;
        padding: 1rem 1.15rem;
        margin-bottom: 0.85rem;
    }
    .agent-card {
        background: linear-gradient(135deg, rgba(17, 24, 39, 0.92), rgba(30, 41, 59, 0.65));
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 14px;
        padding: 0.95rem 1.05rem;
        margin-bottom: 0.65rem;
    }
    .agent-card-title { font-weight: 700; color: #f1f5f9; font-size: 0.95rem; margin-bottom: 0.2rem; }
    .agent-card-tag {
        display: inline-block;
        font-size: 0.69rem;
        font-weight: 600;
        padding: 0.12rem 0.5rem;
        border-radius: 999px;
        background: rgba(14, 165, 233, 0.15);
        color: #7dd3fc;
        border: 1px solid rgba(56, 189, 248, 0.3);
        margin-bottom: 0.35rem;
    }
    .agent-card-desc { color: #94a3b8; font-size: 0.82rem; line-height: 1.45; margin: 0; }

    /* Pipeline strip */
    .pipeline {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.4rem;
        background: rgba(15, 23, 42, 0.72);
        border: 1px solid rgba(148, 163, 184, 0.15);
        border-radius: 14px;
        padding: 0.75rem 0.95rem;
        margin-bottom: 1rem;
    }
    .pipe-step {
        background: rgba(30, 41, 59, 0.85);
        border: 1px solid rgba(148, 163, 184, 0.22);
        color: #e2e8f0;
        padding: 0.32rem 0.65rem;
        border-radius: 9px;
        font-size: 0.74rem;
        font-weight: 600;
    }
    .pipe-step-highlight {
        background: rgba(99, 102, 241, 0.22);
        border-color: rgba(129, 140, 248, 0.5);
        color: #c7d2fe;
    }
    .pipe-arrow { color: #64748b; font-size: 0.82rem; font-weight: 700; }

    /* Status badges */
    .badge-ok   { background: rgba(34,197,94,0.16); color: #4ade80; border: 1px solid rgba(34,197,94,0.35); padding: 2px 9px; border-radius: 99px; font-size: 0.74rem; font-weight: 600; }
    .badge-warn { background: rgba(245,158,11,0.16); color: #fbbf24; border: 1px solid rgba(245,158,11,0.35); padding: 2px 9px; border-radius: 99px; font-size: 0.74rem; font-weight: 600; }
    .badge-err  { background: rgba(244,63,94,0.16); color: #fb7185; border: 1px solid rgba(244,63,94,0.35); padding: 2px 9px; border-radius: 99px; font-size: 0.74rem; font-weight: 600; }
    .badge-info { background: rgba(56,189,248,0.16); color: #7dd3fc; border: 1px solid rgba(56,189,248,0.35); padding: 2px 9px; border-radius: 99px; font-size: 0.74rem; font-weight: 600; }

    /* Preset cards */
    .preset-card {
        background: rgba(17, 24, 39, 0.8);
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 12px;
        padding: 0.75rem 0.9rem;
        margin-bottom: 0.4rem;
    }
    .preset-title { font-weight: 700; font-size: 0.88rem; color: #f1f5f9; }
    .preset-sub { font-size: 0.77rem; color: #94a3b8; margin-top: 0.15rem; }

    /* Style Streamlit forms, expanders, and buttons */
    div[data-testid="stForm"] {
        background: rgba(17, 24, 39, 0.72);
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 16px;
        padding: 1.25rem 1.3rem;
    }
    div[data-testid="stExpander"] {
        background: rgba(17, 24, 39, 0.6);
        border: 1px solid rgba(148, 163, 184, 0.15);
        border-radius: 12px;
    }
    div.stButton > button {
        border-radius: 10px;
        font-weight: 600;
        transition: all 0.15s ease;
    }
    div.stButton > button[kind="primary"] {
        background: linear-gradient(90deg, #4f46e5 0%, #6366f1 100%);
        border: none;
        box-shadow: 0 4px 14px rgba(99, 102, 241, 0.35);
    }
    div.stButton > button[kind="primary"]:hover {
        filter: brightness(1.08);
        transform: translateY(-1px);
    }

    /* Section subheadings */
    .section-title {
        font-size: 1.05rem;
        font-weight: 700;
        color: #f1f5f9;
        margin: 0.8rem 0 0.5rem;
        letter-spacing: -0.01em;
    }
    .empty-state {
        background: rgba(17, 24, 39, 0.65);
        border: 1px dashed rgba(148, 163, 184, 0.28);
        border-radius: 14px;
        padding: 1.6rem 1.2rem;
        text-align: center;
        color: #94a3b8;
        margin: 0.5rem 0 1rem;
    }
    .empty-state strong { color: #e2e8f0; }

    /* Sidebar polish */
    section[data-testid="stSidebar"] {
        background: #0d1322;
        border-right: 1px solid rgba(148, 163, 184, 0.14);
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _status_badge(status: str) -> str:
    s = (status or "").upper()
    if s in ("APPROVED", "EMAILED", "COMPLIANT", "RESOLVED_COMPLIANT_WITH_NOTES"):
        return f'<span class="badge-ok">{s}</span>'
    if s in ("REJECTED", "ESCALATED", "ESCALATED_TO_FACULTY"):
        return f'<span class="badge-err">{s}</span>'
    if s in ("REVISION_REQUESTED", "VIOLATIONS_FOUND"):
        return f'<span class="badge-warn">{s}</span>'
    return f'<span class="badge-info">{s or "PENDING"}</span>'


def _load_evidence(filename: str) -> dict | None:
    p = ROOT / "docs" / "evidence" / filename
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


# Live health checks (cached briefly for snappy page switches)
@st.cache_data(ttl=10)
def _cached_health() -> tuple[dict, dict]:
    return check_a2a_server_health(), check_n8n_health()


a2a_st, n8n_st = _cached_health()
llm_label = get_active_llm_label()

# ---------------------------------------------------------------------------
# Hero Header (always full-width!)
# ---------------------------------------------------------------------------
a2a_dot = "dot-green" if a2a_st["online"] else "dot-red"
n8n_dot = "dot-green" if n8n_st["online"] else "dot-amber"
inbox_set = bool(config.TEST_INBOX_EMAIL)
inbox_dot = "dot-green" if inbox_set else "dot-amber"

st.markdown(
    f"""
    <div class="hero">
        <div class="hero-top">
            <div>
                <h1 class="hero-title">🎓 EventMind-AI</h1>
                <p class="hero-sub">College Event Planning Assistant · Multi-Agent Systems with RAG, Conflict Resolution & Human-in-the-Loop Approval</p>
            </div>
            <div class="status-strip">
                <span class="status-dot-pill"><span class="{a2a_dot}"></span>A2A Agent ({config.A2A_SERVER_PORT})</span>
                <span class="status-dot-pill"><span class="{n8n_dot}"></span>n8n ({'Online' if n8n_st['online'] else 'Offline'})</span>
                <span class="status-dot-pill"><span class="{inbox_dot}"></span>Inbox ({'Ready' if inbox_set else 'Unset'})</span>
            </div>
        </div>
        <div class="pill-row">
            <span class="tech-pill">CrewAI</span>
            <span class="tech-pill">LangGraph HITL</span>
            <span class="tech-pill">A2A Protocol v1.0</span>
            <span class="tech-pill">ChromaDB RAG</span>
            <span class="tech-pill">n8n SMTP + IMAP</span>
            <span class="tech-pill">SQLite</span>
            <span class="tech-pill">{llm_label}</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Clean Full-Width Top Navigation Bar (keeps mobile & split-screen super clean!)
# ---------------------------------------------------------------------------
PAGES = [
    "📊 Dashboard",
    "➕ Create Request",
    "🤖 Agent Activity",
    "📄 Proposal",
    "✅ Faculty Approval",
    "🗂️ History",
]

if "active_page" not in st.session_state:
    st.session_state["active_page"] = PAGES[0]

nav_cols = st.columns(len(PAGES))
for i, label in enumerate(PAGES):
    is_active = st.session_state["active_page"] == label
    if nav_cols[i].button(
        label,
        key=f"nav_{i}",
        type="primary" if is_active else "secondary",
        use_container_width=True,
    ):
        st.session_state["active_page"] = label
        st.rerun()

page = st.session_state["active_page"]

# Collapsible sidebar holds admin controls & live health diagnostics
with st.sidebar:
    st.markdown("### ⚙️ System Controls")
    st.markdown(
        f"**LLM Provider:** `{llm_label}`  \n"
        f"**A2A Server:** {'🟢 Online' if a2a_st['online'] else '🔴 Offline'} (`{config.A2A_SERVER_URL}`)  \n"
        f"**n8n Automation:** {'🟢 Online' if n8n_st['online'] else '🟡 Offline'} (`{config.N8N_BASE_URL}`)  \n"
        f"**Test Inbox:** `{config.TEST_INBOX_EMAIL or 'Not configured'}`"
    )
    if st.button("🔄 Refresh Health Status", use_container_width=True):
        _cached_health.clear()
        st.rerun()
    if st.button("📚 Rebuild RAG Vector Index", use_container_width=True):
        with st.spinner("Indexing 3 sample PDFs into ChromaDB..."):
            stats = ingest_documents(force_rebuild=True)
        st.success(f"Indexed {stats['chunks']} chunks from {len(stats.get('files', []))} PDFs.")
    st.divider()
    st.caption(
        "EventMind-AI · All college policy, venue, and cost PDFs are clearly labeled "
        "**SAMPLE COLLEGE DOCUMENTS** for academic demonstration."
    )


# ---------------------------------------------------------------------------
# PAGE 1: Dashboard
# ---------------------------------------------------------------------------
if page == "📊 Dashboard":
    stats = get_dashboard_stats()
    st.markdown(
        f"""
        <div class="kpi-grid">
            <div class="kpi-card kpi-accent-indigo"><div class="kpi-label">Total Requests</div><div class="kpi-value">{stats['total']}</div></div>
            <div class="kpi-card kpi-accent-amber"><div class="kpi-label">Awaiting Approval</div><div class="kpi-value">{stats['pending']}</div></div>
            <div class="kpi-card kpi-accent-green"><div class="kpi-label">Approved / Emailed</div><div class="kpi-value">{stats['approved']}</div></div>
            <div class="kpi-card kpi-accent-rose"><div class="kpi-label">Rejected</div><div class="kpi-value">{stats['rejected']}</div></div>
            <div class="kpi-card kpi-accent-sky"><div class="kpi-label">A2A Calls Logged</div><div class="kpi-value">{stats['a2a_calls']}</div></div>
            <div class="kpi-card kpi-accent-violet"><div class="kpi-label">Verified Emails</div><div class="kpi-value">{stats['verified_emails']}</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="pipeline">
            <span class="pipe-step">1. Event Request</span><span class="pipe-arrow">→</span>
            <span class="pipe-step">2. ChromaDB RAG</span><span class="pipe-arrow">→</span>
            <span class="pipe-step pipe-step-highlight">3. Event Planner</span><span class="pipe-arrow">→</span>
            <span class="pipe-step pipe-step-highlight">4. Budget Reviewer</span><span class="pipe-arrow">→</span>
            <span class="pipe-step pipe-step-highlight">5. Policy (A2A)</span><span class="pipe-arrow">→</span>
            <span class="pipe-step">6. Conflict Solver</span><span class="pipe-arrow">→</span>
            <span class="pipe-step">7. Faculty HITL</span><span class="pipe-arrow">→</span>
            <span class="pipe-step">8. n8n Email</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_l, col_r = st.columns([1.45, 1])
    with col_l:
        st.markdown('<div class="section-title">📋 Recent Event Requests</div>', unsafe_allow_html=True)
        reqs = list_event_requests()
        if not reqs:
            st.markdown(
                """
                <div class="empty-state">
                    <strong>No event requests in this instance yet.</strong><br/>
                    Switch to <strong>➕ Create Request</strong> to run a live workflow, or check
                    <strong>🤖 Agent Activity</strong> to inspect archived verified A2A & RAG evidence runs.
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button("🚀 Create Your First Event Request", type="primary"):
                st.session_state["active_page"] = "➕ Create Request"
                st.rerun()
        else:
            df = pd.DataFrame(reqs)[
                ["id", "event_name", "event_type", "event_date", "participants", "budget", "preferred_venue", "status"]
            ]
            st.dataframe(df, use_container_width=True, hide_index=True)

        st.markdown('<div class="section-title">🏛️ Campus Venue Capacities (Sample Catalogue)</div>', unsafe_allow_html=True)
        venue_df = pd.DataFrame([{"Venue": v["name"].replace(" (C-Block Hall)", ""), "Capacity": v["capacity"]} for v in VENUES])
        st.bar_chart(venue_df.set_index("Venue"), color="#6366f1", height=230)

    with col_r:
        st.markdown('<div class="section-title">🤖 Multi-Agent Roster</div>', unsafe_allow_html=True)
        st.markdown(
            """
            <div class="agent-card">
                <div class="agent-card-tag">CrewAI · Local</div>
                <div class="agent-card-title">Event Planner Agent</div>
                <p class="agent-card-desc">Understands requirements, builds schedules with setup/cleanup buffers, and proposes compliant venues using RAG passages.</p>
            </div>
            <div class="agent-card">
                <div class="agent-card-tag">CrewAI · Collaborative</div>
                <div class="agent-card-title">Budget Reviewer Agent</div>
                <p class="agent-card-desc">Reviews the Planner's draft, computes exact INR costs from the Cost Catalogue, adds 10% contingency, and suggests cheaper swaps.</p>
            </div>
            <div class="agent-card">
                <div class="agent-card-tag">A2A Protocol v1.0 · Separate Process</div>
                <div class="agent-card-title">Policy Reviewer Agent</div>
                <p class="agent-card-desc">Serves an Agent Card on port 9100, audits guidelines, curfews, capacities & prohibited items, and escalates missing evidence.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown('<div class="section-title">📚 Sample RAG Documents</div>', unsafe_allow_html=True)
        for pdf in sorted((ROOT / "documents").glob("*.pdf")):
            st.markdown(
                f"""
                <div class="glass-card" style="padding:0.65rem 0.9rem; margin-bottom:0.45rem;">
                    <span style="color:#e2e8f0;font-weight:600;font-size:0.84rem;">📄 {pdf.name}</span>
                    <span style="float:right;color:#64748b;font-size:0.75rem;">{pdf.stat().st_size // 1024} KB · SAMPLE</span>
                </div>
                """,
                unsafe_allow_html=True,
            )


# ---------------------------------------------------------------------------
# PAGE 2: Create Event Request
# ---------------------------------------------------------------------------
elif page == "➕ Create Request":
    st.markdown('<div class="section-title" style="font-size:1.3rem;">➕ Create Event Request</div>', unsafe_allow_html=True)
    st.caption("Choose a one-click viva demo preset below or fill in your own campus event details.")

    preset = st.session_state.get("preset", {})
    p1, p2, p3 = st.columns(3)
    with p1:
        st.markdown(
            '<div class="preset-card"><div class="preset-title">✅ Compliant Workshop</div><div class="preset-sub">65 guests · ₹18,000 · CS Seminar Hall · Passes cleanly</div></div>',
            unsafe_allow_html=True,
        )
        if st.button("Load Workshop Preset", use_container_width=True):
            st.session_state["preset"] = {
                "event_name": "AI & RAG Hands-On Workshop",
                "event_type": "Technical Workshop",
                "participants": 65,
                "budget": 18000,
                "preferred_venue": "CS Seminar Hall",
                "end_time": "16:30",
                "requirements": "Projector, basic PA, standard snack box, digital certificates, student club photos, Wi-Fi.",
            }
            st.rerun()
    with p2:
        st.markdown(
            '<div class="preset-card"><div class="preset-title">⚠️ Conflict Resolution Demo</div><div class="preset-sub">220 guests · ₹60,000 · Triggers venue, curfew & cost fixes</div></div>',
            unsafe_allow_html=True,
        )
        if st.button("Load Conflict Preset", use_container_width=True):
            st.session_state["preset"] = {
                "event_name": "Annual TechFest Hackathon",
                "event_type": "Hackathon",
                "participants": 220,
                "budget": 60000,
                "preferred_venue": "CS Seminar Hall",
                "end_time": "22:30",
                "requirements": "Full lunch meal, LED wall, professional photography, printed certificates, trophies, Wi-Fi, stage lighting.",
            }
            st.rerun()
    with p3:
        st.markdown(
            '<div class="preset-card"><div class="preset-title">🚨 Missing Evidence Escalation</div><div class="preset-sub">250 guests · Drone show + fog machine · Escalates to faculty</div></div>',
            unsafe_allow_html=True,
        )
        if st.button("Load Escalation Preset", use_container_width=True):
            st.session_state["preset"] = {
                "event_name": "SkyTech Innovation Night",
                "event_type": "Cultural / Tech",
                "participants": 250,
                "budget": 45000,
                "preferred_venue": "Amphitheatre",
                "end_time": "21:00",
                "requirements": "Aerial drone show, fog machine, snacks, basic PA, student photography.",
            }
            st.rerun()

    venue_names = [v["name"] for v in VENUES]
    default_venue = preset.get("preferred_venue", "CS Seminar Hall")
    v_idx = venue_names.index(default_venue) if default_venue in venue_names else 0

    with st.form("event_request_form"):
        c1, c2 = st.columns(2)
        with c1:
            event_name = st.text_input("Event Name *", value=preset.get("event_name", ""), placeholder="e.g., AI & RAG Hands-On Workshop")
            event_type = st.selectbox(
                "Event Type *",
                ["Technical Workshop", "Hackathon", "Seminar", "Conference", "Cultural Fest", "Sports Event", "Quiz / Debate"],
                index=0,
            )
            event_date = st.date_input("Event Date *", value=date.today() + timedelta(days=25))
            participants = st.number_input("Number of Participants *", min_value=1, max_value=2000, value=int(preset.get("participants", 65)))
        with c2:
            budget = st.number_input("Available Budget (₹ INR) *", min_value=0, max_value=1000000, value=int(preset.get("budget", 18000)), step=1000)
            preferred_venue = st.selectbox("Preferred Venue *", venue_names, index=v_idx)
            tc1, tc2 = st.columns(2)
            start_time = tc1.text_input("Start Time (HH:MM)", value="10:00")
            end_time = tc2.text_input("End Time (HH:MM)", value=preset.get("end_time", "16:30"))
            requester_email = st.text_input("Recipient / Test Inbox Email", value=config.TEST_INBOX_EMAIL)

        requirements = st.text_area(
            "Event Requirements *",
            value=preset.get("requirements", ""),
            height=105,
            placeholder="e.g., Projector, Wi-Fi, standard snack box, digital certificates, student media photos...",
        )

        opt1, opt2 = st.columns(2)
        use_llm = opt1.checkbox("Use Live LLM (CrewAI agents via configured Ollama/API)", value=True)
        use_n8n = opt2.checkbox("Submit via n8n Intake Webhook (when online)", value=n8n_st["online"])

        submitted = st.form_submit_button("🚀 Submit & Run Multi-Agent Workflow", type="primary", use_container_width=True)

    if submitted:
        if not event_name.strip() or not requirements.strip():
            st.error("Please enter both Event Name and Event Requirements.")
        else:
            payload = {
                "event_name": event_name.strip(),
                "event_type": event_type,
                "event_date": str(event_date),
                "event_start_time": start_time.strip(),
                "event_end_time": end_time.strip(),
                "participants": int(participants),
                "budget": float(budget),
                "preferred_venue": preferred_venue,
                "requirements": requirements.strip(),
                "requester_email": requester_email.strip(),
            }
            if use_n8n and n8n_st["online"]:
                with st.spinner("Sending request via n8n intake webhook → FastAPI → LangGraph..."):
                    n8n_res = trigger_n8n_intake({**payload, "use_llm": use_llm, "trigger_workflow": True})
                if n8n_res.get("ok"):
                    st.success("Event registered via n8n webhook and paused for Faculty Approval!")
                    st.json(n8n_res.get("response", {}))
                    api_res = (n8n_res.get("response") or {}).get("api_result", {})
                    if api_res.get("request_id"):
                        st.session_state["selected_request_id"] = api_res["request_id"]
                else:
                    st.warning(f"n8n intake unreachable ({n8n_res.get('error') or n8n_res.get('status_code')}); running workflow directly.")
                    ev = create_event_request(payload)
                    with st.spinner("Running RAG → CrewAI → A2A Policy Reviewer → Conflict Resolution..."):
                        wf_res = start_event_workflow(ev, use_llm=use_llm)
                    st.session_state["selected_request_id"] = ev["id"]
                    st.success(f"Completed planning for `{ev['id']}` — status: **{wf_res.get('final_status')}**.")
            else:
                ev = create_event_request(payload)
                with st.spinner("Running RAG → CrewAI Planner & Budget Reviewer → Remote A2A → Conflict Resolution..."):
                    wf_res = start_event_workflow(ev, use_llm=use_llm)
                st.session_state["selected_request_id"] = ev["id"]
                st.success(
                    f"Completed workflow for **`{ev['id']}`**! Proposal `{wf_res.get('proposal_id')}` "
                    f"is now **{wf_res.get('final_status')}**. Switch to **📄 Proposal** or **✅ Faculty Approval**."
                )


# ---------------------------------------------------------------------------
# PAGE 3: Agent Activity & A2A Protocol Traces
# ---------------------------------------------------------------------------
elif page == "🤖 Agent Activity":
    st.markdown('<div class="section-title" style="font-size:1.3rem;">🤖 Agent Activity & A2A Traces</div>', unsafe_allow_html=True)
    reqs = list_event_requests()
    req_options = ["All Requests"] + [f"{r['id']} — {r['event_name']}" for r in reqs]
    sel = st.selectbox("Filter live logs by request", req_options)
    req_id = None if sel == "All Requests" else sel.split(" — ")[0]

    logs = get_agent_logs(req_id)
    traces = get_a2a_traces(req_id)

    tab_live, tab_a2a, tab_arch = st.tabs(["Live Execution Logs", "Live A2A Wire Traces", "Archived Verification Evidence"])

    with tab_live:
        if not logs:
            st.markdown(
                '<div class="empty-state"><strong>No live logs yet.</strong><br/>Submit an event request or view verified runs in the <strong>Archived Verification Evidence</strong> tab.</div>',
                unsafe_allow_html=True,
            )
        else:
            for entry in logs:
                with st.expander(f"[{entry['created_at']}] **{entry['agent_name']}** → `{entry['stage']}` ({entry['request_id']})", expanded=(req_id is not None)):
                    st.write(entry["message"])
                    if entry["details"]:
                        st.json(entry["details"])

    with tab_a2a:
        if not traces:
            st.markdown(
                '<div class="empty-state"><strong>No live A2A traces in this DB yet.</strong><br/>Check <strong>Archived Verification Evidence</strong> to inspect real captured <code>a2a-sdk</code> JSON-RPC traces.</div>',
                unsafe_allow_html=True,
            )
        else:
            for t in traces:
                with st.expander(f"Task `{t['task_id']}` · HTTP {t['http_status']} · {t['latency_ms']} ms · {t['request_id']}"):
                    st.caption(f"Agent Card: `{t['agent_card_url']}` | RPC Endpoint: `{t['rpc_url']}`")
                    c1, c2 = st.columns(2)
                    c1.markdown("**A2A Request Payload**")
                    c1.json(t["request_payload"])
                    c2.markdown("**A2A Response Payload**")
                    c2.json(t["response_payload"])

    with tab_arch:
        st.caption("Real captured outputs saved under `docs/evidence/` during local end-to-end verification runs.")
        ev_a2a = _load_evidence("a2a_communication.json")
        ev_rag = _load_evidence("rag_citations.json")
        ev_email = _load_evidence("email_delivery_evidence.json")
        ev_llm = _load_evidence("live_llm_agent_outputs.json")

        if ev_llm:
            with st.expander("Live CrewAI + Ollama (qwen2.5:1.5b) Agent Outputs", expanded=True):
                st.json(ev_llm)
        if ev_rag:
            with st.expander("ChromaDB RAG Citations & Missing Evidence Escalation"):
                st.dataframe(pd.DataFrame(ev_rag.get("citations", [])), use_container_width=True, hide_index=True)
                for m in ev_rag.get("missing_evidence_escalations", []):
                    st.warning(m)
        if ev_a2a:
            with st.expander(f"Captured A2A JSON-RPC Wire Traces ({len(ev_a2a.get('traces', []))} calls)"):
                for t in ev_a2a.get("traces", [])[:2]:
                    st.markdown(f"**Task ID:** `{t.get('task_id')}` · **HTTP:** `{t.get('http_status')}` · **Latency:** `{t.get('latency_ms')} ms`")
                    st.json(t.get("response_payload", {}))
        if ev_email:
            with st.expander("Real SMTP + IMAP Email Receipt Verification"):
                st.json(ev_email)


# ---------------------------------------------------------------------------
# PAGE 4: Generated Proposal
# ---------------------------------------------------------------------------
elif page == "📄 Proposal":
    st.markdown('<div class="section-title" style="font-size:1.3rem;">📄 Generated Event Proposal</div>', unsafe_allow_html=True)
    reqs = list_event_requests()
    if not reqs:
        st.markdown(
            '<div class="empty-state"><strong>No live proposals generated in this instance yet.</strong><br/>Go to <strong>➕ Create Request</strong> to generate a fresh proposal — or inspect a real archived conflict-resolution run below.</div>',
            unsafe_allow_html=True,
        )
        ev_conf = _load_evidence("conflict_resolution_demo.json")
        if ev_conf:
            with st.expander("Inspect Archived Verified Conflict Resolution Demo (`docs/evidence/conflict_resolution_demo.json`)", expanded=True):
                auto = ev_conf.get("auto_resolved_case", {})
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Original Venue", auto.get("original_preferred_venue", "-"))
                c2.metric("Resolved Venue", auto.get("resolved_venue", "-"))
                c3.metric("Budget (INR)", f"₹{auto.get('available_budget_inr', 0):,.0f}")
                c4.metric("Optimized Total", f"₹{auto.get('resolved_grand_total_inr', 0):,.0f}")
                st.markdown("**Detected Conflicts:**")
                for c in auto.get("conflicts", []):
                    st.warning(f"**[{c.get('severity','')}] {c['type']}**: {c['issue']}  \n*{c.get('citation','')}*")
                st.markdown("**Applied Resolutions:**")
                for r in auto.get("resolutions", []):
                    st.success(f"**{r['action']}:** {r['detail']}")
    else:
        ids = [r["id"] for r in reqs]
        default_idx = ids.index(st.session_state["selected_request_id"]) if st.session_state.get("selected_request_id") in ids else 0
        sel_label = st.selectbox(
            "Select Event Request",
            [f"{r['id']} — {r['event_name']} ({r['status']})" for r in reqs],
            index=default_idx,
        )
        req_id = sel_label.split(" — ")[0]
        req = get_event_request(req_id)
        prop = get_latest_proposal(req_id)
        if not prop:
            st.warning("No proposal generated for this request yet.")
        else:
            st.markdown(
                f"**Proposal ID:** `{prop['id']}` (v{prop['version']}) &nbsp;·&nbsp; "
                f"**Status:** {_status_badge(req['status'])} &nbsp;·&nbsp; "
                f"**Policy:** {_status_badge(prop['policy_status'])}",
                unsafe_allow_html=True,
            )

            st.markdown(
                f"""
                <div class="kpi-grid">
                    <div class="kpi-card kpi-accent-indigo"><div class="kpi-label">Recommended Venue</div><div class="kpi-value" style="font-size:1.15rem;">{prop['recommended_venue'] or 'N/A'}</div></div>
                    <div class="kpi-card kpi-accent-sky"><div class="kpi-label">Grand Total (incl. 10%)</div><div class="kpi-value">₹{prop['grand_total']:,.0f}</div></div>
                    <div class="kpi-card kpi-accent-green"><div class="kpi-label">Available Budget</div><div class="kpi-value">₹{req['budget']:,.0f}</div></div>
                    <div class="kpi-card kpi-accent-amber"><div class="kpi-label">Conflicts Detected</div><div class="kpi-value">{len(prop['conflicts'])}</div></div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if prop["needs_escalation"]:
                st.error("⚠️ **Escalation Required:** " + " | ".join(prop["escalation_reasons"]))

            t1, t2, t3, t4 = st.tabs(["Full Proposal", "Budget Breakdown", "Conflicts & Permissions", "RAG Citations"])
            with t1:
                st.markdown(prop["proposal_markdown"])
                st.download_button(
                    "⬇️ Download Proposal (.md)",
                    data=prop["proposal_markdown"],
                    file_name=f"{prop['id']}.md",
                    mime="text/markdown",
                )
            with t2:
                if prop["budget_breakdown"]:
                    bdf = pd.DataFrame(prop["budget_breakdown"])
                    st.bar_chart(bdf.set_index("item")["total"], color="#0ea5e9", height=240)
                    st.dataframe(bdf, use_container_width=True, hide_index=True)
                st.caption(
                    f"Subtotal: ₹{prop['estimated_total']:,.2f} · "
                    f"Contingency (10%): ₹{prop['contingency_amount']:,.2f} · "
                    f"Grand Total: ₹{prop['grand_total']:,.2f}"
                )
            with t3:
                st.markdown('<div class="section-title">Detected Conflicts</div>', unsafe_allow_html=True)
                if not prop["conflicts"]:
                    st.success("No conflicts detected.")
                else:
                    for c in prop["conflicts"]:
                        st.warning(f"**[{c.get('severity','')}] {c['type']}**: {c['issue']}  \n*Source: {c.get('citation','')}*")
                st.markdown('<div class="section-title">Applied Resolutions</div>', unsafe_allow_html=True)
                if not prop["resolutions"]:
                    st.info("No automatic adjustments required.")
                else:
                    for r in prop["resolutions"]:
                        st.success(f"**{r['action']}:** {r['detail']}")
                st.markdown('<div class="section-title">Required Permissions</div>', unsafe_allow_html=True)
                for p in prop["permissions"]:
                    st.markdown(f"- ✅ {p}")
            with t4:
                if prop["citations"]:
                    st.dataframe(pd.DataFrame(prop["citations"]), use_container_width=True, hide_index=True)
                else:
                    st.info("No citations stored.")


# ---------------------------------------------------------------------------
# PAGE 5: Faculty Approval (Human-in-the-Loop)
# ---------------------------------------------------------------------------
elif page == "✅ Faculty Approval":
    st.markdown('<div class="section-title" style="font-size:1.3rem;">✅ Faculty Approval (Human-in-the-Loop)</div>', unsafe_allow_html=True)
    st.caption("Proposals pause at a LangGraph SQLite checkpoint until a genuine faculty decision is submitted. No auto-approval is ever performed.")

    reqs = list_event_requests()
    pending = [r for r in reqs if r["status"] in ("AWAITING_APPROVAL", "ESCALATED", "REVISION_REQUESTED")]
    target_list = pending if pending else reqs

    if not target_list:
        st.markdown(
            '<div class="empty-state"><strong>No proposals awaiting review yet.</strong><br/>Create an event request first to test the SQLite checkpoint pause & resume flow.</div>',
            unsafe_allow_html=True,
        )
    else:
        sel = st.selectbox(
            "Select Proposal to Review",
            [f"{r['id']} — {r['event_name']} [{r['status']}]" for r in target_list],
        )
        req_id = sel.split(" — ")[0]
        prop = get_latest_proposal(req_id)
        ckpt = get_workflow_checkpoint_state(req_id)

        if ckpt:
            st.info(f"LangGraph Checkpoint · Next Node: `{ckpt['next_nodes']}` · Paused for HITL: **{ckpt['has_interrupt']}**")

        if prop:
            with st.expander("View Full Proposal Before Deciding", expanded=True):
                st.markdown(prop["proposal_markdown"])

        st.markdown('<div class="section-title">Submit Faculty Decision</div>', unsafe_allow_html=True)
        fc1, fc2 = st.columns([1, 2])
        faculty_name = fc1.text_input("Faculty Coordinator Name *", value="Dr. Meera Nair")
        comments = fc2.text_area("Comments / Conditions / Revision Feedback", height=90)

        b1, b2, b3 = st.columns(3)
        approve_btn = b1.button("✅ Approve & Deliver Email", type="primary", use_container_width=True)
        revise_btn = b2.button("🔄 Request Revision", use_container_width=True)
        reject_btn = b3.button("❌ Reject Proposal", use_container_width=True)

        chosen_decision = "APPROVED" if approve_btn else ("REVISION_REQUESTED" if revise_btn else ("REJECTED" if reject_btn else None))
        if chosen_decision:
            if not faculty_name.strip():
                st.error("Faculty Coordinator Name is required.")
            elif not ckpt or not ckpt.get("has_interrupt"):
                st.warning("This workflow is already finalized (no active interrupt checkpoint).")
            else:
                with st.spinner(f"Resuming LangGraph workflow with decision: {chosen_decision}..."):
                    res = resume_event_workflow(
                        request_id=req_id,
                        decision=chosen_decision,
                        faculty_name=faculty_name.strip(),
                        comments=comments.strip(),
                    )
                st.success(f"Decision **{chosen_decision}** recorded! Final status: **{res.get('final_status')}**.")
                if res.get("email_result"):
                    st.subheader("Email Delivery & Receipt Verification")
                    st.json(res["email_result"])


# ---------------------------------------------------------------------------
# PAGE 6: Request History
# ---------------------------------------------------------------------------
elif page == "🗂️ History":
    st.markdown('<div class="section-title" style="font-size:1.3rem;">🗂️ Request History & Audit Trail</div>', unsafe_allow_html=True)
    tab1, tab2, tab3 = st.tabs(["All Requests", "Faculty Decisions", "Email Deliveries"])

    with tab1:
        reqs = list_event_requests()
        if reqs:
            st.dataframe(pd.DataFrame(reqs), use_container_width=True, hide_index=True)
        else:
            st.markdown('<div class="empty-state">No requests recorded yet.</div>', unsafe_allow_html=True)

    with tab2:
        decs = get_faculty_decisions()
        if decs:
            st.dataframe(pd.DataFrame(decs), use_container_width=True, hide_index=True)
        else:
            st.markdown('<div class="empty-state">No faculty decisions recorded yet.</div>', unsafe_allow_html=True)

    with tab3:
        ems = get_email_deliveries()
        if ems:
            st.dataframe(pd.DataFrame(ems), use_container_width=True, hide_index=True)
        else:
            st.markdown('<div class="empty-state">No email deliveries recorded yet.</div>', unsafe_allow_html=True)
