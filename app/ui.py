"""Clean, modern Streamlit UI for the College Event Planning Assistant.

Run with:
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
    get_proposals_for_request,
    init_db,
    list_event_requests,
    update_request_status,
)
from app.domain_rules import VENUES
from app.llm_factory import get_active_llm_label
from app.n8n_client import check_n8n_health, trigger_n8n_intake
from app.rag import ingest_documents
from app.workflow import get_workflow_checkpoint_state, resume_event_workflow, start_event_workflow

init_db()

st.set_page_config(
    page_title="College Event Planning Assistant",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle clean styling
st.markdown(
    """
    <style>
    .main-header {
        background: linear-gradient(135deg, #0f172a 0%, #1e3a5f 100%);
        color: #f8fafc;
        padding: 1.1rem 1.5rem;
        border-radius: 12px;
        margin-bottom: 1.2rem;
    }
    .main-header h1 { margin: 0; font-size: 1.55rem; font-weight: 700; }
    .main-header p { margin: 0.25rem 0 0; font-size: 0.9rem; color: #cbd5e1; }
    .badge-ok { background:#dcfce7; color:#166534; padding:2px 8px; border-radius:99px; font-size:0.78rem; font-weight:600; }
    .badge-warn { background:#fef3c7; color:#92400e; padding:2px 8px; border-radius:99px; font-size:0.78rem; font-weight:600; }
    .badge-err { background:#fee2e2; color:#991b1b; padding:2px 8px; border-radius:99px; font-size:0.78rem; font-weight:600; }
    .badge-info { background:#dbeafe; color:#1e40af; padding:2px 8px; border-radius:99px; font-size:0.78rem; font-weight:600; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _status_badge(status: str) -> str:
    s = (status or "").upper()
    if s in ("APPROVED", "EMAILED", "COMPLIANT"):
        return f'<span class="badge-ok">{s}</span>'
    if s in ("REJECTED", "ESCALATED", "ESCALATED_TO_FACULTY"):
        return f'<span class="badge-err">{s}</span>'
    if s in ("REVISION_REQUESTED", "VIOLATIONS_FOUND"):
        return f'<span class="badge-warn">{s}</span>'
    return f'<span class="badge-info">{s}</span>'


st.markdown(
    """
    <div class="main-header">
        <h1>🎓 College Event Planning Assistant</h1>
        <p>Multi-Agent Systems with RAG • CrewAI + LangGraph + A2A Protocol + ChromaDB + n8n + SQLite</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.subheader("Navigation")
    page = st.radio(
        "Go to",
        [
            "Dashboard",
            "Create Event Request",
            "Agent Activity",
            "Generated Proposal",
            "Faculty Approval",
            "Request History",
        ],
        label_visibility="collapsed",
    )

    st.divider()
    st.subheader("System Status")
    a2a_st = check_a2a_server_health()
    n8n_st = check_n8n_health()
    st.markdown(
        f"**LLM:** `{get_active_llm_label()}`  \n"
        f"**A2A Policy Server:** {'🟢 Online' if a2a_st['online'] else '🔴 Offline'} (`{config.A2A_SERVER_PORT}`)  \n"
        f"**n8n Automation:** {'🟢 Online' if n8n_st['online'] else '🟡 Offline'} (`5678`)  \n"
        f"**Test Inbox:** `{config.TEST_INBOX_EMAIL or 'Not configured'}`"
    )
    if st.button("Rebuild RAG Vector Index", use_container_width=True):
        with st.spinner("Indexing sample PDFs into ChromaDB..."):
            stats = ingest_documents(force_rebuild=True)
        st.success(f"Indexed {stats['chunks']} chunks from {len(stats.get('files', []))} PDFs.")


# ---------------------------------------------------------------------------
# PAGE 1: Dashboard
# ---------------------------------------------------------------------------
if page == "Dashboard":
    st.header("Dashboard")
    stats = get_dashboard_stats()
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total Requests", stats["total"])
    c2.metric("Awaiting Approval", stats["pending"])
    c3.metric("Approved / Emailed", stats["approved"])
    c4.metric("Rejected", stats["rejected"])
    c5.metric("A2A Calls Logged", stats["a2a_calls"])
    c6.metric("Verified Emails", stats["verified_emails"])

    st.divider()
    col_l, col_r = st.columns([1.4, 1])
    with col_l:
        st.subheader("Recent Event Requests")
        reqs = list_event_requests()
        if not reqs:
            st.info("No event requests yet. Use **Create Event Request** to submit your first proposal.")
        else:
            df = pd.DataFrame(reqs)[
                ["id", "event_name", "event_type", "event_date", "participants", "budget", "preferred_venue", "status"]
            ]
            st.dataframe(df, use_container_width=True, hide_index=True)

    with col_r:
        st.subheader("Sample RAG Knowledge Base")
        st.caption("All documents are clearly labeled as **SAMPLE COLLEGE DOCUMENTS**.")
        for pdf in sorted((ROOT / "documents").glob("*.pdf")):
            st.markdown(f"- 📄 `{pdf.name}` ({pdf.stat().st_size // 1024} KB)")
        st.markdown(
            """
            **Three Distinct Agents:**
            1. **Event Planner Agent** *(CrewAI)*
            2. **Budget Reviewer Agent** *(CrewAI)*
            3. **Policy Reviewer Agent** *(Separate process via A2A)*
            """
        )


# ---------------------------------------------------------------------------
# PAGE 2: Create Event Request
# ---------------------------------------------------------------------------
elif page == "Create Event Request":
    st.header("Create Event Request")
    st.caption("Fill in event details or load a quick viva demo preset below.")

    preset = st.session_state.get("preset", {})
    pcols = st.columns(3)
    if pcols[0].button("✅ Preset: Compliant Workshop", use_container_width=True):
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
    if pcols[1].button("⚠️ Preset: Conflict Resolution Demo", use_container_width=True):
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
    if pcols[2].button("🚨 Preset: Escalation (Missing Evidence)", use_container_width=True):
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
            event_name = st.text_input("Event Name *", value=preset.get("event_name", ""))
            event_type = st.selectbox(
                "Event Type *",
                ["Technical Workshop", "Hackathon", "Seminar", "Conference", "Cultural Fest", "Sports Event", "Quiz / Debate"],
                index=0,
            )
            event_date = st.date_input("Event Date *", value=date.today() + timedelta(days=25))
            participants = st.number_input("Number of Participants *", min_value=1, max_value=2000, value=int(preset.get("participants", 60)))
        with c2:
            budget = st.number_input("Available Budget (₹ INR) *", min_value=0, max_value=1000000, value=int(preset.get("budget", 15000)), step=1000)
            preferred_venue = st.selectbox("Preferred Venue *", venue_names, index=v_idx)
            tc1, tc2 = st.columns(2)
            start_time = tc1.text_input("Start Time (HH:MM)", value="10:00")
            end_time = tc2.text_input("End Time (HH:MM)", value=preset.get("end_time", "16:30"))
            requester_email = st.text_input("Recipient / Test Inbox Email", value=config.TEST_INBOX_EMAIL)

        requirements = st.text_area(
            "Event Requirements *",
            value=preset.get("requirements", ""),
            height=110,
            placeholder="e.g., Projector, Wi-Fi, standard snack box, digital certificates, student media photos...",
        )

        opt1, opt2 = st.columns(2)
        use_llm = opt1.checkbox("Use Live LLM (CrewAI agents via configured Ollama/API)", value=True)
        use_n8n = opt2.checkbox("Submit via n8n Intake Webhook (if online)", value=n8n_st["online"])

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
                with st.spinner("Sending request through n8n intake webhook → FastAPI → LangGraph..."):
                    n8n_res = trigger_n8n_intake({**payload, "use_llm": use_llm, "trigger_workflow": True})
                if n8n_res.get("ok"):
                    st.success("Event registered via n8n webhook and multi-agent workflow paused for Faculty Approval!")
                    st.json(n8n_res.get("response", {}))
                    api_res = (n8n_res.get("response") or {}).get("api_result", {})
                    if api_res.get("request_id"):
                        st.session_state["selected_request_id"] = api_res["request_id"]
                else:
                    st.warning(f"n8n intake failed ({n8n_res.get('error') or n8n_res.get('status_code')}); running workflow directly.")
                    ev = create_event_request(payload)
                    with st.spinner("Running RAG → CrewAI → A2A Policy Reviewer → Conflict Resolution..."):
                        wf_res = start_event_workflow(ev, use_llm=use_llm)
                    st.session_state["selected_request_id"] = ev["id"]
                    st.success(f"Completed planning for `{ev['id']}` — status: **{wf_res.get('final_status')}**.")
            else:
                ev = create_event_request(payload)
                with st.spinner("Running RAG → CrewAI Event Planner & Budget Reviewer → Remote A2A Policy Reviewer → Conflict Resolution..."):
                    wf_res = start_event_workflow(ev, use_llm=use_llm)
                st.session_state["selected_request_id"] = ev["id"]
                st.success(
                    f"Completed workflow for **`{ev['id']}`**! Proposal `{wf_res.get('proposal_id')}` "
                    f"is now **{wf_res.get('final_status')}**. Open **Generated Proposal** or **Faculty Approval**."
                )


# ---------------------------------------------------------------------------
# PAGE 3: Agent Activity & A2A Protocol Traces
# ---------------------------------------------------------------------------
elif page == "Agent Activity":
    st.header("Agent Activity & A2A Communication Traces")
    reqs = list_event_requests()
    req_options = ["All Requests"] + [f"{r['id']} — {r['event_name']}" for r in reqs]
    sel = st.selectbox("Filter by Request", req_options)
    req_id = None if sel == "All Requests" else sel.split(" — ")[0]

    logs = get_agent_logs(req_id)
    st.subheader("Workflow Execution Log")
    if not logs:
        st.info("No agent logs recorded yet.")
    else:
        for entry in logs:
            with st.expander(f"[{entry['created_at']}] **{entry['agent_name']}** → `{entry['stage']}` ({entry['request_id']})", expanded=(req_id is not None)):
                st.write(entry["message"])
                if entry["details"]:
                    st.json(entry["details"])

    st.divider()
    st.subheader("Live A2A Protocol Wire Traces (`a2a-sdk` JSON-RPC)")
    traces = get_a2a_traces(req_id)
    if not traces:
        st.info("No A2A calls recorded yet.")
    else:
        for t in traces:
            with st.expander(
                f"Task `{t['task_id']}` | HTTP {t['http_status']} | {t['latency_ms']} ms | {t['request_id']}"
            ):
                st.caption(f"Agent Card: `{t['agent_card_url']}` | RPC Endpoint: `{t['rpc_url']}`")
                c1, c2 = st.columns(2)
                c1.markdown("**A2A Request Payload**")
                c1.json(t["request_payload"])
                c2.markdown("**A2A Response Payload**")
                c2.json(t["response_payload"])


# ---------------------------------------------------------------------------
# PAGE 4: Generated Proposal
# ---------------------------------------------------------------------------
elif page == "Generated Proposal":
    st.header("Generated Proposal")
    reqs = list_event_requests()
    if not reqs:
        st.info("No event requests yet.")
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
                f"**Proposal ID:** `{prop['id']}` (Version {prop['version']}) | "
                f"**Status:** {_status_badge(req['status'])} | "
                f"**Policy Status:** {_status_badge(prop['policy_status'])}",
                unsafe_allow_html=True,
            )

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Recommended Venue", prop["recommended_venue"] or "N/A")
            m2.metric("Grand Total (incl. 10%)", f"₹{prop['grand_total']:,.0f}")
            m3.metric("Available Budget", f"₹{req['budget']:,.0f}")
            m4.metric("Conflicts Detected", len(prop["conflicts"]))

            if prop["needs_escalation"]:
                st.error("⚠️ **Escalation Required:** " + " | ".join(prop["escalation_reasons"]))

            t1, t2, t3, t4 = st.tabs(["Full Proposal", "Budget Breakdown", "Conflicts & Permissions", "RAG Citations"])
            with t1:
                st.markdown(prop["proposal_markdown"])
                st.download_button(
                    "Download Proposal (.md)",
                    data=prop["proposal_markdown"],
                    file_name=f"{prop['id']}.md",
                    mime="text/markdown",
                )
            with t2:
                if prop["budget_breakdown"]:
                    st.dataframe(pd.DataFrame(prop["budget_breakdown"]), use_container_width=True, hide_index=True)
                st.caption(
                    f"Subtotal: ₹{prop['estimated_total']:,.2f} | "
                    f"Contingency (10%): ₹{prop['contingency_amount']:,.2f} | "
                    f"Grand Total: ₹{prop['grand_total']:,.2f}"
                )
            with t3:
                st.subheader("Detected Conflicts")
                if not prop["conflicts"]:
                    st.success("No conflicts detected.")
                else:
                    for c in prop["conflicts"]:
                        st.warning(f"**[{c.get('severity','')}] {c['type']}**: {c['issue']}  \n*Source: {c.get('citation','')}*")
                st.subheader("Applied Resolutions")
                if not prop["resolutions"]:
                    st.info("No automatic changes required.")
                else:
                    for r in prop["resolutions"]:
                        st.success(f"**{r['action']}:** {r['detail']}")
                st.subheader("Required Permissions")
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
elif page == "Faculty Approval":
    st.header("Faculty Approval Panel (Human-in-the-Loop)")
    st.caption(
        "Every proposal is paused in a persisted LangGraph SQLite checkpoint until a "
        "genuine faculty decision (**Approve**, **Request Revision**, or **Reject**) is submitted."
    )

    reqs = list_event_requests()
    pending = [r for r in reqs if r["status"] in ("AWAITING_APPROVAL", "ESCALATED", "REVISION_REQUESTED")]
    target_list = pending if pending else reqs

    if not target_list:
        st.info("No proposals available for faculty review yet.")
    else:
        sel = st.selectbox(
            "Select Proposal to Review",
            [f"{r['id']} — {r['event_name']} [{r['status']}]" for r in target_list],
        )
        req_id = sel.split(" — ")[0]
        req = get_event_request(req_id)
        prop = get_latest_proposal(req_id)
        ckpt = get_workflow_checkpoint_state(req_id)

        if ckpt:
            st.info(
                f"LangGraph Checkpoint: Next Node = `{ckpt['next_nodes']}` | "
                f"Paused for HITL = **{ckpt['has_interrupt']}**"
            )

        if prop:
            with st.expander("View Full Proposal Before Deciding", expanded=True):
                st.markdown(prop["proposal_markdown"])

        st.subheader("Submit Genuine Faculty Decision")
        fc1, fc2 = st.columns([1, 2])
        faculty_name = fc1.text_input("Faculty Coordinator Name *", value="Dr. Meera Nair")
        comments = fc2.text_area("Comments / Conditions / Revision Feedback", height=90)

        b1, b2, b3 = st.columns(3)
        approve_btn = b1.button("✅ Approve & Deliver Email", type="primary", use_container_width=True)
        revise_btn = b2.button("🔄 Request Revision", use_container_width=True)
        reject_btn = b3.button("❌ Reject Proposal", use_container_width=True)

        chosen_decision = None
        if approve_btn:
            chosen_decision = "APPROVED"
        elif revise_btn:
            chosen_decision = "REVISION_REQUESTED"
        elif reject_btn:
            chosen_decision = "REJECTED"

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
                st.success(f"Decision **{chosen_decision}** recorded! Final workflow status: **{res.get('final_status')}**.")
                if res.get("email_result"):
                    er = res["email_result"]
                    st.subheader("Email Delivery & Receipt Verification")
                    st.json(er)


# ---------------------------------------------------------------------------
# PAGE 6: Request History
# ---------------------------------------------------------------------------
elif page == "Request History":
    st.header("Request History & Audit Trail")
    tab1, tab2, tab3 = st.tabs(["All Requests", "Faculty Decisions", "Email Deliveries"])

    with tab1:
        reqs = list_event_requests()
        if reqs:
            st.dataframe(pd.DataFrame(reqs), use_container_width=True, hide_index=True)
        else:
            st.info("No requests recorded yet.")

    with tab2:
        decs = get_faculty_decisions()
        if decs:
            st.dataframe(pd.DataFrame(decs), use_container_width=True, hide_index=True)
        else:
            st.info("No faculty decisions recorded yet.")

    with tab3:
        ems = get_email_deliveries()
        if ems:
            st.dataframe(pd.DataFrame(ems), use_container_width=True, hide_index=True)
        else:
            st.info("No emails delivered yet.")
