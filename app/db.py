"""SQLite storage layer for event requests, proposals, agent logs, A2A traces,
faculty decisions, and email delivery records.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from app.config import SQLITE_DB_PATH


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def get_conn():
    SQLITE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(SQLITE_DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Create all tables if they do not exist."""
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS event_requests (
                id TEXT PRIMARY KEY,
                event_name TEXT NOT NULL,
                event_type TEXT NOT NULL,
                event_date TEXT NOT NULL,
                event_start_time TEXT DEFAULT '10:00',
                event_end_time TEXT DEFAULT '17:00',
                participants INTEGER NOT NULL,
                budget REAL NOT NULL,
                preferred_venue TEXT NOT NULL,
                requirements TEXT NOT NULL,
                requester_email TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'SUBMITTED',
                n8n_intake_status TEXT DEFAULT '',
                n8n_intake_ref TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS proposals (
                id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                recommended_venue TEXT,
                estimated_total REAL,
                contingency_amount REAL,
                grand_total REAL,
                budget_breakdown_json TEXT,
                schedule_json TEXT,
                permissions_json TEXT,
                citations_json TEXT,
                policy_status TEXT,
                conflicts_json TEXT,
                resolutions_json TEXT,
                needs_escalation INTEGER DEFAULT 0,
                escalation_reasons_json TEXT,
                proposal_markdown TEXT,
                planner_output TEXT,
                budget_output TEXT,
                policy_output TEXT,
                a2a_task_id TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (request_id) REFERENCES event_requests (id)
            );

            CREATE TABLE IF NOT EXISTS agent_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                agent_name TEXT NOT NULL,
                stage TEXT NOT NULL,
                message TEXT NOT NULL,
                details_json TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS a2a_traces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                agent_card_url TEXT NOT NULL,
                rpc_url TEXT NOT NULL,
                task_id TEXT,
                context_id TEXT,
                request_payload_json TEXT,
                response_payload_json TEXT,
                http_status INTEGER,
                latency_ms REAL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS faculty_decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                proposal_id TEXT,
                decision TEXT NOT NULL,
                faculty_name TEXT NOT NULL,
                comments TEXT,
                decided_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_deliveries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                proposal_id TEXT,
                recipient_email TEXT NOT NULL,
                subject TEXT NOT NULL,
                n8n_status TEXT,
                smtp_message_id TEXT,
                receipt_verified INTEGER DEFAULT 0,
                verification_method TEXT,
                verification_details TEXT,
                sent_at TEXT NOT NULL
            );
            """
        )


def create_event_request(data: dict[str, Any]) -> dict[str, Any]:
    init_db()
    req_id = data.get("id") or f"EVT-{uuid.uuid4().hex[:8].upper()}"
    now = _now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO event_requests (
                id, event_name, event_type, event_date, event_start_time,
                event_end_time, participants, budget, preferred_venue,
                requirements, requester_email, status, n8n_intake_status,
                n8n_intake_ref, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                req_id,
                data["event_name"].strip(),
                data["event_type"].strip(),
                str(data["event_date"]),
                data.get("event_start_time", "10:00"),
                data.get("event_end_time", "17:00"),
                int(data["participants"]),
                float(data["budget"]),
                data["preferred_venue"].strip(),
                data["requirements"].strip(),
                data.get("requester_email", "").strip(),
                data.get("status", "SUBMITTED"),
                data.get("n8n_intake_status", ""),
                data.get("n8n_intake_ref", ""),
                now,
                now,
            ),
        )
    return get_event_request(req_id)


def update_request_status(
    req_id: str,
    status: str,
    n8n_intake_status: str | None = None,
    n8n_intake_ref: str | None = None,
) -> None:
    init_db()
    with get_conn() as conn:
        if n8n_intake_status is not None or n8n_intake_ref is not None:
            conn.execute(
                """
                UPDATE event_requests
                SET status = ?,
                    n8n_intake_status = COALESCE(?, n8n_intake_status),
                    n8n_intake_ref = COALESCE(?, n8n_intake_ref),
                    updated_at = ?
                WHERE id = ?
                """,
                (status, n8n_intake_status, n8n_intake_ref, _now(), req_id),
            )
        else:
            conn.execute(
                "UPDATE event_requests SET status = ?, updated_at = ? WHERE id = ?",
                (status, _now(), req_id),
            )


def get_event_request(req_id: str) -> dict[str, Any] | None:
    init_db()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM event_requests WHERE id = ?", (req_id,)
        ).fetchone()
    return dict(row) if row else None


def list_event_requests() -> list[dict[str, Any]]:
    init_db()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM event_requests ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def save_proposal(request_id: str, proposal: dict[str, Any]) -> str:
    init_db()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS max_v FROM proposals WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        version = int(row["max_v"]) + 1
        proposal_id = f"PROP-{request_id.replace('EVT-', '')}-V{version}"
        conn.execute(
            """
            INSERT INTO proposals (
                id, request_id, version, recommended_venue,
                estimated_total, contingency_amount, grand_total,
                budget_breakdown_json, schedule_json, permissions_json,
                citations_json, policy_status, conflicts_json, resolutions_json,
                needs_escalation, escalation_reasons_json, proposal_markdown,
                planner_output, budget_output, policy_output, a2a_task_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                proposal_id,
                request_id,
                version,
                proposal.get("recommended_venue", ""),
                float(proposal.get("estimated_total", 0.0)),
                float(proposal.get("contingency_amount", 0.0)),
                float(proposal.get("grand_total", 0.0)),
                json.dumps(proposal.get("budget_breakdown", [])),
                json.dumps(proposal.get("schedule", [])),
                json.dumps(proposal.get("permissions", [])),
                json.dumps(proposal.get("citations", [])),
                proposal.get("policy_status", ""),
                json.dumps(proposal.get("conflicts", [])),
                json.dumps(proposal.get("resolutions", [])),
                1 if proposal.get("needs_escalation") else 0,
                json.dumps(proposal.get("escalation_reasons", [])),
                proposal.get("proposal_markdown", ""),
                proposal.get("planner_output", ""),
                proposal.get("budget_output", ""),
                proposal.get("policy_output", ""),
                proposal.get("a2a_task_id", ""),
                _now(),
            ),
        )
    return proposal_id


