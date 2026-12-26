# LangGraph Workflow Diagram

This workflow matches the assignment specification exactly, using conditional routing and SQLite checkpointing so execution pauses safely for a genuine faculty decision and resumes afterward.

## State Machine Diagram

```mermaid
flowchart TD
    S(["Event Request Submitted"]) --> DR["document_retrieval<br/>(ChromaDB RAG across 3 Sample PDFs)"]
    DR --> EP["event_planner<br/>(CrewAI Event Planner Agent)"]
    EP --> BR["budget_reviewer<br/>(CrewAI Budget Reviewer Agent)"]
    BR --> PR["policy_reviewer_a2a<br/>(Remote Policy Reviewer via A2A JSON-RPC)"]

    PR --> C1{"Any budget or<br/>policy conflict?"}
    C1 -->|"Yes"| CR["conflict_resolution<br/>(Venue upgrade, cost optimization,<br/>curfew fix, or flag escalation)"]
    C1 -->|"No"| FP["final_proposal<br/>(Save proposal to SQLite)"]
    CR --> FP

    FP --> FA["faculty_approval<br/>(LangGraph interrupt() saved in SQLite)"]
    FA --> C2{"Faculty Decision?"}

    C2 -->|"APPROVED"| EM["email_delivery<br/>(n8n SMTP + IMAP Receipt Check)"]
    C2 -->|"REVISION_REQUESTED"| EP
    C2 -->|"REJECTED"| RE["rejected_end<br/>(No email sent)"]

    EM --> E(["END"])
    RE --> E
```

## Shared State Schema (`EventWorkflowState`)

Key fields persisted across nodes and SQLite checkpoints:

- `request_id`, `event`, `revision_count`, `revision_notes`
- `rag_citations`, `rag_venue_context`, `rag_cost_context`, `rag_missing_evidence`, `rag_top_similarity`
- `proposed_venue_name`, `schedule`, `budget_calc`, `planner_output`, `budget_output`
- `policy_review`, `a2a_task_id`
- `conflicts`, `resolutions`, `needs_escalation`, `escalation_reasons`
- `proposal_id`, `proposal_markdown`
- `faculty_decision`, `faculty_name`, `faculty_comments`
- `email_result`, `final_status`

## How Pause & Resume Works (Easy Viva Explanation)

1. When `start_event_workflow(event)` runs, LangGraph executes nodes up to `faculty_approval`.
2. Inside `node_faculty_approval`, calling `interrupt(...)` pauses execution and writes the exact state snapshot into `data/langgraph_checkpoints.db` keyed by `thread_id = request_id`.
3. Even if Streamlit restarts, the workflow stays safely paused at `faculty_approval`.
4. When a faculty member clicks **Approve**, **Request Revision**, or **Reject**, `resume_event_workflow(request_id, decision, ...)` invokes `Command(resume=...)` to continue from the exact checkpoint:
   - **Approve** → triggers n8n email workflow + IMAP receipt check → `END`
   - **Request Revision** → loops back to `event_planner` with faculty comments attached
   - **Reject** → records rejection in SQLite & n8n, skips email → `END`
