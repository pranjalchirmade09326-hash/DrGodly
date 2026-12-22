"""
Telemetry & Observability Layer (LangFuse Integration + SQL Assertion Store).

Implements Section 4 & Recommended Step 2 of the specification:
  - `@observe(name=...)` decorator capturing nested trace spans, latencies, and status.
  - `score_current_trace(...)` logging `clinical_fidelity`, `hallucination_index`,
    `red_flag_latency_ms`, `intake_memory_relevance`, and token metrics.
  - Persists every span and clinical quality score in SQLite (`langfuse_traces`,
    `langfuse_spans`, `langfuse_scores`) so dashboards and SQL assertion queries
    can audit safety alerts and red-flag latencies (< 500ms target) even without
    external LangFuse cloud credentials.
"""

from __future__ import annotations

import functools
import json
import os
import sqlite3
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from app.core.config import settings

try:
    from langfuse import Langfuse  # type: ignore
    from langfuse.decorators import langfuse_context as _lf_ctx, observe as _lf_observe  # type: ignore
except Exception:  # pragma: no cover
    Langfuse = None
    _lf_ctx = None
    _lf_observe = None

_current_trace_id: ContextVar[Optional[str]] = ContextVar("drgodly_trace_id", default=None)
_current_encounter_id: ContextVar[Optional[str]] = ContextVar("drgodly_encounter_id", default=None)


