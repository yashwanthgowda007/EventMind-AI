"""Real A2A protocol client for calling the remote Policy Reviewer Agent.

Uses `a2a-sdk` (`A2ACardResolver` + `create_client`) over JSON-RPC HTTP and
persists full request/response wire traces to SQLite for viva evidence.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

import httpx
from google.protobuf.json_format import MessageToDict
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.types import Message, Part, Role, SendMessageRequest
from a2a.utils.constants import AGENT_CARD_WELL_KNOWN_PATH, TransportProtocol

from app import config
from app.db import log_a2a_trace


async def _fetch_card_json(base_url: str) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}{AGENT_CARD_WELL_KNOWN_PATH}"
    async with httpx.AsyncClient(timeout=10.0) as http:
        resp = await http.get(url)
        resp.raise_for_status()
        return resp.json()


def check_a2a_server_health() -> dict[str, Any]:
    """Quick sync health check against the separate A2A server process."""
    try:
        with httpx.Client(timeout=5.0) as http:
            resp = http.get(f"{config.A2A_SERVER_URL}/health")
            if resp.status_code == 200:
                return {"online": True, **resp.json()}
            return {"online": False, "error": f"HTTP {resp.status_code}"}
    except Exception as exc:
        return {"online": False, "error": str(exc)}


async def _send_policy_review_async(
    request_id: str,
    event: dict[str, Any],
    proposed_venue: str,
    missing_evidence: list[str] | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    base_url = config.A2A_SERVER_URL.rstrip("/")
    card_url = f"{base_url}{AGENT_CARD_WELL_KNOWN_PATH}"
    rpc_url = f"{base_url}/"

    payload_dict = {
        "event": event,
        "proposed_venue": proposed_venue,
        "missing_evidence": missing_evidence or [],
        "use_llm": use_llm,
    }
    payload_text = json.dumps(payload_dict, ensure_ascii=False)

    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=180.0) as http_client:
        # 1. Discover Agent Card via the standard A2A well-known endpoint
        resolver = A2ACardResolver(httpx_client=http_client, base_url=base_url)
        agent_card = await resolver.get_agent_card()
        card_dict = MessageToDict(agent_card, preserving_proto_field_name=True)

        # 2. Construct official A2A JSON-RPC client (non-streaming request/response)
        client_config = ClientConfig(
            streaming=False,
            polling=False,
            httpx_client=http_client,
            supported_protocol_bindings=[TransportProtocol.JSONRPC],
        )
        client = await create_client(agent_card, client_config=client_config)

        message_id = str(uuid.uuid4())
        context_id = f"ctx-{request_id}"
        a2a_msg = Message(
            message_id=message_id,
            context_id=context_id,
            role=Role.ROLE_USER,
            parts=[Part(text=payload_text)],
        )
        send_req = SendMessageRequest(message=a2a_msg)

        response_events: list[dict[str, Any]] = []
        result_data: dict[str, Any] = {}
        task_id = ""

        async for stream_resp in client.send_message(send_req):
            evt_dict = MessageToDict(stream_resp, preserving_proto_field_name=True)
            response_events.append(evt_dict)

            if stream_resp.HasField("task"):
                task_obj = stream_resp.task
                task_id = task_obj.id
                if task_obj.artifacts:
                    for art in task_obj.artifacts:
                        for p in art.parts:
                            if p.text:
                                try:
                                    result_data = json.loads(p.text)
                                except Exception:
                                    result_data = {"review_summary": p.text}
                if not result_data and task_obj.status and task_obj.status.message:
                    for p in task_obj.status.message.parts:
                        if p.text:
                            try:
                                result_data = json.loads(p.text)
                            except Exception:
                                result_data = {"review_summary": p.text}
            elif stream_resp.HasField("message"):
                for p in stream_resp.message.parts:
                    if p.text:
                        try:
                            result_data = json.loads(p.text)
                        except Exception:
                            result_data = {"review_summary": p.text}

    latency_ms = (time.perf_counter() - t0) * 1000.0
    trace_req = {
        "protocol": "A2A v1.0 JSON-RPC (SendMessage)",
        "agent_card_discovered": {
            "name": card_dict.get("name"),
            "version": card_dict.get("version"),
            "interfaces": card_dict.get("supported_interfaces", []),
        },
        "message_id": message_id,
        "context_id": context_id,
        "payload": payload_dict,
    }
    trace_resp = {
        "events_count": len(response_events),
        "task_id": task_id,
        "events": response_events,
    }

    log_a2a_trace(
        request_id=request_id,
        agent_card_url=card_url,
        rpc_url=rpc_url,
        task_id=task_id,
        context_id=context_id,
        request_payload=trace_req,
        response_payload=trace_resp,
        http_status=200,
        latency_ms=latency_ms,
    )

    if not result_data:
        raise RuntimeError(f"A2A server returned no policy review artifact. Events: {response_events}")

    result_data["a2a_latency_ms"] = round(latency_ms, 2)
    result_data["agent_card_url"] = card_url
    result_data["rpc_url"] = rpc_url
    result_data["discovered_agent_name"] = card_dict.get("name")
    return result_data


def call_policy_reviewer_a2a(
    request_id: str,
    event: dict[str, Any],
    proposed_venue: str,
    missing_evidence: list[str] | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    """Synchronous wrapper to invoke the remote Policy Reviewer Agent over real A2A."""
    try:
        return asyncio.run(
            _send_policy_review_async(
                request_id=request_id,
                event=event,
                proposed_venue=proposed_venue,
                missing_evidence=missing_evidence,
                use_llm=use_llm,
            )
        )
    except RuntimeError as exc:
        if "running event loop" in str(exc):
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(
                    asyncio.run,
                    _send_policy_review_async(
                        request_id=request_id,
                        event=event,
                        proposed_venue=proposed_venue,
                        missing_evidence=missing_evidence,
                        use_llm=use_llm,
                    ),
                ).result()
        raise
