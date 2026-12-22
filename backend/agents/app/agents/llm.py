"""
LLM Tier Factory (Gemini 2.5 Flash & Gemini 2.5 Pro) with JSON parsing helper.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

from app.core.config import settings

try:
    from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore
except Exception:  # pragma: no cover
    ChatGoogleGenerativeAI = None


def get_llm_flash() -> Optional[Any]:
    if not settings.has_google_api_key or ChatGoogleGenerativeAI is None:
        return None
    return ChatGoogleGenerativeAI(
        model=settings.GEMINI_FLASH_MODEL,
        temperature=0.1,
        google_api_key=settings.GOOGLE_API_KEY,
    )


def get_llm_pro() -> Optional[Any]:
    if not settings.has_google_api_key or ChatGoogleGenerativeAI is None:
        return None
    return ChatGoogleGenerativeAI(
        model=settings.GEMINI_PRO_MODEL,
        temperature=0.2,
        google_api_key=settings.GOOGLE_API_KEY,
    )


def parse_json_response(raw_text: str) -> Optional[Dict[str, Any]]:
    """Safely extract JSON object from model output (handles ```json fences)."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fenced:
        cleaned = fenced.group(1)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None
