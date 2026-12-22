"""
Agent 6 — Longitudinal Care & Patient Companion Agent (Gemini 2.5 Flash + FastMCP).

Provides natural-language EMR querying via `fhir-mcp` (:8002/mcp) and
`fhir-server`, daily care checklist adherence guidance, and generic vs. branded
pharmacy cost-saving evaluations.
"""

from __future__ import annotations

from typing import Any, Dict, List

from langchain_core.messages import SystemMessage

from app.agents.llm import get_llm_flash
from app.core.memory import mem0_client
from app.core.observability import observe
from app.tools.fhir_mcp_client import (
    call_fhir_mcp_tool,
    evaluate_generic_savings,
    fetch_fhir_patient_snapshot,
)


async def run_patient_companion(
    patient_id: str,
    message: str,
    medications_to_compare: List[str] | None = None,
    care_tasks: List[Dict[str, Any]] | None = None,
    auth_token: str | None = None,
) -> Dict[str, Any]:
    """Handle patient-facing longitudinal EMR query, care plan adherence, and pharmacy savings."""
    mem0_client.seed_default_patient_memories_if_empty(patient_id)
    mem_res = mem0_client.search(
        query=message,
        filters={"user_id": patient_id},
        top_k=5,
    )
    memories = [m["memory"] for m in mem_res.get("results", [])]

    fhir_snapshot = await fetch_fhir_patient_snapshot(patient_id)
    numeric_id = "".join(ch for ch in str(patient_id) if ch.isdigit())
    mcp_probe = await call_fhir_mcp_tool(
        "get_patient_by_id" if numeric_id else "list_patients",
        {"patient_id": int(numeric_id)} if numeric_id else {"limit": 1},
        auth_token=auth_token,
    )

    savings = evaluate_generic_savings(medications_to_compare or [])
    tasks = care_tasks or []
    completed = sum(1 for t in tasks if t.get("completed"))

    reply = None
    llm = get_llm_flash()
    if llm is not None:
        prompt = f"""You are the DrGodly Longitudinal Patient Companion Agent.
Patient ID: {patient_id}
Question: {message}
Patient Memories: {memories}
Generic Savings: {savings}
Provide a concise, supportive, medically safe patient response."""
        try:
            resp = llm.invoke([SystemMessage(content=prompt)])
            reply = str(resp.content)
        except Exception:
            reply = None

    if reply is None:
        parts = [f"Based on your longitudinal DrGodly record ({patient_id}):"]
        if memories:
            parts.append("Known profile facts: " + "; ".join(memories[:3]) + ".")
        if savings:
            best = savings[0]
            parts.append(
                f"Pharmacy cost-saving option: switching {best['requested']} to generic {best['generic']} "
                f"saves ~{best['savings_pct']}% (${best['brand_price_usd']} → ${best['generic_price_usd']})."
            )
        if tasks:
            parts.append(f"Daily Care Checklist progress: {completed} of {len(tasks)} targets completed.")
        if not savings and not tasks:
            parts.append(
                f"FHIR records synced ({len(fhir_snapshot['conditions'])} conditions, "
                f"{len(fhir_snapshot['medications'])} prescriptions). Always confirm medication changes with your clinician."
            )
        reply = " ".join(parts)

    return {
        "patient_id": patient_id,
        "reply": reply,
        "memories_used": memories,
        "generic_savings": savings,
        "care_adherence": {"completed": completed, "total": len(tasks)},
        "mcp_gateway": mcp_probe,
    }


@observe(name="patient_companion_sync")
def record_companion_interaction(patient_id: str, summary: str) -> None:
    mem0_client.add(messages=summary, user_id=patient_id, category="adherence")
