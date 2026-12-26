"""CrewAI multi-agent module for Event Planner Agent and Budget Reviewer Agent.

(The third agent, Policy Reviewer Agent, runs in its own OS process in
`app/a2a_server.py` and communicates over the official A2A protocol.)
"""

from __future__ import annotations

import json
from typing import Any

from crewai import Agent, Crew, Process, Task

from app.llm_factory import build_crewai_llm, get_active_llm_label


def run_event_planner_crew(
    event: dict[str, Any],
    recommended_venue: dict[str, Any] | None,
    schedule: list[dict[str, str]],
    rag_context: str,
    revision_notes: str = "",
) -> dict[str, Any]:
    """Run the Event Planner Agent via CrewAI using retrieved RAG passages."""
    venue_label = recommended_venue["name"] if recommended_venue else "NO SUITABLE CAMPUS VENUE"
    venue_cap = recommended_venue["capacity"] if recommended_venue else 0
    schedule_txt = "\n".join(f"- {s['time']}: {s['activity']}" for s in schedule)
    rev_block = f"\nFaculty / Conflict Revision Notes:\n{revision_notes}\n" if revision_notes else ""

    llm = build_crewai_llm(temperature=0.25, max_tokens=260)
    planner = Agent(
        role="College Event Planner",
        goal=(
            "Create a practical, student-friendly college event proposal grounded "
            "strictly in the retrieved sample college documents."
        ),
        backstory=(
            "You are an experienced engineering college event coordinator who "
            "suggests suitable venues, activities, and schedules with source citations."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    task = Task(
        description=(
            f"Draft the initial event plan for:\n"
            f"- Event Name: {event['event_name']}\n"
            f"- Type: {event['event_type']}\n"
            f"- Date & Time: {event['event_date']} ({event.get('event_start_time','10:00')}–{event.get('event_end_time','17:00')})\n"
            f"- Participants: {event['participants']}\n"
            f"- Available Budget: INR {event['budget']}\n"
            f"- Preferred Venue: {event['preferred_venue']}\n"
            f"- Candidate Suitable Venue: {venue_label} (Capacity: {venue_cap})\n"
            f"- Requirements: {event['requirements']}\n"
            f"{rev_block}\n"
            f"Suggested Schedule:\n{schedule_txt}\n\n"
            f"Retrieved RAG Evidence:\n{rag_context}\n\n"
            "Write a concise event plan (under 150 words) recommending the venue, "
            "3-4 key activities, and citing the retrieved document name, page, and section."
        ),
        expected_output="A concise, cited event proposal plan with venue and activity recommendations.",
        agent=planner,
    )

    crew = Crew(
        agents=[planner],
        tasks=[task],
        process=Process.sequential,
        verbose=False,
    )
    output = str(crew.kickoff()).strip()
    return {
        "agent": "Event Planner Agent (CrewAI)",
        "llm_model": get_active_llm_label(),
        "output": output,
    }


def run_budget_reviewer_crew(
    event: dict[str, Any],
    venue_name: str,
    budget_calc: dict[str, Any],
    rag_cost_context: str,
    planner_summary: str,
) -> dict[str, Any]:
    """Run the Budget Reviewer Agent via CrewAI collaborating on the planner's output."""
    items_txt = "\n".join(
        f"- {i['item']}: {i['quantity']} x INR {i['unit_cost']} = INR {i['total']} ({i['citation']})"
        for i in budget_calc["items"]
    )
    status = "WITHIN BUDGET" if budget_calc["within_budget"] else "OVER BUDGET"

    llm = build_crewai_llm(temperature=0.1, max_tokens=240)
    reviewer = Agent(
        role="College Budget Reviewer",
        goal=(
            "Validate event costs strictly against the Event Cost Catalogue and "
            "recommend affordable catalogue-backed alternatives whenever over budget."
        ),
        backstory=(
            "You are a student council finance auditor who never invents prices "
            "and always cites the Event Cost Catalogue."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    task = Task(
        description=(
            f"Review the Event Planner's draft for '{event['event_name']}' at {venue_name}.\n"
            f"Available Budget: INR {event['budget']}\n"
            f"Calculated Subtotal: INR {budget_calc['subtotal']}\n"
            f"10% Contingency: INR {budget_calc['contingency']}\n"
            f"Grand Total: INR {budget_calc['grand_total']} ({status})\n"
            f"Refundable Cleaning Deposit (separate): INR {budget_calc['refundable_deposit']}\n\n"
            f"Planner Draft Excerpt:\n{planner_summary[:350]}\n\n"
            f"Catalogue Line Items:\n{items_txt}\n\n"
            f"Retrieved Cost Catalogue Evidence:\n{rag_cost_context}\n\n"
            "Write a concise finance review (under 140 words): confirm total vs budget, "
            "highlight any deficit, and cite approved low-cost alternatives if over budget."
        ),
        expected_output="A concise, cited budget review with status and affordable alternatives if needed.",
        agent=reviewer,
    )

    crew = Crew(
        agents=[reviewer],
        tasks=[task],
        process=Process.sequential,
        verbose=False,
    )
    output = str(crew.kickoff()).strip()
    return {
        "agent": "Budget Reviewer Agent (CrewAI)",
        "llm_model": get_active_llm_label(),
        "output": output,
    }


def run_collaborative_planning_crew(
    event: dict[str, Any],
    recommended_venue: dict[str, Any] | None,
    budget_calc: dict[str, Any],
    schedule: list[dict[str, str]],
    rag_venue_context: str,
    rag_cost_context: str,
    revision_notes: str = "",
) -> dict[str, Any]:
    """Run Event Planner + Budget Reviewer together as a single sequential CrewAI Crew.

    Passing Task 1's output as explicit `context=[plan_task]` demonstrates genuine
    CrewAI multi-agent collaboration!
    """
    venue_label = recommended_venue["name"] if recommended_venue else "NO SUITABLE CAMPUS VENUE"
    venue_cap = recommended_venue["capacity"] if recommended_venue else 0
    schedule_txt = "\n".join(f"- {s['time']}: {s['activity']}" for s in schedule)
    items_txt = "\n".join(
        f"- {i['item']}: {i['quantity']} x INR {i['unit_cost']} = INR {i['total']}"
        for i in budget_calc["items"]
    )
    status = "WITHIN BUDGET" if budget_calc["within_budget"] else "OVER BUDGET"
    rev_block = f"\nRevision Notes: {revision_notes}\n" if revision_notes else ""

    llm = build_crewai_llm(temperature=0.15, max_tokens=220)

    planner = Agent(
        role="College Event Planner",
        goal="Propose a practical college event plan grounded in the sample college documents.",
        backstory="Experienced campus event coordinator who cites venues and rules accurately.",
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )
    budget_reviewer = Agent(
        role="College Budget Reviewer",
        goal="Audit the planner's proposal strictly against the Event Cost Catalogue and suggest cheaper options if over budget.",
        backstory="Accurate student affairs finance reviewer who never fabricates prices.",
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    plan_task = Task(
        description=(
            f"Plan '{event['event_name']}' ({event['event_type']}, {event['participants']} participants, "
            f"date {event['event_date']}, budget INR {event['budget']}, preferred venue '{event['preferred_venue']}', "
            f"candidate venue '{venue_label}' cap {venue_cap}).\n"
            f"Requirements: {event['requirements']}{rev_block}\n"
            f"Schedule:\n{schedule_txt}\n\n"
            f"RAG Venue/Guidelines Context:\n{rag_venue_context}\n\n"
            "Write under 120 words: recommend venue, key activities, and cite document/page/section."
        ),
        expected_output="Concise, cited event proposal plan.",
        agent=planner,
    )

    budget_task = Task(
        description=(
            f"Audit the Event Planner's plan for '{event['event_name']}' at '{venue_label}'.\n"
            f"Available Budget: INR {event['budget']} | Subtotal: INR {budget_calc['subtotal']} | "
            f"10% Contingency: INR {budget_calc['contingency']} | Grand Total: INR {budget_calc['grand_total']} ({status}).\n"
            f"Line Items:\n{items_txt}\n\n"
            f"RAG Cost Catalogue Context:\n{rag_cost_context}\n\n"
            "Write under 110 words: verify budget status, note key cost drivers, and suggest "
            "catalogue-backed low-cost alternatives if over budget."
        ),
        expected_output="Concise, cited budget audit.",
        agent=budget_reviewer,
        context=[plan_task],
    )

    crew = Crew(
        agents=[planner, budget_reviewer],
        tasks=[plan_task, budget_task],
        process=Process.sequential,
        verbose=False,
    )
    crew.kickoff()

    planner_out = str(plan_task.output.raw if plan_task.output else "").strip()
    budget_out = str(budget_task.output.raw if budget_task.output else "").strip()
    return {
        "llm_model": get_active_llm_label(),
        "planner_output": planner_out,
        "budget_output": budget_out,
    }
