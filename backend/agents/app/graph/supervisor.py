"""
LangGraph Supervisor & Encounter Graph Composition.

Implements Section 5 & Section 6 of the multi-agent specification:
  - `build_drgodly_agent_graph(checkpointer)`: Linear encounter graph with
    `interrupt_before=["fhir_commit"]` (HITL safety gate before atomic FHIR writes).
  - `build_phased_drgodly_graph(checkpointer)`: Phase-gated variant pausing at
    each consultation boundary (`cds_deep_agent`, `ambient_soap`, `fhir_commit`)
    so the Next.js UI & WebRTC call can step through Phases 1 -> 2 -> 3 -> 4
    with durable SQLite/MemorySaver checkpoint state.
"""

from __future__ import annotations

import os
import sqlite3
from typing import Optional

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from app.agents.ambient_soap import ambient_soap_node
from app.agents.cds_deep_agent import cds_deep_agent_node
from app.agents.fhir_commit import fhir_commit_node
from app.agents.intake_ocr import intake_ocr_node
from app.agents.safety_sentinel import safety_sentinel_node
from app.core.config import settings
from app.state.encounter import ClinicalEncounterState

try:
    from langgraph.checkpoint.sqlite import SqliteSaver  # type: ignore
except Exception:  # pragma: no cover
    SqliteSaver = None


def create_checkpointer(db_path: Optional[str] = None):
    """Use SQLite persistent checkpointer when available, falling back to MemorySaver."""
    target_path = db_path or settings.AGENTS_DB_PATH
    if SqliteSaver is not None:
        os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
        conn = sqlite3.connect(target_path, check_same_thread=False)
        return SqliteSaver(conn)
    return MemorySaver()


def _create_base_builder() -> StateGraph:
    builder = StateGraph(ClinicalEncounterState)
    builder.add_node("intake_ocr", intake_ocr_node)
    builder.add_node("cds_deep_agent", cds_deep_agent_node)
    builder.add_node("ambient_soap", ambient_soap_node)
    builder.add_node("safety_sentinel", safety_sentinel_node)
    builder.add_node("fhir_commit", fhir_commit_node)

    builder.set_entry_point("intake_ocr")
    builder.add_edge("intake_ocr", "cds_deep_agent")
    builder.add_edge("cds_deep_agent", "ambient_soap")
    builder.add_edge("ambient_soap", "safety_sentinel")
    builder.add_edge("safety_sentinel", "fhir_commit")
    builder.add_edge("fhir_commit", END)
    return builder


def build_drgodly_agent_graph(checkpointer=None):
    """Compile full encounter graph with HITL interruption before atomic FHIR commit."""
    cp = checkpointer or MemorySaver()
    return _create_base_builder().compile(
        checkpointer=cp,
        interrupt_before=["fhir_commit"],
    )


def build_phased_drgodly_graph(checkpointer=None):
    """Compile phase-steppable encounter graph across Pre, Intra, Post & Commit stages."""
    cp = checkpointer or create_checkpointer()
    return _create_base_builder().compile(
        checkpointer=cp,
        interrupt_before=["cds_deep_agent", "ambient_soap", "fhir_commit"],
    )


shared_checkpointer = create_checkpointer()
drgodly_graph = build_drgodly_agent_graph(checkpointer=MemorySaver())
phased_drgodly_graph = build_phased_drgodly_graph(checkpointer=shared_checkpointer)
