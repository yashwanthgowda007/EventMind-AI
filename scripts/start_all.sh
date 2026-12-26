#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="$ROOT/.venv/bin/python"
STREAMLIT="$ROOT/.venv/bin/streamlit"

mkdir -p "$ROOT/logs"

echo "1) Generating sample PDFs (if missing)..."
"$PYTHON" scripts/generate_sample_pdfs.py

echo "2) Starting A2A Policy Reviewer Server on http://127.0.0.1:9100 ..."
"$PYTHON" -m app.a2a_server > "$ROOT/logs/a2a_server.log" 2>&1 &
A2A_PID=$!

echo "3) Starting FastAPI Bridge on http://127.0.0.1:8502 ..."
"$PYTHON" -m app.api > "$ROOT/logs/api_server.log" 2>&1 &
API_PID=$!

N8N_PID=""
if command -v n8n >/dev/null 2>&1; then
  echo "4) Starting n8n Automation Server on http://127.0.0.1:5678 ..."
  N8N_USER_FOLDER="$ROOT/.n8n" N8N_PORT=5678 N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=true n8n start > "$ROOT/logs/n8n.log" 2>&1 &
  N8N_PID=$!
fi

sleep 3
echo "5) Starting Streamlit UI on http://127.0.0.1:8501 ..."
echo "   (Press Ctrl+C to stop all services)"

trap 'kill "$A2A_PID" "$API_PID" ${N8N_PID:+"$N8N_PID"} 2>/dev/null || true' EXIT

"$STREAMLIT" run app/ui.py --server.port 8501
