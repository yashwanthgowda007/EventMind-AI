"""Real n8n webhook client & IMAP email-receipt verifier.

Never fabricates n8n success or email receipt. If n8n is unreachable or IMAP
credentials are missing, returns explicit honest failure/unverified status.
"""

from __future__ import annotations

import email
import imaplib
import time
from email.header import decode_header
from typing import Any

import httpx

from app import config


def check_n8n_health() -> dict[str, Any]:
    try:
        with httpx.Client(timeout=4.0) as http:
            resp = http.get(f"{config.N8N_BASE_URL}/healthz")
            return {"online": resp.status_code == 200, "status_code": resp.status_code, "url": config.N8N_BASE_URL}
    except Exception as exc:
        return {"online": False, "error": str(exc), "url": config.N8N_BASE_URL}


def trigger_n8n_intake(event_request: dict[str, Any]) -> dict[str, Any]:
    """Send new event request to n8n intake webhook (registers & triggers workflow)."""
    if not config.N8N_ENABLED:
        return {"ok": False, "skipped": True, "reason": "N8N_ENABLED is false"}
    try:
        with httpx.Client(timeout=180.0) as http:
            resp = http.post(config.N8N_INTAKE_WEBHOOK_URL, json=event_request)
            body: Any
            try:
                body = resp.json()
            except Exception:
                body = {"raw": resp.text[:500]}
            return {
                "ok": 200 <= resp.status_code < 300,
                "status_code": resp.status_code,
                "webhook_url": config.N8N_INTAKE_WEBHOOK_URL,
                "response": body,
            }
    except Exception as exc:
        return {
            "ok": False,
            "webhook_url": config.N8N_INTAKE_WEBHOOK_URL,
            "error": str(exc),
        }


def trigger_n8n_decision_record(payload: dict[str, Any]) -> dict[str, Any]:
    """Notify n8n to record proposal results and faculty decision."""
    if not config.N8N_ENABLED:
        return {"ok": False, "skipped": True, "reason": "N8N_ENABLED is false"}
    try:
        with httpx.Client(timeout=20.0) as http:
            resp = http.post(config.N8N_DECISION_WEBHOOK_URL, json=payload)
            try:
                body = resp.json()
            except Exception:
                body = {"raw": resp.text[:500]}
            return {
                "ok": 200 <= resp.status_code < 300,
                "status_code": resp.status_code,
                "webhook_url": config.N8N_DECISION_WEBHOOK_URL,
                "response": body,
            }
    except Exception as exc:
        return {
            "ok": False,
            "webhook_url": config.N8N_DECISION_WEBHOOK_URL,
            "error": str(exc),
        }


def trigger_n8n_approval_email(payload: dict[str, Any]) -> dict[str, Any]:
    """Trigger n8n workflow to send an APPROVED proposal email via real SMTP."""
    if not config.N8N_ENABLED:
        return {"ok": False, "skipped": True, "reason": "N8N_ENABLED is false"}
    try:
        with httpx.Client(timeout=45.0) as http:
            resp = http.post(config.N8N_APPROVAL_WEBHOOK_URL, json=payload)
            try:
                body = resp.json()
            except Exception:
                body = {"raw": resp.text[:500]}
            return {
                "ok": 200 <= resp.status_code < 300,
                "status_code": resp.status_code,
                "webhook_url": config.N8N_APPROVAL_WEBHOOK_URL,
                "response": body,
            }
    except Exception as exc:
        return {
            "ok": False,
            "webhook_url": config.N8N_APPROVAL_WEBHOOK_URL,
            "error": str(exc),
        }


def _decode_str(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    out = []
    for content, charset in parts:
        if isinstance(content, bytes):
            out.append(content.decode(charset or "utf-8", errors="replace"))
        else:
            out.append(str(content))
    return "".join(out)


def verify_email_received_imap(
    subject_token: str,
    wait_seconds: int = 20,
    poll_interval: int = 4,
) -> dict[str, Any]:
    """Connect to the configured IMAP inbox and verify that the email actually arrived."""
    host = config.IMAP_HOST
    port = config.IMAP_PORT
    user = config.IMAP_USER
    password = config.IMAP_PASS

    if not (host and user and password):
        return {
            "verified": False,
            "method": "IMAP",
            "details": "IMAP credentials not configured in .env; inbox receipt could not be automatically verified.",
        }

    deadline = time.time() + max(0, wait_seconds)
    last_error = ""
    while True:
        try:
            mail = imaplib.IMAP4_SSL(host, port)
            mail.login(user, password)
            mail.select("INBOX")
            status, msg_nums = mail.search(None, "ALL")
            if status == "OK" and msg_nums and msg_nums[0]:
                ids = msg_nums[0].split()
                for mid in reversed(ids[-20:]):
                    st, msg_data = mail.fetch(mid, "(RFC822.HEADER)")
                    if st != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                        continue
                    msg = email.message_from_bytes(msg_data[0][1])
                    subj = _decode_str(msg.get("Subject"))
                    if subject_token.lower() in subj.lower():
                        result = {
                            "verified": True,
                            "method": f"IMAP ({host})",
                            "subject": subj,
                            "from": _decode_str(msg.get("From")),
                            "to": _decode_str(msg.get("To")),
                            "date": _decode_str(msg.get("Date")),
                            "message_id": _decode_str(msg.get("Message-ID")),
                            "details": f"Matched message in {host} INBOX for user {user}.",
                        }
                        mail.logout()
                        return result
            mail.logout()
        except Exception as exc:
            last_error = str(exc)

        if time.time() >= deadline:
            break
        time.sleep(poll_interval)

    return {
        "verified": False,
        "method": f"IMAP ({host})",
        "details": (
            f"No message matching '{subject_token}' found in INBOX within {wait_seconds}s. "
            + (f"Last error: {last_error}" if last_error else "")
        ).strip(),
    }
