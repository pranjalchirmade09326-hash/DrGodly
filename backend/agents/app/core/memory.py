"""
Contextual Memory Layer (Mem0 Strategy).

Implements the 3-tier memory architecture from Section 3 of the spec:
  1. User Memory (user_id=patient_id): verified drug allergies, chronic health
     conditions, preferred language (EN/HI/TA), historical adherence timelines.
  2. Session Memory (session_id=encounter_id): real-time consultation inputs,
     scratchpad notes & audio STT, temporary differential state, live symptom escalation.
  3. Agent Memory (agent_id=practitioner_id): clinician habits, preferred brands,
     default follow-up windows.

Uses Mem0 (`from mem0 import Memory`) when configured with an active LLM/vector
backend, and persists deterministically into a local SQLite hybrid BM25/keyword +
entity-deduplicated store so offline, local dev, and automated tests work cleanly
without leaking cross-patient data.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.config import settings

try:
    from mem0 import Memory as Mem0Memory  # type: ignore
except Exception:  # pragma: no cover
    Mem0Memory = None


def _tokenize(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1}


class ClinicalMemoryStore:
    """Thread-safe layered memory client wrapping Mem0 + SQLite hybrid persistence."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or settings.AGENTS_DB_PATH
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        self._init_db()
        self._mem0 = None
        if settings.has_google_api_key and settings.MEM0_MODE == "mem0" and Mem0Memory is not None:
            try:
                self._mem0 = Mem0Memory()
            except Exception:
                self._mem0 = None

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS clinical_memories (
                    id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL,           -- user | session | agent
                    owner_id TEXT NOT NULL,        -- user_id, session_id, or practitioner_id
                    category TEXT NOT NULL,        -- allergy | condition | adherence | preference | scratchpad | clinical_fact
                    memory TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_mem_scope_owner ON clinical_memories(scope, owner_id)"
            )
            conn.commit()

    def add(
        self,
        messages: List[Dict[str, str]] | str,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        category: str = "clinical_fact",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Store deduplicated clinical memory entries under the appropriate scope."""
        if isinstance(messages, str):
            text_entries = [messages.strip()]
        else:
            text_entries = [
                m.get("content", "").strip()
                for m in messages
                if isinstance(m, dict) and m.get("content", "").strip()
            ]

        if not text_entries:
            return {"results": []}

        if user_id:
            scope, owner_id = "user", str(user_id)
        elif session_id:
            scope, owner_id = "session", str(session_id)
        elif agent_id:
            scope, owner_id = "agent", str(agent_id)
        else:
            raise ValueError("One of user_id, session_id, or agent_id must be provided.")

        if self._mem0 is not None and user_id:
            try:
                self._mem0.add(
                    messages if isinstance(messages, list) else [{"role": "assistant", "content": messages}],
                    user_id=str(user_id),
                    metadata=metadata or {"category": category},
                )
            except Exception:
                pass

        now = datetime.now(timezone.utc).isoformat()
        meta_str = json.dumps(metadata or {})
        inserted: List[Dict[str, Any]] = []

        with self._connect() as conn:
            for content in text_entries:
                # Entity-linking deduplication: avoid duplicate condition/allergy records for same owner
                existing = conn.execute(
                    "SELECT id FROM clinical_memories WHERE scope = ? AND owner_id = ? AND LOWER(memory) = LOWER(?)",
                    (scope, owner_id, content),
                ).fetchone()
                if existing:
                    continue
                mem_id = f"mem-{uuid.uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO clinical_memories (id, scope, owner_id, category, memory, metadata_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (mem_id, scope, owner_id, category, content, meta_str, now),
                )
                inserted.append(
                    {"id": mem_id, "scope": scope, "owner_id": owner_id, "category": category, "memory": content}
                )
            conn.commit()

        return {"results": inserted}

    def search(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        top_k: int = 5,
    ) -> Dict[str, Any]:
        """Hybrid keyword/BM25-style retrieval strictly isolated by scope + owner_id."""
        filters = filters or {}
        if "user_id" in filters and filters["user_id"]:
            scope, owner_id = "user", str(filters["user_id"])
        elif "session_id" in filters and filters["session_id"]:
            scope, owner_id = "session", str(filters["session_id"])
        elif "agent_id" in filters and filters["agent_id"]:
            scope, owner_id = "agent", str(filters["agent_id"])
        else:
            return {"results": []}

        if self._mem0 is not None and scope == "user":
            try:
                res = self._mem0.search(query=query, user_id=owner_id, limit=top_k)
                if isinstance(res, dict) and res.get("results"):
                    return res
            except Exception:
                pass

        q_tokens = _tokenize(query)
        category_filter = filters.get("category")

        with self._connect() as conn:
            if category_filter:
                rows = conn.execute(
                    "SELECT id, scope, owner_id, category, memory, metadata_json, created_at "
                    "FROM clinical_memories WHERE scope = ? AND owner_id = ? AND category = ? ORDER BY created_at DESC",
                    (scope, owner_id, category_filter),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, scope, owner_id, category, memory, metadata_json, created_at "
                    "FROM clinical_memories WHERE scope = ? AND owner_id = ? ORDER BY created_at DESC",
                    (scope, owner_id),
                ).fetchall()

        scored: List[tuple[float, Dict[str, Any]]] = []
        for r in rows:
            mem_text = r["memory"]
            m_tokens = _tokenize(mem_text) | _tokenize(r["category"])
            overlap = len(q_tokens & m_tokens)
            # Hybrid score: token overlap + category match + recency baseline so relevant user facts always surface
            score = (overlap / max(len(q_tokens), 1)) + (0.25 if r["category"] in ("allergy", "condition") else 0.05)
            scored.append(
                (
                    score,
                    {
                        "id": r["id"],
                        "scope": r["scope"],
                        "owner_id": r["owner_id"],
                        "category": r["category"],
                        "memory": mem_text,
                        "metadata": json.loads(r["metadata_json"] or "{}"),
                        "score": round(score, 4),
                        "created_at": r["created_at"],
                    },
                )
            )

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return {"results": [item for _, item in scored[:top_k]]}

    def seed_default_patient_memories_if_empty(self, patient_id: str) -> None:
        """Seed baseline patient allergy/chronic context once for demo/test patients if absent."""
        existing = self.search("allergies chronic conditions", filters={"user_id": patient_id}, top_k=1)
        if existing.get("results"):
            return
        # Only pre-seed well-known demo IDs (louise / 10001 / pat-100328)
        normalized = str(patient_id).lower()
        if normalized in {"pt-louise", "10001", "pat-100328", "patient-10001"}:
            self.add(
                messages=[
                    {"role": "system", "content": "Verified Drug Allergy: Penicillin (Rash / Hypersensitivity)"},
                    {"role": "system", "content": "Chronic Health Condition: Essential Hypertension (Baseline BP 142/88 mmHg)"},
                    {"role": "system", "content": "Preferred Language: EN"},
                ],
                user_id=patient_id,
                category="allergy",
                metadata={"source": "fhir_baseline"},
            )


mem0_client = ClinicalMemoryStore()