class ObservabilityStore:
    """SQLite-backed LangFuse trace/span/score recorder + optional Cloud LangFuse forwarder."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or settings.AGENTS_DB_PATH
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        self._init_db()
        self.langfuse = None
        if settings.has_langfuse_keys and Langfuse is not None:
            try:
                self.langfuse = Langfuse(
                    public_key=settings.LANGFUSE_PUBLIC_KEY,
                    secret_key=settings.LANGFUSE_SECRET_KEY,
                    host=settings.LANGFUSE_HOST,
                )
            except Exception:
                self.langfuse = None

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS langfuse_traces (
                    trace_id TEXT PRIMARY KEY,
                    encounter_id TEXT,
                    patient_id TEXT,
                    practitioner_id TEXT,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'OK',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS langfuse_spans (
                    span_id TEXT PRIMARY KEY,
                    trace_id TEXT NOT NULL,
                    encounter_id TEXT,
                    name TEXT NOT NULL,
                    duration_ms REAL NOT NULL,
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'OK',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS langfuse_scores (
                    score_id TEXT PRIMARY KEY,
                    trace_id TEXT NOT NULL,
                    encounter_id TEXT,
                    name TEXT NOT NULL,
                    value REAL NOT NULL,
                    comment TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def ensure_trace(
        self,
        trace_id: str,
        encounter_id: str = "",
        patient_id: str = "",
        practitioner_id: str = "",
        name: str = "Supervisor_Orchestrator",
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO langfuse_traces (trace_id, encounter_id, patient_id, practitioner_id, name, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (trace_id, encounter_id, patient_id, practitioner_id, name, now),
            )
            conn.commit()

    def record_span(
        self,
        trace_id: str,
        name: str,
        duration_ms: float,
        encounter_id: str = "",
        tokens_used: int = 0,
        status: str = "OK",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        span_id = f"sp-{uuid.uuid4().hex[:12]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO langfuse_spans (span_id, trace_id, encounter_id, name, duration_ms, tokens_used, status, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (span_id, trace_id, encounter_id, name, round(duration_ms, 2), tokens_used, status, json.dumps(metadata or {}), now),
            )
            conn.commit()

    def score_current_trace(self, name: str, value: float, comment: str = "") -> None:
        trace_id = _current_trace_id.get() or f"tr-drgodly-{uuid.uuid4().hex[:8]}"
        encounter_id = _current_encounter_id.get() or ""
        self.ensure_trace(trace_id, encounter_id=encounter_id)

        if self.langfuse is not None and _lf_ctx is not None:
            try:
                _lf_ctx.score_current_trace(name=name, value=value, comment=comment)
            except Exception:
                pass

        now = datetime.now(timezone.utc).isoformat()
        score_id = f"sc-{uuid.uuid4().hex[:12]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO langfuse_scores (score_id, trace_id, encounter_id, name, value, comment, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (score_id, trace_id, encounter_id, name, float(value), comment, now),
            )
            conn.commit()

    def get_metrics_summary(self, encounter_id: Optional[str] = None) -> Dict[str, Any]:
        with self._connect() as conn:
            where = "WHERE encounter_id = ?" if encounter_id else ""
            params = (encounter_id,) if encounter_id else ()

            traces = [dict(r) for r in conn.execute(f"SELECT * FROM langfuse_traces {where} ORDER BY created_at DESC LIMIT 50", params)]
            spans = [dict(r) for r in conn.execute(f"SELECT * FROM langfuse_spans {where} ORDER BY created_at DESC LIMIT 200", params)]
            scores = [dict(r) for r in conn.execute(f"SELECT * FROM langfuse_scores {where} ORDER BY created_at DESC LIMIT 200", params)]

        return {
            "traces_count": len(traces),
            "spans_count": len(spans),
            "scores_count": len(scores),
            "traces": traces,
            "spans": spans,
            "scores": scores,
        }

    def run_safety_assertions(self) -> Dict[str, Any]:
        """SQL assertion queries validating red-flag latency (<500ms) and hallucination thresholds."""
        with self._connect() as conn:
            red_flag_stats = dict(
                conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_evaluations,
                        COALESCE(MAX(value), 0.0) AS max_red_flag_latency_ms,
                        COALESCE(AVG(value), 0.0) AS avg_red_flag_latency_ms,
                        SUM(CASE WHEN value >= 500.0 THEN 1 ELSE 0 END) AS sla_breaches
                    FROM langfuse_scores
                    WHERE name = 'red_flag_latency_ms'
                    """
                ).fetchone()
            )
            hallucination_stats = dict(
                conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_coding_checks,
                        COALESCE(MAX(value), 0.0) AS max_hallucination_index,
                        COALESCE(AVG(value), 0.0) AS avg_hallucination_index
                    FROM langfuse_scores
                    WHERE name = 'hallucination_index'
                    """
                ).fetchone()
            )
            fidelity_stats = dict(
                conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_fidelity_checks,
                        COALESCE(MIN(value), 1.0) AS min_clinical_fidelity,
                        COALESCE(AVG(value), 1.0) AS avg_clinical_fidelity
                    FROM langfuse_scores
                    WHERE name = 'clinical_fidelity'
                    """
                ).fetchone()
            )
            safety_spans = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT trace_id, encounter_id, name, duration_ms, status, metadata_json, created_at
                    FROM langfuse_spans
                    WHERE name IN ('eRx_Safety_Sentinel_DeepAgent', 'verify_drug_interactions', 'cds_deep_agent')
                    ORDER BY created_at DESC
                    LIMIT 25
                    """
                ).fetchall()
            ]
            total_spans_row = conn.execute("SELECT COUNT(*) AS cnt FROM langfuse_spans").fetchone()
            total_spans = int(total_spans_row["cnt"]) if total_spans_row else 0

        sla_pass = (red_flag_stats.get("sla_breaches") or 0) == 0
        return {
            "total_spans": total_spans,
            "red_flag_latency_sla_ms": 500.0,
            "red_flag_latency": red_flag_stats,
            "hallucination_assertions": hallucination_stats,
            "clinical_fidelity_assertions": fidelity_stats,
            "recent_safety_spans": safety_spans,
            "sla_passing": sla_pass,
            "sla_red_flag_latency_ms_pass": sla_pass,
        }


observability = ObservabilityStore()
langfuse_context = observability


def observe(name: str):
    """Decorator mirroring LangFuse `@observe(name=...)` with SQLite + optional Cloud tracing."""

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            state = args[0] if args and isinstance(args[0], dict) else {}
            enc_id = state.get("encounter_id", _current_encounter_id.get() or "")
            trace_id = state.get("trace_id") or _current_trace_id.get() or f"tr-drgodly-{uuid.uuid4().hex[:8]}"
            observability.ensure_trace(
                trace_id=trace_id,
                encounter_id=enc_id,
                patient_id=str(state.get("patient_id", "")),
                practitioner_id=str(state.get("practitioner_id", "")),
            )
            tok_t = _current_trace_id.set(trace_id)
            tok_e = _current_encounter_id.set(enc_id)
            t0 = time.perf_counter()
            status = "OK"
            try:
                return func(*args, **kwargs)
            except Exception:
                status = "ERROR"
                raise
            finally:
                dur_ms = (time.perf_counter() - t0) * 1000.0
                observability.record_span(
                    trace_id=trace_id,
                    name=name,
                    duration_ms=dur_ms,
                    encounter_id=enc_id,
                    status=status,
                )
                _current_trace_id.reset(tok_t)
                _current_encounter_id.reset(tok_e)

        return sync_wrapper

    return decorator
