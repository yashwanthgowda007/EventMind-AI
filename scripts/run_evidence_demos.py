"""Run real end-to-end demonstrations and export genuine evidence files to docs/evidence/.

Requires:
  - A2A Policy Reviewer server running on http://127.0.0.1:9100
  - FastAPI bridge running on http://127.0.0.1:8502 (for n8n intake test)
  - Optional: n8n running on http://127.0.0.1:5678 with imported workflows + SMTP credential

Usage:
    python scripts/run_evidence_demos.py [--no-llm]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config
from app.a2a_client import check_a2a_server_health
from app.db import (
    create_event_request,
    get_a2a_traces,
    get_email_deliveries,
    get_faculty_decisions,
    get_latest_proposal,
    init_db,
)
from app.n8n_client import check_n8n_health, trigger_n8n_intake
from app.rag import ingest_documents, retrieve_for_event
from app.workflow import (
    get_workflow_checkpoint_state,
    resume_event_workflow,
    start_event_workflow,
)

EVIDENCE_DIR = ROOT / "docs" / "evidence"
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)


def save_json(name: str, data: object) -> None:
    path = EVIDENCE_DIR / name
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"Saved evidence: {path}")


def main() -> None:
    use_llm = "--no-llm" not in sys.argv
    init_db()
    ingest_documents(force_rebuild=False)

    a2a_h = check_a2a_server_health()
    if not a2a_h.get("online"):
        raise SystemExit(f"A2A server is offline at {config.A2A_SERVER_URL}: {a2a_h}")

    n8n_h = check_n8n_health()
    print(f"A2A online={a2a_h['online']} | n8n online={n8n_h['online']} | use_llm={use_llm}")

    # 1. RAG Citations & Missing Evidence Demo
    rag_sample = retrieve_for_event(
        {
            "event_name": "SkyTech Drone & AI Night",
            "event_type": "Technical",
            "participants": 220,
            "budget": 60000,
            "preferred_venue": "CS Seminar Hall",
            "requirements": "hackathon, stage lighting, drone show, fog machine, full lunch",
        }
    )
    save_json(
        "rag_citations.json",
        {
            "note": "Real ChromaDB ONNX all-MiniLM-L6-v2 retrieval over the 3 sample college PDFs.",
            "top_similarity": rag_sample["top_similarity"],
            "citations": rag_sample["citations"],
            "missing_evidence_escalations": rag_sample["missing_evidence"],
        },
    )

    # 2. Conflict Resolution Demo (Budget + Capacity + Curfew)
    conflict_ev = create_event_request(
        {
            "event_name": "Annual TechFest Hackathon (Conflict Demo)",
            "event_type": "Hackathon",
            "event_date": "2027-02-10",
            "event_start_time": "10:00",
            "event_end_time": "22:30",
            "participants": 220,
            "budget": 60000,
            "preferred_venue": "CS Seminar Hall",
            "requirements": "Full lunch meal, LED wall, professional photography, printed certificates, trophies, Wi-Fi, stage lighting.",
            "requester_email": config.TEST_INBOX_EMAIL or "test-inbox@example.com",
        }
    )
    start_event_workflow(conflict_ev, use_llm=use_llm)
    conflict_prop = get_latest_proposal(conflict_ev["id"])

    # Unresolvable Escalation Demo (Undocumented Drone Show + Prohibited Fog Machine)
    esc_ev = create_event_request(
        {
            "event_name": "SkyTech Innovation Night (Escalation Demo)",
            "event_type": "Cultural / Tech",
            "event_date": "2027-02-18",
            "event_start_time": "17:00",
            "event_end_time": "21:00",
            "participants": 250,
            "budget": 45000,
            "preferred_venue": "Amphitheatre",
            "requirements": "Aerial drone show, fog machine, standard snack box, basic PA, student photography.",
            "requester_email": config.TEST_INBOX_EMAIL or "test-inbox@example.com",
        }
    )
    start_event_workflow(esc_ev, use_llm=use_llm)
    esc_prop = get_latest_proposal(esc_ev["id"])

    save_json(
        "conflict_resolution_demo.json",
        {
            "auto_resolved_case": {
                "request_id": conflict_ev["id"],
                "original_preferred_venue": conflict_ev["preferred_venue"],
                "resolved_venue": conflict_prop["recommended_venue"],
                "available_budget_inr": conflict_ev["budget"],
                "resolved_grand_total_inr": conflict_prop["grand_total"],
                "conflicts": conflict_prop["conflicts"],
                "resolutions": conflict_prop["resolutions"],
                "needs_escalation": conflict_prop["needs_escalation"],
                "a2a_task_id": conflict_prop["a2a_task_id"],
            },
            "escalated_unresolvable_case": {
                "request_id": esc_ev["id"],
                "conflicts": esc_prop["conflicts"],
                "resolutions": esc_prop["resolutions"],
                "needs_escalation": esc_prop["needs_escalation"],
                "escalation_reasons": esc_prop["escalation_reasons"],
                "a2a_task_id": esc_prop["a2a_task_id"],
            },
        },
    )

    # 3. Faculty Reject Demo on the escalated event
    ckpt_before_rej = get_workflow_checkpoint_state(esc_ev["id"])
    rej_res = resume_event_workflow(
        request_id=esc_ev["id"],
        decision="REJECTED",
        faculty_name="Dr. Meera Nair",
        comments="Rejected due to prohibited indoor/campus fog machine and undocumented aerial drone show.",
    )

    # 4. Compliant Workshop via n8n Intake (if online) -> Approve -> Email + IMAP verification
    approve_payload = {
        "event_name": "AI & RAG Hands-On Workshop (Approval Demo)",
        "event_type": "Technical Workshop",
        "event_date": "2027-02-22",
        "event_start_time": "10:00",
        "event_end_time": "16:30",
        "participants": 65,
        "budget": 18000,
        "preferred_venue": "CS Seminar Hall",
        "requirements": "Projector, basic PA, standard snack box, digital certificates, student club photos, Wi-Fi.",
        "requester_email": config.TEST_INBOX_EMAIL or "test-inbox@example.com",
    }

    n8n_intake_result = None
    if n8n_h.get("online"):
        n8n_intake_result = trigger_n8n_intake({**approve_payload, "use_llm": use_llm, "trigger_workflow": True})
        approve_req_id = (
            ((n8n_intake_result.get("response") or {}).get("api_result") or {}).get("request_id")
        )
    else:
        approve_ev = create_event_request(approve_payload)
        start_event_workflow(approve_ev, use_llm=use_llm)
        approve_req_id = approve_ev["id"]

    ckpt_before_app = get_workflow_checkpoint_state(approve_req_id) if approve_req_id else None
    app_res = None
    if approve_req_id:
        app_res = resume_event_workflow(
            request_id=approve_req_id,
            decision="APPROVED",
            faculty_name="Dr. Meera Nair",
            comments="Approved. Please share attendance list after the workshop.",
        )

    save_json(
        "faculty_approval_rejection_demo.json",
        {
            "n8n_intake_response": n8n_intake_result,
            "rejection_demo": {
                "request_id": esc_ev["id"],
                "checkpoint_before_decision": ckpt_before_rej,
                "final_status": rej_res.get("final_status"),
            },
            "approval_demo": {
                "request_id": approve_req_id,
                "checkpoint_before_decision": ckpt_before_app,
                "final_status": app_res.get("final_status") if app_res else None,
            },
            "recorded_faculty_decisions": get_faculty_decisions(),
        },
    )

    # 5. Export real A2A wire traces
    save_json(
        "a2a_communication.json",
        {
            "agent_card_url": f"{config.A2A_SERVER_URL}/.well-known/agent-card.json",
            "rpc_url": f"{config.A2A_SERVER_URL}/",
            "traces": get_a2a_traces(),
        },
    )

    # 6. Export real Email delivery & receipt verification evidence
    save_json(
        "email_delivery_evidence.json",
        {
            "n8n_online": n8n_h.get("online"),
            "configured_test_inbox": config.TEST_INBOX_EMAIL or "(not configured)",
            "deliveries": get_email_deliveries(),
            "last_email_result": (app_res or {}).get("email_result"),
        },
    )

    print("All evidence files exported to docs/evidence/.")


if __name__ == "__main__":
    main()
