"""ChromaDB RAG pipeline for the three sample college PDF documents.

- Ingests PDFs page-by-page using pypdf (preserving real page numbers).
- Splits text by section headings (`Section X.Y: ...`) so every chunk carries
  exact metadata: document_name, page_number, section, and sample_label.
- Embeds and stores chunks in a persistent local ChromaDB collection using
  ChromaDB's built-in ONNX sentence-transformer embeddings (`all-MiniLM-L6-v2`).
- Retrieves relevant passages with similarity scores and flags low-confidence
  or undocumented requirements for mandatory faculty escalation.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import chromadb
from pypdf import PdfReader

from app.config import CHROMA_PERSIST_DIR, DOCUMENTS_DIR

COLLECTION_NAME = "college_event_docs_v1"

DOCUMENT_DISPLAY_NAMES = {
    "College_Event_Guidelines_2026_27.pdf": "College Event Guidelines (2026–2027) [SAMPLE]",
    "Venue_Rules_and_Capacity_2026_27.pdf": "Venue Rules and Capacity Catalogue (2026–2027) [SAMPLE]",
    "Event_Cost_Catalogue_2026_27.pdf": "Event Cost Catalogue (2026–2027) [SAMPLE]",
}

# Activities explicitly noted as undocumented in Guidelines Section 3.2 or unlisted in Cost Catalogue
UNDOCUMENTED_KEYWORDS = [
    "drone",
    "aerial",
    "helicopter",
    "animal",
    "petting zoo",
    "rooftop",
    "live cooking",
    "barbecue",
    "laser show",
    "vr headset",
    "celebrity",
    "satellite truck",
    "hot air balloon",
    "swimming pool",
    "off-campus",
]


def _get_client() -> chromadb.PersistentClient:
    CHROMA_PERSIST_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(CHROMA_PERSIST_DIR))


def _split_page_into_sections(text: str) -> list[tuple[str, str]]:
    """Split a PDF page's extracted text into (section_title, chunk_body) pairs."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    sections: list[tuple[str, list[str]]] = []
    current_title = "Overview"
    current_lines: list[str] = []

    for ln in lines:
        if ln.startswith("SAMPLE COLLEGE DOCUMENT") and "Page " in ln:
            continue
        if re.match(r"^Section\s+\d+\.\d+\s*:", ln):
            if current_lines:
                sections.append((current_title, current_lines))
                current_lines = []
            current_title = ln
            current_lines.append(ln)
        else:
            current_lines.append(ln)

    if current_lines:
        sections.append((current_title, current_lines))

    results: list[tuple[str, str]] = []
    for title, body_lines in sections:
        body = "\n".join(body_lines).strip()
        if len(body) >= 40:
            results.append((title, body))
    return results


def ingest_documents(force_rebuild: bool = False) -> dict[str, Any]:
    """Ingest all sample PDFs into ChromaDB and return summary stats."""
    client = _get_client()

    existing = [c.name for c in client.list_collections()]
    if COLLECTION_NAME in existing and not force_rebuild:
        col = client.get_collection(COLLECTION_NAME)
        if col.count() > 0:
            return {"status": "ready", "chunks": col.count(), "rebuilt": False}

    if COLLECTION_NAME in existing:
        client.delete_collection(COLLECTION_NAME)

    col = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "description": "Sample College Event Planning Docs"},
    )

    ids: list[str] = []
    docs: list[str] = []
    metas: list[dict[str, Any]] = []
    files_indexed: list[str] = []

    pdf_files = sorted(DOCUMENTS_DIR.glob("*.pdf"))
    if not pdf_files:
        raise FileNotFoundError(
            f"No PDF files found in {DOCUMENTS_DIR}. Run scripts/generate_sample_pdfs.py first."
        )

    for pdf_path in pdf_files:
        reader = PdfReader(str(pdf_path))
        display_name = DOCUMENT_DISPLAY_NAMES.get(pdf_path.name, f"{pdf_path.name} [SAMPLE]")
        files_indexed.append(pdf_path.name)

        for page_idx, page in enumerate(reader.pages, start=1):
            raw_text = page.extract_text() or ""
            section_chunks = _split_page_into_sections(raw_text)
            for sec_idx, (sec_title, sec_body) in enumerate(section_chunks, start=1):
                chunk_id = f"{pdf_path.stem}_p{page_idx}_s{sec_idx}"
                ids.append(chunk_id)
                docs.append(f"[{display_name} | Page {page_idx} | {sec_title}]\n{sec_body}")
                metas.append(
                    {
                        "source_file": pdf_path.name,
                        "document_name": display_name,
                        "page": page_idx,
                        "section": sec_title,
                        "sample_document": True,
                    }
                )

    col.add(ids=ids, documents=docs, metadatas=metas)
    return {
        "status": "indexed",
        "files": files_indexed,
        "chunks": len(ids),
        "rebuilt": True,
    }