def _deserialize_proposal(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    for key in (
        "budget_breakdown",
        "schedule",
        "permissions",
        "citations",
        "conflicts",
        "resolutions",
        "escalation_reasons",
    ):
        raw = d.pop(f"{key}_json", "[]") or "[]"
        try:
            d[key] = json.loads(raw)
        except Exception:
            d[key] = []
    d["needs_escalation"] = bool(d.get("needs_escalation"))
    return d


def get_latest_proposal(request_id: str) -> dict[str, Any] | None:
    init_db()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM proposals WHERE request_id = ? ORDER BY version DESC LIMIT 1",
            (request_id,),
        ).fetchone()
    return _deserialize_proposal(row) if row else None


def get_proposals_for_request(request_id: str) -> list[dict[str, Any]]:
    init_db()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM proposals WHERE request_id = ? ORDER BY version DESC",
            (request_id,),
        ).fetchall()
    return [_deserialize_proposal(r) for r in rows]


def log_agent_activity(
    request_id: str,
    agent_name: str,
    stage: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> None:
    init_db()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO agent_logs (request_id, agent_name, stage, message, details_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                agent_name,
                stage,
                message,
                json.dumps(details or {}, default=str),
                _now(),
            ),
        )


def get_agent_logs(request_id: str | None = None) -> list[dict[str, Any]]:
    init_db()
    with get_conn() as conn:
        if request_id:
            rows = conn.execute(
                "SELECT * FROM agent_logs WHERE request_id = ? ORDER BY id ASC",
                (request_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM agent_logs ORDER BY id DESC LIMIT 100"
            ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        try:
            d["details"] = json.loads(d.pop("details_json") or "{}")
        except Exception:
            d["details"] = {}
        result.append(d)
    return result


def log_a2a_trace(
    request_id: str,
    agent_card_url: str,
    rpc_url: str,
    task_id: str,
    context_id: str,
    request_payload: dict[str, Any],
    response_payload: dict[str, Any],
    http_status: int,
    latency_ms: float,
) -> None:
    init_db()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO a2a_traces (
                request_id, agent_card_url, rpc_url, task_id, context_id,
                request_payload_json, response_payload_json, http_status, latency_ms, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                agent_card_url,
                rpc_url,
                task_id,
                context_id,
                json.dumps(request_payload, default=str),
                json.dumps(response_payload, default=str),
                http_status,
                round(latency_ms, 2),
                _now(),
            ),
        )


def get_a2a_traces(request_id: str | None = None) -> list[dict[str, Any]]:
    init_db()
    with get_conn() as conn:
        if request_id:
            rows = conn.execute(
                "SELECT * FROM a2a_traces WHERE request_id = ? ORDER BY id DESC",
                (request_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM a2a_traces ORDER BY id DESC LIMIT 50"
            ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["request_payload"] = json.loads(d.pop("request_payload_json") or "{}")
        d["response_payload"] = json.loads(d.pop("response_payload_json") or "{}")
        result.append(d)
    return result


def record_faculty_decision(
    request_id: str,
    proposal_id: str | None,
    decision: str,
    faculty_name: str,
    comments: str,
) -> dict[str, Any]:
    init_db()
    now = _now()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO faculty_decisions (
                request_id, proposal_id, decision, faculty_name, comments, decided_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (request_id, proposal_id, decision.upper(), faculty_name.strip(), comments.strip(), now),
        )
        decision_id = cur.lastrowid
    return {
        "id": decision_id,
        "request_id": request_id,
        "proposal_id": proposal_id,
        "decision": decision.upper(),
        "faculty_name": faculty_name.strip(),
        "comments": comments.strip(),
        "decided_at": now,
    }


def get_faculty_decisions(request_id: str | None = None) -> list[dict[str, Any]]:
    init_db()
    with get_conn() as conn:
        if request_id:
            rows = conn.execute(
                "SELECT * FROM faculty_decisions WHERE request_id = ? ORDER BY id DESC",
                (request_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM faculty_decisions ORDER BY id DESC LIMIT 100"
            ).fetchall()
    return [dict(r) for r in rows]


def record_email_delivery(
    request_id: str,
    proposal_id: str | None,
    recipient_email: str,
    subject: str,
    n8n_status: str,
    smtp_message_id: str = "",
    receipt_verified: bool = False,
    verification_method: str = "",
    verification_details: str = "",
) -> dict[str, Any]:
    init_db()
    now = _now()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO email_deliveries (
                request_id, proposal_id, recipient_email, subject,
                n8n_status, smtp_message_id, receipt_verified,
                verification_method, verification_details, sent_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                proposal_id,
                recipient_email,
                subject,
                n8n_status,
                smtp_message_id,
                1 if receipt_verified else 0,
                verification_method,
                verification_details,
                now,
            ),
        )
        eid = cur.lastrowid
    return {
        "id": eid,
        "request_id": request_id,
        "proposal_id": proposal_id,
        "recipient_email": recipient_email,
        "subject": subject,
        "n8n_status": n8n_status,
        "smtp_message_id": smtp_message_id,
        "receipt_verified": receipt_verified,
        "verification_method": verification_method,
        "verification_details": verification_details,
        "sent_at": now,
    }


def get_email_deliveries(request_id: str | None = None) -> list[dict[str, Any]]:
    init_db()
    with get_conn() as conn:
        if request_id:
            rows = conn.execute(
                "SELECT * FROM email_deliveries WHERE request_id = ? ORDER BY id DESC",
                (request_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM email_deliveries ORDER BY id DESC LIMIT 100"
            ).fetchall()
    return [dict(r) for r in rows]


def get_dashboard_stats() -> dict[str, int]:
    init_db()
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM event_requests").fetchone()[0]
        pending = conn.execute(
            "SELECT COUNT(*) FROM event_requests WHERE status IN ('AWAITING_APPROVAL', 'ESCALATED')"
        ).fetchone()[0]
        approved = conn.execute(
            "SELECT COUNT(*) FROM event_requests WHERE status IN ('APPROVED', 'EMAILED')"
        ).fetchone()[0]
        rejected = conn.execute(
            "SELECT COUNT(*) FROM event_requests WHERE status = 'REJECTED'"
        ).fetchone()[0]
        revision = conn.execute(
            "SELECT COUNT(*) FROM event_requests WHERE status = 'REVISION_REQUESTED'"
        ).fetchone()[0]
        a2a_calls = conn.execute("SELECT COUNT(*) FROM a2a_traces").fetchone()[0]
        emails = conn.execute(
            "SELECT COUNT(*) FROM email_deliveries WHERE receipt_verified = 1"
        ).fetchone()[0]
    return {
        "total": total,
        "pending": pending,
        "approved": approved,
        "rejected": rejected,
        "revision": revision,
        "a2a_calls": a2a_calls,
        "verified_emails": emails,
    }
