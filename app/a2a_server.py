"""Standalone Policy Reviewer Agent exposed via the official A2A protocol (a2a-sdk v1.4).

Run as its own separate OS process:
    python -m app.a2a_server

Exposes:
  - Agent Card discovery: GET /.well-known/agent-card.json
  - A2A JSON-RPC endpoint: POST /
  - Health check: GET /health
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

import uvicorn
from fastapi import FastAPI
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    Part,
    Task,
    TaskState,
    TaskStatus,
)
from a2a.utils.constants import AGENT_CARD_WELL_KNOWN_PATH, TransportProtocol
from crewai import Agent, Crew, Process, Task as CrewTask

from app import config
from app.domain_rules import evaluate_policy_rules, find_venue
from app.llm_factory import build_crewai_llm, get_active_llm_label
from app.rag import format_passages_compact, ingest_documents, retrieve_passages

logging.basicConfig(level=logging.INFO, format="[A2A Policy Server] %(levelname)s %(message)s")
logger = logging.getLogger("a2a_policy_server")


def _run_crewai_policy_review(
    event: dict[str, Any],
    venue_name: str,
    rule_eval: dict[str, Any],
    rag_context: str,
) -> tuple[str, str]:
    """Run a genuine CrewAI Policy Reviewer Agent inside the remote A2A process."""
    llm = build_crewai_llm(temperature=0.1, max_tokens=240)
    policy_agent = Agent(
        role="College Policy Reviewer",
        goal=(
            "Audit campus event proposals strictly against College Event Guidelines "
            "and Venue Rules, cite document/page/section, and suggest compliant corrections."
        ),
        backstory=(
            "You are a careful college compliance officer reviewing student events. "
            "Never invent rules or allow prohibited/undocumented items."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    violations_txt = json.dumps(rule_eval["violations"], ensure_ascii=False)
    warnings_txt = json.dumps(rule_eval["warnings"], ensure_ascii=False)

    task = CrewTask(
        description=(
            f"Review this college event proposal strictly using the retrieved excerpts and rule audit.\n"
            f"Event: {event.get('event_name')} | Type: {event.get('event_type')} | "
            f"Date: {event.get('event_date')} ({event.get('event_start_time','10:00')}-{event.get('event_end_time','17:00')}) | "
            f"Participants: {event.get('participants')} | Budget: INR {event.get('budget')} | "
            f"Proposed Venue: {venue_name}\n"
            f"Requirements: {event.get('requirements')}\n"
            f"Rule Audit Status: {rule_eval['status']} | Tier: {rule_eval['approval_tier']}\n"
            f"Detected Violations: {violations_txt}\n"
            f"Warnings: {warnings_txt}\n\n"
            f"Retrieved Policy Excerpts:\n{rag_context}\n\n"
            "Write a concise review (under 150 words) covering: "
            "1) Compliance verdict, 2) Key violations/warnings with source citations (document, page, section), "
            "3) Concrete corrections or whether to escalate to faculty."
        ),
        expected_output="A concise, cited policy compliance review with actionable corrections.",
        agent=policy_agent,
    )

    crew = Crew(
        agents=[policy_agent],
        tasks=[task],
        process=Process.sequential,
        verbose=False,
    )
    result = crew.kickoff()
    return str(result).strip(), get_active_llm_label()


class PolicyReviewerExecutor(AgentExecutor):
    """A2A AgentExecutor that performs RAG + Policy Audit + CrewAI Policy Review."""

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task_id = context.task_id or str(uuid.uuid4())
        context_id = context.context_id or str(uuid.uuid4())

        # Ensure initial Task exists on the queue for A2A v1.x lifecycle
        if not context.current_task:
            initial_task = Task(
                id=task_id,
                context_id=context_id,
                status=TaskStatus(state=TaskState.TASK_STATE_SUBMITTED),
            )
            await event_queue.enqueue_event(initial_task)

        updater = TaskUpdater(event_queue, task_id, context_id)
        await updater.start_work()

        try:
            raw_input = context.get_user_input() or "{}"
            try:
                payload = json.loads(raw_input)
            except json.JSONDecodeError:
                payload = {"event": {"event_name": "Event", "requirements": raw_input, "participants": 0, "budget": 0}}

            event = payload.get("event", payload)
            proposed_venue_name = payload.get("proposed_venue") or event.get("preferred_venue", "")
            missing_evidence = payload.get("missing_evidence", [])
            use_llm = bool(payload.get("use_llm", True))

            logger.info(
                "Received A2A policy review task_id=%s event='%s' venue='%s'",
                task_id,
                event.get("event_name"),
                proposed_venue_name,
            )

            # Real RAG retrieval inside the remote Policy Reviewer process
            ingest_documents(force_rebuild=False)
            g_hits = retrieve_passages(
                f"guidelines curfew prohibited fire safety security permissions {event.get('requirements', '')}",
                n_results=3,
                source_filter="College_Event_Guidelines_2026_27.pdf",
            )
            v_hits = retrieve_passages(
                f"venue rules capacity {proposed_venue_name} {event.get('participants', '')} participants",
                n_results=2,
                source_filter="Venue_Rules_and_Capacity_2026_27.pdf",
            )
            policy_citations = [
                {
                    "document_name": h["document_name"],
                    "page": h["page"],
                    "section": h["section"],
                    "citation": h["citation"],
                    "similarity": h["similarity"],
                }
                for h in (g_hits + v_hits)
            ]
            rag_context = format_passages_compact(g_hits + v_hits, max_chars=1400)

            venue_obj = find_venue(proposed_venue_name)
            rule_eval = evaluate_policy_rules(event, venue_obj, missing_evidence=missing_evidence)

            llm_error = None
            llm_model = get_active_llm_label()
            if use_llm:
                try:
                    import asyncio

                    review_text, llm_model = await asyncio.to_thread(
                        _run_crewai_policy_review,
                        event,
                        proposed_venue_name,
                        rule_eval,
                        rag_context,
                    )
                except Exception as exc:
                    llm_error = str(exc)
                    logger.warning("LLM review call failed in A2A server: %s", exc)
                    review_text = (
                        f"Policy status: {rule_eval['status']} ({rule_eval['approval_tier']}). "
                        f"Found {len(rule_eval['violations'])} violation(s) and "
                        f"{len(rule_eval['warnings'])} warning(s) from RAG policy rules. "
                        f"(LLM narrative unavailable: {llm_error})"
                    )
            else:
                review_text = (
                    f"Deterministic audit complete: {rule_eval['status']} "
                    f"({len(rule_eval['violations'])} violations, {len(rule_eval['warnings'])} warnings)."
                )

            result_payload = {
                "agent": "Policy Reviewer Agent (Remote A2A Server)",
                "a2a_task_id": task_id,
                "a2a_context_id": context_id,
                "protocol": "A2A v1.0 JSON-RPC (a2a-sdk)",
                "llm_model": llm_model,
                "llm_error": llm_error,
                "proposed_venue": proposed_venue_name,
                "status": rule_eval["status"],
                "approval_tier": rule_eval["approval_tier"],
                "violations": rule_eval["violations"],
                "warnings": rule_eval["warnings"],
                "permissions": rule_eval["permissions"],
                "needs_escalation": rule_eval["needs_escalation"],
                "citations": policy_citations,
                "review_summary": review_text,
            }

            artifact_part = Part(text=json.dumps(result_payload, ensure_ascii=False))
            await updater.add_artifact(
                parts=[artifact_part],
                name="policy_review_report",
            )
            await updater.complete(
                message=updater.new_agent_message(parts=[artifact_part])
            )
            logger.info(
                "Completed A2A task_id=%s status=%s violations=%d",
                task_id,
                rule_eval["status"],
                len(rule_eval["violations"]),
            )
        except Exception as exc:
            logger.exception("A2A Policy Reviewer execution error")
            await updater.failed(
                message=updater.new_agent_message(
                    parts=[Part(text=json.dumps({"error": str(exc)}))]
                )
            )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        task_id = context.task_id or str(uuid.uuid4())
        context_id = context.context_id or str(uuid.uuid4())
        updater = TaskUpdater(event_queue, task_id, context_id)
        await updater.cancel()


def build_agent_card() -> AgentCard:
    return AgentCard(
        name="College Policy Reviewer Agent",
        description=(
            "Remote A2A agent that audits college event proposals against sample "
            "College Event Guidelines and Venue Rules using ChromaDB RAG and CrewAI."
        ),
        supported_interfaces=[
            AgentInterface(
                url=f"{config.A2A_SERVER_URL}/",
                protocol_binding=TransportProtocol.JSONRPC,
                protocol_version="1.0",
            )
        ],
        version="1.0.0",
        default_input_modes=["text/plain", "application/json"],
        default_output_modes=["application/json", "text/plain"],
        capabilities=AgentCapabilities(streaming=False, push_notifications=False),
        skills=[
            AgentSkill(
                id="policy_compliance_review",
                name="Policy & Venue Compliance Review",
                description=(
                    "Checks campus event proposals for capacity limits, curfews, "
                    "prohibited items, permissions, approval tiers, and missing RAG evidence."
                ),
                tags=["policy", "compliance", "rag", "college-events"],
                examples=[
                    "Audit TechFest 2027 for 220 participants at CS Seminar Hall",
                    "Check curfew and prohibited equipment rules for Cultural Night",
                ],
            )
        ],
    )


def create_app() -> FastAPI:
    app = FastAPI(title="College Policy Reviewer A2A Server", version="1.0.0")
    agent_card = build_agent_card()
    request_handler = DefaultRequestHandler(
        agent_executor=PolicyReviewerExecutor(),
        task_store=InMemoryTaskStore(),
        agent_card=agent_card,
    )

    add_a2a_routes_to_fastapi(
        app,
        agent_card_routes=create_agent_card_routes(
            agent_card=agent_card,
            card_url=AGENT_CARD_WELL_KNOWN_PATH,
        ),
        jsonrpc_routes=create_jsonrpc_routes(
            request_handler=request_handler,
            rpc_url="/",
            enable_v0_3_compat=True,
        ),
    )

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "agent": agent_card.name,
            "agent_card_url": f"{config.A2A_SERVER_URL}{AGENT_CARD_WELL_KNOWN_PATH}",
            "rpc_url": f"{config.A2A_SERVER_URL}/",
            "llm": get_active_llm_label(),
        }

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(
        "app.a2a_server:app",
        host=config.A2A_SERVER_HOST,
        port=config.A2A_SERVER_PORT,
        reload=False,
    )
