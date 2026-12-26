"""Lightweight FastAPI bridge allowing n8n workflows to trigger and record
College Event Planning Assistant operations cleanly.

Run with:
    python -m app.api
"""

from __future__ import annotations

from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app import config
from app.a2a_client import check_a2a_server_health
from app.db import (
    create_event_request,
    get_agent_logs,
    get_event_request,
    get_latest_proposal,
    init_db,
    list_event_requests,
    log_agent_activity,
    record_faculty_decision,
    update_request_status,
)
from app.workflow import get_workflow_checkpoint_state, resume_event_workflow, start_event_workflow

app = FastAPI(title="College Event Planning Assistant API", version="1.0.0")


@app.on_event("startup")
def _startup() -> None:
    init_db()


class EventRequestInput(BaseModel):
    id: str | None = None
    event_name: str
    event_type: str
    event_date: str
    event_start_time: str = "10:00"
    event_end_time: str = "17:00"
    participants: int = Field(gt=0)
    budget: float = Field(ge=0)
    preferred_venue: str
    requirements: str
    requester_email: str = ""
    use_llm: bool = True
    trigger_workflow: bool = True


class DecisionRecordInput(BaseModel):
    request_id: str
    proposal_id: str | None = None
    decision: str
    faculty_name: str
    comments: str = ""
    resume_graph: bool = False


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "college-event-api",
        "a2a_policy_server": check_a2a_server_health(),
    }


@app.get("/events")
def list_events() -> list[dict[str, Any]]:
    return list_event_requests()


@app.get("/events/{request_id}")
def get_event(request_id: str) -> dict[str, Any]:
    ev = get_event_request(request_id)
    if not ev:
        raise HTTPException(status_code=404, detail="Event request not found")
    return {
        "request": ev,
        "proposal": get_latest_proposal(request_id),
        "checkpoint": get_workflow_checkpoint_state(request_id),
        "logs": get_agent_logs(request_id),
    }


@app.post("/events/register")
def register_event(payload: EventRequestInput) -> dict[str, Any]:
    """Called by n8n intake workflow to persist a new request and trigger LangGraph."""
    data = payload.model_dump()
    use_llm = data.pop("use_llm", True)
    trigger_wf = data.pop("trigger_workflow", True)

    existing = get_event_request(data["id"]) if data.get("id") else None
    ev = existing or create_event_request(data)

    update_request_status(ev["id"], ev["status"], n8n_intake_status="REGISTERED", n8n_intake_ref=f"n8n-{ev['id']}")
    log_agent_activity(
        ev["id"],
        "n8n Intake Webhook",
        "n8n_intake",
        f"Event request registered via API bridge (trigger_workflow={trigger_wf}).",
    )

    if trigger_wf:
        result = start_event_workflow(ev, use_llm=use_llm)
        return {
            "ok": True,
            "request_id": ev["id"],
            "proposal_id": result.get("proposal_id"),
            "status": result.get("final_status"),
            "needs_escalation": result.get("needs_escalation", False),
            "a2a_task_id": result.get("a2a_task_id", ""),
        }
    return {"ok": True, "request_id": ev["id"], "status": ev["status"]}


@app.post("/events/{request_id}/run")
def run_workflow(request_id: str, use_llm: bool = True) -> dict[str, Any]:
    ev = get_event_request(request_id)
    if not ev:
        raise HTTPException(status_code=404, detail="Event request not found")
    result = start_event_workflow(ev, use_llm=use_llm)
    return {
        "ok": True,
        "request_id": request_id,
        "proposal_id": result.get("proposal_id"),
        "status": result.get("final_status"),
        "needs_escalation": result.get("needs_escalation", False),
    }


@app.post("/events/decisions/record")
def record_decision(payload: DecisionRecordInput) -> dict[str, Any]:
    if payload.resume_graph:
        res = resume_event_workflow(
            request_id=payload.request_id,
            decision=payload.decision,
            faculty_name=payload.faculty_name,
            comments=payload.comments,
        )
        return {"ok": True, "resumed": True, "final_status": res.get("final_status")}
    rec = record_faculty_decision(
        request_id=payload.request_id,
        proposal_id=payload.proposal_id,
        decision=payload.decision,
        faculty_name=payload.faculty_name,
        comments=payload.comments,
    )
    return {"ok": True, "resumed": False, "record": rec}


if __name__ == "__main__":
    uvicorn.run(
        "app.api:app",
        host=config.API_HOST,
        port=config.API_PORT,
        reload=False,
    )
