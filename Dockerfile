# Multi-service Python image for College Event Planning Assistant.
# Used by docker-compose.yml and render.yaml for:
#   - A2A Policy Reviewer Server (port 9100)
#   - FastAPI Bridge (port 8502)
#   - Streamlit UI (port 8501)

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CREWAI_DISABLE_TELEMETRY=true \
    CREWAI_TRACING_ENABLED=false \
    OTEL_SDK_DISABLED=true

WORKDIR /app

# Install minimal system dependencies for reportlab/pypdf/onnxruntime
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY app/ app/
COPY documents/ documents/
COPY n8n/ n8n/
COPY scripts/ scripts/
COPY docs/ docs/
COPY .env.example .env.example

# Ensure sample PDFs exist and runtime directories are ready
RUN python scripts/generate_sample_pdfs.py && \
    mkdir -p /app/data /app/logs && \
    chmod +x scripts/start_all.sh scripts/docker_entrypoint.sh 2>/dev/null || true

# Pre-warm ChromaDB ONNX embeddings + sample PDF index at build time (optional fast boot)
RUN python -c "from app.rag import ingest_documents; print(ingest_documents(force_rebuild=True))" || true

EXPOSE 8501 8502 9100

CMD ["streamlit", "run", "app/ui.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
