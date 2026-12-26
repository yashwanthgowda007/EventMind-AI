"""Configurable LLM factory supporting local Ollama and free-tier cloud APIs.

Used by CrewAI agents (Event Planner, Budget Reviewer, and the remote A2A
Policy Reviewer). Never hardcodes API keys.
"""

from __future__ import annotations

import os
from crewai import LLM

from app import config


def get_active_llm_label() -> str:
    provider = config.LLM_PROVIDER
    if provider == "gemini":
        return f"Gemini ({config.GEMINI_MODEL})"
    if provider == "groq":
        return f"Groq ({config.GROQ_MODEL})"
    if provider == "openai":
        return f"OpenAI ({config.OPENAI_MODEL})"
    return f"Ollama Local ({config.OLLAMA_MODEL})"


def build_crewai_llm(temperature: float = 0.2, max_tokens: int = 380) -> LLM:
    """Create a CrewAI LLM instance based on .env configuration."""
    provider = config.LLM_PROVIDER

    if provider == "gemini":
        if not config.GEMINI_API_KEY:
            raise RuntimeError(
                "LLM_PROVIDER=gemini requires GEMINI_API_KEY in .env"
            )
        os.environ.setdefault("GEMINI_API_KEY", config.GEMINI_API_KEY)
        return LLM(
            model=f"gemini/{config.GEMINI_MODEL}",
            api_key=config.GEMINI_API_KEY,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    if provider == "groq":
        if not config.GROQ_API_KEY:
            raise RuntimeError(
                "LLM_PROVIDER=groq requires GROQ_API_KEY in .env"
            )
        return LLM(
            model=f"groq/{config.GROQ_MODEL}",
            api_key=config.GROQ_API_KEY,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    if provider == "openai":
        if not config.OPENAI_API_KEY:
            raise RuntimeError(
                "LLM_PROVIDER=openai requires OPENAI_API_KEY in .env"
            )
        return LLM(
            model=f"openai/{config.OPENAI_MODEL}",
            api_key=config.OPENAI_API_KEY,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    # Default: local Ollama via LiteLLM route (ollama/<model>)
    return LLM(
        model=f"ollama/{config.OLLAMA_MODEL}",
        base_url=config.OLLAMA_BASE_URL,
        temperature=temperature,
        max_tokens=max_tokens,
    )