def retrieve_passages(
    query: str,
    n_results: int = 4,
    source_filter: str | None = None,
) -> list[dict[str, Any]]:
    """Query ChromaDB and return ranked passages with formatted citations."""
    ingest_documents(force_rebuild=False)
    client = _get_client()
    col = client.get_collection(COLLECTION_NAME)

    kwargs: dict[str, Any] = {
        "query_texts": [query],
        "n_results": min(n_results, max(1, col.count())),
        "include": ["documents", "metadatas", "distances"],
    }
    if source_filter:
        kwargs["where"] = {"source_file": source_filter}

    res = col.query(**kwargs)
    items: list[dict[str, Any]] = []

    documents = (res.get("documents") or [[]])[0]
    metadatas = (res.get("metadatas") or [[]])[0]
    distances = (res.get("distances") or [[]])[0]

    for doc, meta, dist in zip(documents, metadatas, distances):
        similarity = round(max(0.0, 1.0 - float(dist)), 3)
        citation = f"{meta['document_name']}, Page {meta['page']}, {meta['section']}"
        items.append(
            {
                "document_name": meta["document_name"],
                "source_file": meta["source_file"],
                "page": meta["page"],
                "section": meta["section"],
                "citation": citation,
                "similarity": similarity,
                "text": doc,
            }
        )
    return items


def retrieve_for_event(event: dict[str, Any]) -> dict[str, Any]:
    """Run targeted RAG queries across all three sample documents for an event."""
    base_query = (
        f"{event.get('event_name', '')} {event.get('event_type', '')} "
        f"{event.get('participants', '')} participants "
        f"venue {event.get('preferred_venue', '')} "
        f"budget {event.get('budget', '')} "
        f"{event.get('requirements', '')}"
    )

    guidelines = retrieve_passages(
        f"policy guidelines permissions curfew safety security prohibited {event.get('requirements', '')}",
        n_results=3,
        source_filter="College_Event_Guidelines_2026_27.pdf",
    )
    venues = retrieve_passages(
        f"venue capacity rules {event.get('preferred_venue', '')} {event.get('participants', '')} participants {event.get('event_type', '')}",
        n_results=3,
        source_filter="Venue_Rules_and_Capacity_2026_27.pdf",
    )
    costs = retrieve_passages(
        f"cost catalogue fee rental catering audio visual low-cost alternatives {event.get('preferred_venue', '')} {event.get('requirements', '')}",
        n_results=3,
        source_filter="Event_Cost_Catalogue_2026_27.pdf",
    )

    all_passages = guidelines + venues + costs
    # Deduplicate citations cleanly while preserving order
    seen: set[str] = set()
    citations: list[dict[str, Any]] = []
    for p in all_passages:
        if p["citation"] not in seen:
            seen.add(p["citation"])
            citations.append(
                {
                    "document_name": p["document_name"],
                    "source_file": p["source_file"],
                    "page": p["page"],
                    "section": p["section"],
                    "citation": p["citation"],
                    "similarity": p["similarity"],
                }
            )

    # Check for missing evidence / undocumented requirements
    req_text = f"{event.get('event_name', '')} {event.get('requirements', '')}".lower()
    missing_evidence: list[str] = []
    for kw in UNDOCUMENTED_KEYWORDS:
        if kw in req_text:
            missing_evidence.append(
                f"Requirement mentions '{kw}', which is NOT covered or priced in the sample college documents "
                f"(Guidelines, Page 3, Section 3.2; Cost Catalogue, Page 1, Section 1.2). Escalate to faculty."
            )

    # Also warn if top semantic match across corpus is unusually weak
    overall = retrieve_passages(base_query, n_results=2)
    top_sim = overall[0]["similarity"] if overall else 0.0
    if top_sim < 0.20:
        missing_evidence.append(
            f"Low RAG retrieval confidence (top similarity={top_sim:.2f}). Insufficient document evidence; escalate to faculty."
        )

    return {
        "guidelines": guidelines,
        "venues": venues,
        "costs": costs,
        "all_passages": all_passages,
        "citations": citations,
        "missing_evidence": missing_evidence,
        "top_similarity": top_sim,
    }


def format_passages_compact(passages: list[dict[str, Any]], max_chars: int = 1600) -> str:
    """Format retrieved chunks concisely for LLM prompts."""
    blocks = []
    total = 0
    for p in passages:
        snippet = p["text"].strip()
        if len(snippet) > 480:
            snippet = snippet[:480] + "..."
        block = f"SOURCE: [{p['citation']}]\n{snippet}"
        if total + len(block) > max_chars and blocks:
            break
        blocks.append(block)
        total += len(block)
    return "\n\n".join(blocks)
