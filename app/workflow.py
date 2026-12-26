"""LangGraph workflow with SQLite checkpointing, conditional routing,
conflict resolution, real A2A Policy Reviewer calls, and human-in-the-loop
faculty approval pause/resume.

Workflow Graph:
  Event Request
    -> document_retrieval (ChromaDB RAG)
    -> event_planner (CrewAI Event Planner Agent)
    -> budget_reviewer (CrewAI Budget Reviewer Agent)
    -> policy_reviewer_a2a (Remote Policy Reviewer via A2A protocol)
    -> [conditional] conflict_resolution OR final_proposal
    -> final_proposal
    -> faculty_approval (LangGraph interrupt — saved to SQLite!)
    -> [conditional]
         - APPROVED           -> email_delivery (via n8n + real SMTP) -> END
         - REVISION_REQUESTED -> event_planner (loops back with faculty comments!)
         - REJECTED           -> rejected_end -> END
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app import config
from app.a2a_client import call_policy_reviewer_a2a
from app.agents import run_collaborative_planning_crew
from app.db import (
    log_agent_activity,
    record_email_delivery,
    record_faculty_decision,
    save_proposal,
    update_request_status,
)
from app.domain_rules import (
    build_event_schedule,
    calculate_budget,
    evaluate_policy_rules,
    find_venue,
    recommend_suitable_venue,
)
from app.n8n_client import (
    trigger_n8n_approval_email,
    trigger_n8n_decision_record,
    verify_email_received_imap,
)
from app.rag import format_passages_compact, retrieve_for_event


class EventWorkflowState(TypedDict, total=False):
    request_id: str
    event: dict[str, Any]
    use_llm: bool
    revision_count: int
    revision_notes: str

    # RAG retrieval
    rag_citations: list[dict[str, Any]]
    rag_venue_context: str
    rag_cost_context: str
    rag_missing_evidence: list[str]
    rag_top_similarity: float

    # Planning & Budget
    proposed_venue_name: str
    schedule: list[dict[str, str]]
    budget_calc: dict[str, Any]
    planner_output: str
    budget_output: str
    llm_model: str

    # Policy via A2A
    policy_review: dict[str, Any]
    a2a_task_id: str

    # Conflicts & resolution
    conflicts: list[dict[str, Any]]
    resolutions: list[dict[str, Any]]
    needs_escalation: bool
    escalation_reasons: list[str]

    # Final Proposal
    proposal_id: str
    proposal_markdown: str

    # Faculty decision (resumed from HITL interrupt)
    faculty_decision: str
    faculty_name: str
    faculty_comments: str

    # Email Delivery
    email_result: dict[str, Any]
    final_status: str


def _render_proposal_markdown(state: EventWorkflowState) -> str:
    ev = state["event"]
    budget_calc = state.get("budget_calc", {})
    policy = state.get("policy_review", {})
    schedule = state.get("schedule", [])
    conflicts = state.get("conflicts", [])
    resolutions = state.get("resolutions", [])
    citations = state.get("rag_citations", [])
    esc = state.get("escalation_reasons", [])

    lines = [
        f"# Event Proposal: {ev['event_name']}",
        "",
        f"**Request ID:** `{state['request_id']}` | **Type:** {ev['event_type']} | "
        f"**Date:** {ev['event_date']} ({ev.get('event_start_time','10:00')}–{ev.get('event_end_time','17:00')})",
        f"**Participants:** {ev['participants']} | **Available Budget:** ₹{float(ev['budget']):,.0f} | "
        f"**Preferred Venue:** {ev['preferred_venue']}",
        f"**Recommended Venue:** **{state.get('proposed_venue_name', 'Unassigned — Escalated')}**",
        f"**Policy Status (A2A):** `{policy.get('status', 'PENDING')}` | **Approval Tier:** {policy.get('approval_tier', 'N/A')}",
        "",
    ]

    if state.get("needs_escalation"):
        lines.append("> **⚠️ ESCALATION REQUIRED:** This proposal requires manual faculty/Dean review before approval.")
        for r in esc:
            lines.append(f"> - {r}")
        lines.append("")

    lines.extend([
        "## 1. Event Planner Recommendation (CrewAI)",
        state.get("planner_output", "_No planner output._"),
        "",
        "## 2. Proposed Event Schedule",
        "| Time Slot | Activity |",
        "| :--- | :--- |",
    ])
    for s in schedule:
        lines.append(f"| {s['time']} | {s['activity']} |")

    lines.extend([
        "",
        "## 3. Estimated Expenses (Event Cost Catalogue [SAMPLE])",
        "| Item | Qty | Unit Cost (₹) | Total (₹) | Source Citation |",
        "| :--- | :---: | :---: | :---: | :--- |",
    ])
    for item in budget_calc.get("items", []):
        lines.append(
            f"| {item['item']} | {item['quantity']} | ₹{item['unit_cost']:,} | ₹{item['total']:,} | {item['citation']} |"
        )
    lines.extend([
        "",
        f"- **Subtotal:** ₹{budget_calc.get('subtotal', 0):,.2f}",
        f"- **10% Contingency Reserve:** ₹{budget_calc.get('contingency', 0):,.2f}",
        f"- **Grand Total:** **₹{budget_calc.get('grand_total', 0):,.2f}** "
        f"({'✅ Within Budget' if budget_calc.get('within_budget') else '❌ Exceeds Budget'})",
        f"- **Refundable Cleaning Deposit (tracked separately):** ₹{budget_calc.get('refundable_deposit', 0):,.2f}",
        "",
        "## 4. Budget Reviewer Notes (CrewAI)",
        state.get("budget_output", "_No budget output._"),
        "",
        "## 5. Policy Compliance Review (Remote A2A Agent)",
        f"**A2A Task ID:** `{state.get('a2a_task_id', 'N/A')}` | **Latency:** {policy.get('a2a_latency_ms', 'N/A')} ms",
        "",
        policy.get("review_summary", "_No policy summary._"),
        "",
        "## 6. Required Permissions",
    ])
    for perm in policy.get("permissions", []):
        lines.append(f"- [ ] {perm}")

    lines.extend(["", "## 7. Detected Conflicts & Automatic Resolutions"])
    if not conflicts:
        lines.append("- No conflicts detected.")
    else:
        for c in conflicts:
            lines.append(f"- **[{c.get('severity','MEDIUM')}] {c['type']}:** {c['issue']} *({c.get('citation','')})*")
    if resolutions:
        lines.append("")
        lines.append("**Applied Resolutions:**")
        for r in resolutions:
            lines.append(f"- **{r['action']}:** {r['detail']}")

    lines.extend(["", "## 8. RAG Source Citations (Sample College Documents)"])
    for cit in citations:
        lines.append(f"- {cit['citation']} *(similarity={cit['similarity']})*")
    lines.append("")
    lines.append("*Note: All referenced documents are clearly labeled SAMPLE COLLEGE DOCUMENTS for academic demonstration.*")
    return "\n".join(lines)


def node_document_retrieval(state: EventWorkflowState) -> EventWorkflowState:
    ev = state["event"]
    req_id = state["request_id"]
    rag_res = retrieve_for_event(ev)

    venue_ctx = format_passages_compact(rag_res["guidelines"] + rag_res["venues"], max_chars=1400)
    cost_ctx = format_passages_compact(rag_res["costs"], max_chars=1200)

    log_agent_activity(
        req_id,
        "RAG Retriever (ChromaDB)",
        "document_retrieval",
        f"Retrieved {len(rag_res['citations'])} cited passages (top similarity={rag_res['top_similarity']}). "
        f"Missing evidence flags: {len(rag_res['missing_evidence'])}.",
        {"missing_evidence": rag_res["missing_evidence"], "top_similarity": rag_res["top_similarity"]},
    )

    return {
        "rag_citations": rag_res["citations"],
        "rag_venue_context": venue_ctx,
        "rag_cost_context": cost_ctx,
        "rag_missing_evidence": rag_res["missing_evidence"],
        "rag_top_similarity": rag_res["top_similarity"],
        "revision_count": state.get("revision_count", 0),
        "conflicts": [],
        "resolutions": [],
    }


def node_event_planner(state: EventWorkflowState) -> EventWorkflowState:
    ev = state["event"]
    req_id = state["request_id"]
    preferred = find_venue(ev.get("preferred_venue", ""))
    schedule = build_event_schedule(ev)

    # Initial venue selection respects preferred venue so conflict detection can clearly demonstrate conflicts
    chosen_venue = preferred or recommend_suitable_venue(
        int(ev["participants"]), ev["event_type"], ev["requirements"]
    )
    venue_name = chosen_venue["name"] if chosen_venue else ev.get("preferred_venue", "Unassigned")
    budget_calc = calculate_budget(
        ev,
        chosen_venue or {"name": venue_name, "fee": 0, "deposit": 0, "indoor": True, "capacity": 0},
        low_cost_mode=False,
    )

    planner_out = ""
    budget_out = ""
    llm_model = "deterministic-fallback"

    if state.get("use_llm", True):
        try:
            crew_res = run_collaborative_planning_crew(
                event=ev,
                recommended_venue=chosen_venue,
                budget_calc=budget_calc,
                schedule=schedule,
                rag_venue_context=state.get("rag_venue_context", ""),
                rag_cost_context=state.get("rag_cost_context", ""),
                revision_notes=state.get("revision_notes", ""),
            )
            planner_out = crew_res["planner_output"]
            budget_out = crew_res["budget_output"]
            llm_model = crew_res["llm_model"]
        except Exception as exc:
            planner_out = (
                f"Initial proposal for '{ev['event_name']}' ({ev['participants']} guests) at {venue_name}. "
                f"Includes registration, main {ev['event_type']} sessions, eco-friendly refreshments, and closing awards. "
                f"(LLM call failed: {exc})"
            )
            budget_out = (
                f"Estimated Grand Total: INR {budget_calc['grand_total']:,.2f} vs Budget INR {float(ev['budget']):,.2f} "
                f"({'WITHIN BUDGET' if budget_calc['within_budget'] else 'OVER BUDGET'}). "
                f"(LLM call failed: {exc})"
            )
    else:
        planner_out = (
            f"Proposed '{ev['event_name']}' ({ev['event_type']}, {ev['participants']} participants) "
            f"at {venue_name} using retrieved sample college guidelines."
        )
        budget_out = (
            f"Catalogue total: INR {budget_calc['grand_total']:,.2f} (incl. 10% contingency) vs "
            f"budget INR {float(ev['budget']):,.2f}."
        )

    log_agent_activity(
        req_id,
        "Event Planner Agent (CrewAI)",
        "event_planner",
        planner_out[:600],
        {"proposed_venue": venue_name, "llm_model": llm_model},
    )

    return {
        "proposed_venue_name": venue_name,
        "schedule": schedule,
        "budget_calc": budget_calc,
        "planner_output": planner_out,
        "budget_output": budget_out,
        "llm_model": llm_model,
    }


def node_budget_reviewer(state: EventWorkflowState) -> EventWorkflowState:
    ev = state["event"]
    req_id = state["request_id"]
    bc = state["budget_calc"]
    status = "WITHIN BUDGET" if bc["within_budget"] else "OVER BUDGET"

    log_agent_activity(
        req_id,
        "Budget Reviewer Agent (CrewAI)",
        "budget_reviewer",
        state.get("budget_output", "")[:600],
        {
            "subtotal": bc["subtotal"],
            "contingency": bc["contingency"],
            "grand_total": bc["grand_total"],
            "available_budget": float(ev["budget"]),
            "status": status,
        },
    )
    return {}


def node_policy_reviewer_a2a(state: EventWorkflowState) -> EventWorkflowState:
    ev = state["event"]
    req_id = state["request_id"]
    venue_name = state.get("proposed_venue_name", ev.get("preferred_venue", ""))
    missing = state.get("rag_missing_evidence", [])

    try:
        policy_res = call_policy_reviewer_a2a(
            request_id=req_id,
            event=ev,
            proposed_venue=venue_name,
            missing_evidence=missing,
            use_llm=state.get("use_llm", True),
        )
        log_agent_activity(
            req_id,
            "Policy Reviewer Agent (Remote A2A)",
            "policy_reviewer_a2a",
            f"A2A call succeeded (task_id={policy_res.get('a2a_task_id')}, "
            f"latency={policy_res.get('a2a_latency_ms')}ms, status={policy_res.get('status')}). "
            f"{policy_res.get('review_summary', '')[:450]}",
            {
                "a2a_task_id": policy_res.get("a2a_task_id"),
                "latency_ms": policy_res.get("a2a_latency_ms"),
                "violations": len(policy_res.get("violations", [])),
                "status": policy_res.get("status"),
            },
        )
    except Exception as exc:
        # Never fake A2A! Record the real failure and escalate for manual review.
        policy_res = {
            "agent": "Policy Reviewer Agent (A2A UNREACHABLE)",
            "a2a_task_id": "",
            "status": "ESCALATE",
            "approval_tier": "Manual Review Required",
            "violations": [
                {
                    "type": "A2A_SERVER_UNREACHABLE",
                    "severity": "CRITICAL",
                    "issue": f"Could not reach remote A2A Policy Reviewer at {config.A2A_SERVER_URL}: {exc}",
                    "suggestion": "Start `python -m app.a2a_server` and re-run the workflow.",
                    "citation": "System Integration Requirement (A2A Protocol)",
                }
            ],
            "warnings": [],
            "permissions": ["Manual Policy Review (A2A server offline)"],
            "needs_escalation": True,
            "review_summary": f"A2A Policy Reviewer unreachable: {exc}",
        }
        log_agent_activity(
            req_id,
            "Policy Reviewer Agent (Remote A2A)",
            "policy_reviewer_a2a",
            f"ERROR: A2A server unreachable: {exc}",
            {"error": str(exc)},
        )

    # Merge any newly discovered policy citations into overall citation list
    citations = list(state.get("rag_citations", []))
    existing_cit_strs = {c["citation"] for c in citations}
    for pc in policy_res.get("citations", []):
        if pc["citation"] not in existing_cit_strs:
            citations.append(pc)
            existing_cit_strs.add(pc["citation"])

    return {
        "policy_review": policy_res,
        "a2a_task_id": policy_res.get("a2a_task_id", ""),
        "rag_citations": citations,
    }


def route_after_policy(state: EventWorkflowState) -> Literal["conflict_resolution", "final_proposal"]:
    bc = state.get("budget_calc", {})
    policy = state.get("policy_review", {})
    has_budget_conflict = not bc.get("within_budget", True)
    has_policy_issues = bool(policy.get("violations"))
    if has_budget_conflict or has_policy_issues:
        return "conflict_resolution"
    return "final_proposal"


def node_conflict_resolution(state: EventWorkflowState) -> EventWorkflowState:
    ev = state["event"]
    req_id = state["request_id"]
    bc = state.get("budget_calc", {})
    policy = state.get("policy_review", {})
    current_venue_name = state.get("proposed_venue_name", ev.get("preferred_venue", ""))
    current_venue = find_venue(current_venue_name)

    conflicts: list[dict[str, Any]] = list(policy.get("violations", []))
    if not bc.get("within_budget", True):
        deficit = round(float(bc["grand_total"]) - float(ev["budget"]), 2)
        conflicts.append(
            {
                "type": "BUDGET_EXCEEDED",
                "severity": "HIGH",
                "issue": (
                    f"Estimated grand total ₹{bc['grand_total']:,.2f} exceeds available budget "
                    f"₹{float(ev['budget']):,.2f} by ₹{deficit:,.2f}."
                ),
                "suggestion": "Apply approved low-cost alternatives from Event Cost Catalogue Section 3.2.",
                "citation": "Event Cost Catalogue [SAMPLE], Page 3, Section 3.2",
            }
        )

    resolutions: list[dict[str, str]] = []
    escalation_reasons: list[str] = []
    needs_escalation = False

    new_venue = current_venue
    new_ev = dict(ev)

    # 1. Venue capacity / noise conflict resolution
    v_types = {c["type"] for c in conflicts}
    if "NO_SUITABLE_VENUE" in v_types or int(ev["participants"]) > 800:
        needs_escalation = True
        escalation_reasons.append(
            f"Participant count ({ev['participants']}) exceeds largest campus venue (Central Quadrangle Lawn: 800)."
        )
    elif "CAPACITY_EXCEEDED" in v_types or "VENUE_NOISE_RESTRICTION" in v_types:
        better = recommend_suitable_venue(
            int(ev["participants"]),
            ev["event_type"],
            ev["requirements"],
            prefer_cheapest=(not bc.get("within_budget", True)),
        )
        if better:
            old_name = current_venue["name"] if current_venue else current_venue_name
            resolutions.append(
                {
                    "action": "Venue Reallocated",
                    "detail": (
                        f"Switched from '{old_name}' to '{better['name']}' "
                        f"(capacity {better['capacity']}, internal fee ₹{better['fee']:,}) "
                        f"per Venue Rules Page 1–2 & Cost Catalogue Section 1.1."
                    ),
                }
            )
            new_venue = better
        else:
            needs_escalation = True
            escalation_reasons.append("No compliant campus venue available for requested capacity and noise profile.")

    # 2. Curfew conflict resolution
    if "CURFEW_VIOLATION" in v_types:
        resolutions.append(
            {
                "action": "Schedule Adjusted to Curfew",
                "detail": (
                    f"Recommended adjusting event end time from {ev.get('event_end_time')} to 21:00 "
                    f"(or 22:00 on weekends) per College Event Guidelines Page 1, Section 1.3."
                ),
            }
        )
        new_ev["event_end_time"] = "21:00"

    # 3. Budget conflict resolution using approved catalogue alternatives
    new_bc = bc
    if new_venue is not None:
        initial_recalc = calculate_budget(new_ev, new_venue, low_cost_mode=False)
        if not initial_recalc["within_budget"]:
            low_cost_bc = calculate_budget(new_ev, new_venue, low_cost_mode=True)
            saved = round(float(bc["grand_total"]) - float(low_cost_bc["grand_total"]), 2)
            # Also try cheapest compliant venue if still over budget
            if not low_cost_bc["within_budget"]:
                cheapest = recommend_suitable_venue(
                    int(ev["participants"]), ev["event_type"], ev["requirements"], prefer_cheapest=True
                )
                if cheapest and cheapest["name"] != new_venue["name"]:
                    alt_bc = calculate_budget(new_ev, cheapest, low_cost_mode=True)
                    if alt_bc["grand_total"] < low_cost_bc["grand_total"]:
                        resolutions.append(
                            {
                                "action": "Lower-Cost Venue Substitution",
                                "detail": (
                                    f"Switched from '{new_venue['name']}' (₹{new_venue['fee']:,}) to "
                                    f"'{cheapest['name']}' (₹{cheapest['fee']:,}) per Cost Catalogue Section 3.2."
                                ),
                            }
                        )
                        new_venue = cheapest
                        low_cost_bc = alt_bc
                        saved = round(float(bc["grand_total"]) - float(low_cost_bc["grand_total"]), 2)

            resolutions.append(
                {
                    "action": "Cost Catalogue Optimization",
                    "detail": (
                        f"Applied approved low-cost substitutions (Basic PA, Student Media Club, "
                        f"Standard Snack Box, Digital Certificates, Standard Decor). "
                        f"New Grand Total: ₹{low_cost_bc['grand_total']:,.2f} (saved ₹{max(0.0, saved):,.2f})."
                    ),
                }
            )
            new_bc = low_cost_bc
            if not new_bc["within_budget"]:
                needs_escalation = True
                escalation_reasons.append(
                    f"Even after catalogue optimizations, minimum compliant total (₹{new_bc['grand_total']:,.2f}) "
                    f"exceeds available budget (₹{float(ev['budget']):,.2f})."
                )
        else:
            new_bc = initial_recalc

    # 4. Critical unresolvable conflicts (prohibited items, missing RAG evidence, budget cap, A2A down)
    for c in conflicts:
        if c.get("severity") == "CRITICAL" or c["type"] == "BUDGET_CAP_EXCEEDED":
            needs_escalation = True
            escalation_reasons.append(f"{c['type']}: {c['issue']}")

    if "PROHIBITED_ITEM" in v_types:
        resolutions.append(
            {
                "action": "Prohibited Item Flagged",
                "detail": "Requested prohibited item(s) must be removed or formally exempted by the Principal before approval.",
            }
        )

    # Re-evaluate revised policy status locally so proposal shows before vs after
    revised_policy = dict(policy)
    if new_venue and not needs_escalation:
        recheck = evaluate_policy_rules(new_ev, new_venue, missing_evidence=state.get("rag_missing_evidence", []))
        revised_policy["status"] = "RESOLVED_" + recheck["status"] if resolutions else recheck["status"]
        revised_policy["permissions"] = recheck["permissions"]
        revised_policy["approval_tier"] = recheck["approval_tier"]
    elif needs_escalation:
        revised_policy["status"] = "ESCALATED_TO_FACULTY"

    final_venue_name = new_venue["name"] if new_venue else current_venue_name
    new_schedule = build_event_schedule(new_ev)

    log_agent_activity(
        req_id,
        "Conflict Resolution Coordinator (LangGraph)",
        "conflict_resolution",
        f"Detected {len(conflicts)} conflict(s), applied {len(resolutions)} resolution(s). "
        f"Escalation required: {needs_escalation}.",
        {
            "conflicts": conflicts,
            "resolutions": resolutions,
            "needs_escalation": needs_escalation,
            "escalation_reasons": escalation_reasons,
            "resolved_venue": final_venue_name,
            "resolved_grand_total": new_bc.get("grand_total"),
        },
    )

    return {
        "proposed_venue_name": final_venue_name,
        "budget_calc": new_bc,
        "schedule": new_schedule,
        "policy_review": revised_policy,
        "conflicts": conflicts,
        "resolutions": resolutions,
        "needs_escalation": needs_escalation,
        "escalation_reasons": escalation_reasons,
    }


def node_final_proposal(state: EventWorkflowState) -> EventWorkflowState:
    req_id = state["request_id"]
    md = _render_proposal_markdown(state)
    bc = state.get("budget_calc", {})
    policy = state.get("policy_review", {})

    proposal_record = {
        "recommended_venue": state.get("proposed_venue_name", ""),
        "estimated_total": bc.get("subtotal", 0.0),
        "contingency_amount": bc.get("contingency", 0.0),
        "grand_total": bc.get("grand_total", 0.0),
        "budget_breakdown": bc.get("items", []),
        "schedule": state.get("schedule", []),
        "permissions": policy.get("permissions", []),
        "citations": state.get("rag_citations", []),
        "policy_status": policy.get("status", "COMPLIANT"),
        "conflicts": state.get("conflicts", []),
        "resolutions": state.get("resolutions", []),
        "needs_escalation": state.get("needs_escalation", False),
        "escalation_reasons": state.get("escalation_reasons", []),
        "proposal_markdown": md,
        "planner_output": state.get("planner_output", ""),
        "budget_output": state.get("budget_output", ""),
        "policy_output": policy.get("review_summary", ""),
        "a2a_task_id": state.get("a2a_task_id", ""),
    }
    proposal_id = save_proposal(req_id, proposal_record)

    new_status = "ESCALATED" if state.get("needs_escalation") else "AWAITING_APPROVAL"
    update_request_status(req_id, new_status)

    log_agent_activity(
        req_id,
        "Workflow Orchestrator (LangGraph)",
        "final_proposal",
        f"Saved proposal {proposal_id} to SQLite. Status set to {new_status}. Paused awaiting genuine Faculty decision.",
        {"proposal_id": proposal_id, "status": new_status},
    )

    return {
        "proposal_id": proposal_id,
        "proposal_markdown": md,
        "final_status": new_status,
    }


def node_faculty_approval(state: EventWorkflowState) -> EventWorkflowState:
    """Human-in-the-loop pause: workflow checkpoint is saved in SQLite until resumed."""
    decision_payload = interrupt(
        {
            "request_id": state["request_id"],
            "proposal_id": state.get("proposal_id"),
            "event_name": state["event"]["event_name"],
            "status": state.get("final_status"),
            "message": "Genuine faculty decision required (APPROVED, REJECTED, or REVISION_REQUESTED).",
        }
    )

    decision = str(decision_payload.get("decision", "")).upper().strip()
    faculty_name = str(decision_payload.get("faculty_name", "Faculty Coordinator")).strip()
    comments = str(decision_payload.get("comments", "")).strip()

    record_faculty_decision(
        request_id=state["request_id"],
        proposal_id=state.get("proposal_id"),
        decision=decision,
        faculty_name=faculty_name,
        comments=comments,
    )

    # Record decision in n8n workflow (non-blocking if n8n unreachable)
    trigger_n8n_decision_record(
        {
            "request_id": state["request_id"],
            "proposal_id": state.get("proposal_id"),
            "event_name": state["event"]["event_name"],
            "decision": decision,
            "faculty_name": faculty_name,
            "comments": comments,
        }
    )

    log_agent_activity(
        state["request_id"],
        "Faculty Reviewer (Human-in-the-Loop)",
        "faculty_approval",
        f"Decision: {decision} by {faculty_name}. Comments: {comments or 'None'}",
        {"decision": decision, "faculty_name": faculty_name, "comments": comments},
    )

    if decision == "REVISION_REQUESTED":
        update_request_status(state["request_id"], "REVISION_REQUESTED")
        return {
            "faculty_decision": decision,
            "faculty_name": faculty_name,
            "faculty_comments": comments,
            "revision_notes": f"Faculty revision request ({faculty_name}): {comments}",
            "revision_count": state.get("revision_count", 0) + 1,
        }

    if decision == "REJECTED":
        update_request_status(state["request_id"], "REJECTED")
        return {
            "faculty_decision": decision,
            "faculty_name": faculty_name,
            "faculty_comments": comments,
            "final_status": "REJECTED",
        }

    update_request_status(state["request_id"], "APPROVED")
    return {
        "faculty_decision": "APPROVED",
        "faculty_name": faculty_name,
        "faculty_comments": comments,
        "final_status": "APPROVED",
    }


def route_after_faculty(
    state: EventWorkflowState,
) -> Literal["email_delivery", "event_planner", "rejected_end"]:
    dec = state.get("faculty_decision", "")
    if dec == "APPROVED":
        return "email_delivery"
    if dec == "REVISION_REQUESTED":
        return "event_planner"
    return "rejected_end"


def node_email_delivery(state: EventWorkflowState) -> EventWorkflowState:
    ev = state["event"]
    req_id = state["request_id"]
    recipient = config.TEST_INBOX_EMAIL or ev.get("requester_email") or ""
    subject = f"[APPROVED] College Event Proposal: {ev['event_name']} ({req_id})"

    n8n_resp = trigger_n8n_approval_email(
        {
            "request_id": req_id,
            "proposal_id": state.get("proposal_id"),
            "event_name": ev["event_name"],
            "event_date": ev["event_date"],
            "recommended_venue": state.get("proposed_venue_name", ""),
            "grand_total": state.get("budget_calc", {}).get("grand_total", 0),
            "faculty_name": state.get("faculty_name", ""),
            "faculty_comments": state.get("faculty_comments", ""),
            "recipient_email": recipient,
            "subject": subject,
            "proposal_markdown": state.get("proposal_markdown", ""),
        }
    )

    n8n_status = "SENT_VIA_N8N" if n8n_resp.get("ok") else f"FAILED ({n8n_resp.get('error') or n8n_resp.get('status_code')})"
    smtp_msg_id = ""
    if isinstance(n8n_resp.get("response"), dict):
        smtp_msg_id = str(n8n_resp["response"].get("messageId", ""))

    # Verify ACTUAL inbox receipt via IMAP (never fabricate!)
    receipt = {"verified": False, "method": "IMAP", "details": "Skipped because n8n send did not succeed."}
    if n8n_resp.get("ok"):
        receipt = verify_email_received_imap(subject_token=req_id, wait_seconds=20, poll_interval=4)

    record_email_delivery(
        request_id=req_id,
        proposal_id=state.get("proposal_id"),
        recipient_email=recipient or "(unconfigured)",
        subject=subject,
        n8n_status=n8n_status,
        smtp_message_id=smtp_msg_id or receipt.get("message_id", ""),
        receipt_verified=bool(receipt.get("verified")),
        verification_method=receipt.get("method", ""),
        verification_details=receipt.get("details", ""),
    )

    final_st = "EMAILED" if receipt.get("verified") else "APPROVED"
    update_request_status(req_id, final_st)

    log_agent_activity(
        req_id,
        "Email Delivery (n8n + SMTP/IMAP)",
        "email_delivery",
        f"n8n status: {n8n_status} | Receipt verified: {receipt.get('verified')} ({receipt.get('details')})",
        {"n8n_response": n8n_resp, "receipt": receipt},
    )

    return {
        "email_result": {"n8n": n8n_resp, "receipt": receipt, "recipient": recipient, "subject": subject},
        "final_status": final_st,
    }


def node_rejected_end(state: EventWorkflowState) -> EventWorkflowState:
    log_agent_activity(
        state["request_id"],
        "Workflow Orchestrator (LangGraph)",
        "rejected_end",
        f"Proposal rejected by {state.get('faculty_name')}. Email delivery skipped.",
        {"status": "REJECTED"},
    )
    return {"final_status": "REJECTED"}


def build_graph(checkpointer: SqliteSaver):
    builder = StateGraph(EventWorkflowState)

    builder.add_node("document_retrieval", node_document_retrieval)
    builder.add_node("event_planner", node_event_planner)
    builder.add_node("budget_reviewer", node_budget_reviewer)
    builder.add_node("policy_reviewer_a2a", node_policy_reviewer_a2a)
    builder.add_node("conflict_resolution", node_conflict_resolution)
    builder.add_node("final_proposal", node_final_proposal)
    builder.add_node("faculty_approval", node_faculty_approval)
    builder.add_node("email_delivery", node_email_delivery)
    builder.add_node("rejected_end", node_rejected_end)

    builder.add_edge(START, "document_retrieval")
    builder.add_edge("document_retrieval", "event_planner")
    builder.add_edge("event_planner", "budget_reviewer")
    builder.add_edge("budget_reviewer", "policy_reviewer_a2a")

    builder.add_conditional_edges(
        "policy_reviewer_a2a",
        route_after_policy,
        {
            "conflict_resolution": "conflict_resolution",
            "final_proposal": "final_proposal",
        },
    )
    builder.add_edge("conflict_resolution", "final_proposal")
    builder.add_edge("final_proposal", "faculty_approval")

    builder.add_conditional_edges(
        "faculty_approval",
        route_after_faculty,
        {
            "email_delivery": "email_delivery",
            "event_planner": "event_planner",
            "rejected_end": "rejected_end",
        },
    )
    builder.add_edge("email_delivery", END)
    builder.add_edge("rejected_end", END)

    return builder.compile(checkpointer=checkpointer)


def _open_checkpointer() -> sqlite3.Connection:
    config.CHECKPOINT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(config.CHECKPOINT_DB_PATH), check_same_thread=False)


def start_event_workflow(event: dict[str, Any], use_llm: bool = True) -> dict[str, Any]:
    """Start the LangGraph workflow up to the Faculty Approval HITL interrupt."""
    conn = _open_checkpointer()
    try:
        saver = SqliteSaver(conn)
        graph = build_graph(saver)
        thread_cfg = {"configurable": {"thread_id": event["id"]}}
        initial_state: EventWorkflowState = {
            "request_id": event["id"],
            "event": event,
            "use_llm": use_llm,
            "revision_count": 0,
            "revision_notes": "",
        }
        result = graph.invoke(initial_state, config=thread_cfg)
        return dict(result)
    finally:
        conn.close()


def resume_event_workflow(
    request_id: str,
    decision: str,
    faculty_name: str,
    comments: str = "",
) -> dict[str, Any]:
    """Resume a checkpointed LangGraph workflow after a genuine faculty decision."""
    conn = _open_checkpointer()
    try:
        saver = SqliteSaver(conn)
        graph = build_graph(saver)
        thread_cfg = {"configurable": {"thread_id": request_id}}
        result = graph.invoke(
            Command(
                resume={
                    "decision": decision.upper().strip(),
                    "faculty_name": faculty_name.strip(),
                    "comments": comments.strip(),
                }
            ),
            config=thread_cfg,
        )
        return dict(result)
    finally:
        conn.close()


def get_workflow_checkpoint_state(request_id: str) -> dict[str, Any] | None:
    """Inspect the persisted LangGraph checkpoint state for a given request."""
    conn = _open_checkpointer()
    try:
        saver = SqliteSaver(conn)
        graph = build_graph(saver)
        thread_cfg = {"configurable": {"thread_id": request_id}}
        snap = graph.get_state(thread_cfg)
        if not snap:
            return None
        return {
            "next_nodes": list(snap.next),
            "values_keys": list(snap.values.keys()) if snap.values else [],
            "final_status": (snap.values or {}).get("final_status"),
            "proposal_id": (snap.values or {}).get("proposal_id"),
            "has_interrupt": bool(snap.next),
        }
    finally:
        conn.close()
