#!/usr/bin/env bash
set -euo pipefail

cd /app
mkdir -p /app/data /app/logs /app/.n8n

export A2A_SERVER_HOST="${A2A_SERVER_HOST:-127.0.0.1}"
export A2A_SERVER_PORT="${A2A_SERVER_PORT:-9100}"
export A2A_SERVER_URL="${A2A_SERVER_URL:-http://127.0.0.1:${A2A_SERVER_PORT}}"
export API_HOST="${API_HOST:-127.0.0.1}"
export API_PORT="${API_PORT:-8502}"
export API_BASE_URL="${API_BASE_URL:-http://127.0.0.1:${API_PORT}}"
export N8N_USER_FOLDER="${N8N_USER_FOLDER:-/app/.n8n}"
export N8N_PORT="${N8N_PORT:-5678}"
export N8N_BASE_URL="${N8N_BASE_URL:-http://127.0.0.1:${N8N_PORT}}"
export STREAMLIT_PORT="${PORT:-${STREAMLIT_PORT:-8501}}"

# Import n8n workflows + optional SMTP credentials on first container start
if command -v n8n >/dev/null 2>&1 && [ ! -f "${N8N_USER_FOLDER}/.bootstrapped" ]; then
  echo "[entrypoint] Bootstrapping n8n workflows..."
  if [ -n "${SMTP_HOST:-}" ] && [ -n "${SMTP_USER:-}" ] && [ -n "${SMTP_PASS:-}" ]; then
    python3 - <<'PY'
import json, os
from pathlib import Path
cred = [{
    "id": "smtp-college-events",
    "name": "College Event SMTP",
    "type": "smtp",
    "data": {
        "user": os.environ["SMTP_USER"],
        "password": os.environ["SMTP_PASS"],
        "host": os.environ["SMTP_HOST"],
        "port": int(os.environ.get("SMTP_PORT", "587")),
        "secure": int(os.environ.get("SMTP_PORT", "587")) == 465,
        "disableStartTls": False,
    },
}]
Path("/tmp/n8n_smtp_cred.json").write_text(json.dumps(cred))
PY
    n8n import:credentials --input=/tmp/n8n_smtp_cred.json || true
    rm -f /tmp/n8n_smtp_cred.json
  fi

  for wf in /app/n8n/event_request_intake.json /app/n8n/record_faculty_decision.json /app/n8n/proposal_approval_email.json; do
    n8n import:workflow --input="$wf" || true
  done

  # Activate all imported workflows
  for wid in $(n8n list:workflow 2>/dev/null | cut -d'|' -f1); do
    n8n update:workflow --active=true --id="$wid" || true
  done
  touch "${N8N_USER_FOLDER}/.bootstrapped"
fi

echo "[entrypoint] Starting A2A Policy Reviewer Server on :${A2A_SERVER_PORT}..."
python -m app.a2a_server > /app/logs/a2a_server.log 2>&1 &
A2A_PID=$!

echo "[entrypoint] Starting FastAPI Bridge on :${API_PORT}..."
python -m app.api > /app/logs/api_server.log 2>&1 &
API_PID=$!

N8N_PID=""
if command -v n8n >/dev/null 2>&1; then
  echo "[entrypoint] Starting n8n Automation Server on :${N8N_PORT}..."
  n8n start > /app/logs/n8n.log 2>&1 &
  N8N_PID=$!
fi

cleanup() {
  kill "$A2A_PID" "$API_PID" ${N8N_PID:+"$N8N_PID"} 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# Give helper services a moment to initialize before exposing Streamlit UI
sleep 4

echo "[entrypoint] Starting Streamlit UI on 0.0.0.0:${STREAMLIT_PORT}..."
exec streamlit run app/ui.py \
  --server.port="${STREAMLIT_PORT}" \
  --server.address=0.0.0.0 \
  --server.headless=true
