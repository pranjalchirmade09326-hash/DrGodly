"""
Encounter Supervisor Graph, e-Rx Verification, Companion & Observability Routes.

Exposes the 4-phase HITL LangGraph workflow (`start -> cds -> finalize -> approve`),
tamper-evident SHA-256 QR verification (`/api/verify-rx/{qr_hash}`), the
Longitudinal Patient Companion (`/api/companion/chat`), and LangFuse/SQLite
observability assertion endpoints (`/api/observability/*`).
"""

from __future__ import annotations

import uuid
from typing import Any, Dict

from fastapi import APIRouter, HTTPException

from app.agents.patient_companion import record_companion_interaction, run_patient_companion
from app.agents.safety_sentinel import lookup_rx_verification
from app.core.observability import observability
from app.graph.supervisor import phased_drgodly_graph
from app.state.encounter import (
    ApproveEncounterRequest,
    CdsUpdateRequest,
    CompanionChatRequest,
    FinalizeEncounterRequest,
    StartEncounterRequest,
)

router = APIRouter(tags=["Encounter Orchestrator"])


@router.post("/api/encounter/start")
async def start_encounter(req: StartEncounterRequest) -> Dict[str, Any]:
    """Phase 1: Pre-Consultation Intake & Multi-Modal OCR -> SBAR Briefing."""
    encounter_id = req.encounter_id or f"enc-{uuid.uuid4().hex[:8]}"
    trace_id = f"tr-drgodly-{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": encounter_id}}

    msgs = list(req.intake_messages)
    if req.symptoms and not msgs:
        msgs = [{"role": "user", "content": f"Symptoms reported: {', '.join(req.symptoms)}"}]
    if req.ocr_text:
        msgs.append({"role": "user", "content": f"[OCR Uploaded Report]: {req.ocr_text}"})

    initial_state = {
        "encounter_id": encounter_id,
        "patient_id": req.patient_id,
        "practitioner_id": req.practitioner_id,
        "patient_language": req.patient_language,
        "org_id": req.org_id,
        "user_id": req.user_id or req.patient_id,
        "intake_messages": msgs,
        "pain_score": req.pain_score,
        "body_region": req.body_region,
        "staging_record_id": req.staging_record_id,
        "transcript": [],
        "clinician_scratchpad": "",
        "safety_alerts": [],
        "fhir_committed": False,
        "trace_id": trace_id,
    }

    result = phased_drgodly_graph.invoke(initial_state, config)
    snapshot = phased_drgodly_graph.get_state(config)
    return {
        "thread_id": encounter_id,
        "encounter_id": encounter_id,
        "trace_id": trace_id,
        "next_nodes": list(snapshot.next),
        "approval_status": result.get("approval_status"),
        "pre_visit_brief": result.get("pre_visit_brief"),
    }


@router.post("/api/encounter/{thread_id}/cds")
async def run_encounter_cds(thread_id: str, req: CdsUpdateRequest) -> Dict[str, Any]:
    """Phase 2: Intra-Consultation CDS DeepAgent with FastMCP tool execution."""
    config = {"configurable": {"thread_id": thread_id}}
    snapshot = phased_drgodly_graph.get_state(config)
    if not snapshot.values:
        raise HTTPException(status_code=404, detail=f"Encounter thread '{thread_id}' not found")

    existing_transcript = list(snapshot.values.get("transcript", []))
    merged_transcript = existing_transcript + list(req.transcript)
    merged_scratchpad = req.clinician_scratchpad or snapshot.values.get("clinician_scratchpad", "")

    # If CDS already ran in this session, rewind before `cds_deep_agent` to refresh live CDS
    update_payload = {
        "transcript": merged_transcript,
        "clinician_scratchpad": merged_scratchpad,
    }
    if "cds_deep_agent" in snapshot.next:
        phased_drgodly_graph.update_state(config, update_payload)
    else:
        phased_drgodly_graph.update_state(config, update_payload, as_node="intake_ocr")

    result = phased_drgodly_graph.invoke(None, config)
    after = phased_drgodly_graph.get_state(config)
    return {
        "thread_id": thread_id,
        "next_nodes": list(after.next),
        "risk_assessment": result.get("risk_assessment"),
        "differential_diagnoses": result.get("differential_diagnoses"),
        "guideline_actions": result.get("guideline_actions"),
        "cds_tool_calls": result.get("cds_tool_calls"),
        "safety_alerts": result.get("safety_alerts"),
    }


@router.post("/api/encounter/{thread_id}/finalize")
async def finalize_encounter(thread_id: str, req: FinalizeEncounterRequest) -> Dict[str, Any]:
    """
    Phase 3: Post-Consultation Ambient SOAP & e-Rx Safety Sentinel.
    Pauses at HITL interrupt (`interrupt_before=["fhir_commit"]`) with
    `approval_status = "PENDING_PHYSICIAN_APPROVAL"`.
    """
    config = {"configurable": {"thread_id": thread_id}}
    snapshot = phased_drgodly_graph.get_state(config)
    if not snapshot.values:
        raise HTTPException(status_code=404, detail=f"Encounter thread '{thread_id}' not found")

    patch: Dict[str, Any] = {}
    if req.transcript is not None:
        patch["transcript"] = list(snapshot.values.get("transcript", [])) + list(req.transcript)
    if req.clinician_scratchpad is not None:
        patch["clinician_scratchpad"] = req.clinician_scratchpad
    if req.prescribed_medications is not None:
        patch["e_prescription"] = {"medications": req.prescribed_medications}

    if patch:
        phased_drgodly_graph.update_state(config, patch)

    # Step through any remaining interrupt gates until `fhir_commit`
    while True:
        cur = phased_drgodly_graph.get_state(config)
        if not cur.next or "fhir_commit" in cur.next:
            break
        phased_drgodly_graph.invoke(None, config)

    final_snap = phased_drgodly_graph.get_state(config)
    vals = final_snap.values
    return {
        "thread_id": thread_id,
        "next_nodes": list(final_snap.next),
        "approval_status": vals.get("approval_status"),
        "fhir_committed": vals.get("fhir_committed", False),
        "soap_note": vals.get("soap_note"),
        "e_prescription": vals.get("e_prescription"),
        "safety_alerts": vals.get("safety_alerts"),
    }


@router.post("/api/encounter/{thread_id}/approve")
async def approve_encounter(thread_id: str, req: ApproveEncounterRequest) -> Dict[str, Any]:
    """Phase 4: Resume HITL interrupt on physician approval -> Atomic FHIR Commit + Mem0 Sync."""
    config = {"configurable": {"thread_id": thread_id}}
    snapshot = phased_drgodly_graph.get_state(config)
    if not snapshot.values:
        raise HTTPException(status_code=404, detail=f"Encounter thread '{thread_id}' not found")

    if not req.approved:
        phased_drgodly_graph.update_state(
            config,
            {
                "approval_status": "REJECTED_BY_PHYSICIAN",
                "physician_justification": req.physician_justification,
            },
        )
        cur = phased_drgodly_graph.get_state(config)
        return {
            "thread_id": thread_id,
            "approval_status": "REJECTED_BY_PHYSICIAN",
            "fhir_committed": False,
            "next_nodes": list(cur.next),
        }

    edits: Dict[str, Any] = {}
    if req.soap_note_edits:
        merged_soap = {**(snapshot.values.get("soap_note") or {}), **req.soap_note_edits}
        edits["soap_note"] = merged_soap
    if req.e_prescription_edits:
        merged_rx = {**(snapshot.values.get("e_prescription") or {}), **req.e_prescription_edits}
        edits["e_prescription"] = merged_rx
    if req.physician_justification:
        edits["physician_justification"] = req.physician_justification

    if edits:
        phased_drgodly_graph.update_state(config, edits)

    result = phased_drgodly_graph.invoke(None, config)
    after = phased_drgodly_graph.get_state(config)
    return {
        "thread_id": thread_id,
        "next_nodes": list(after.next),
        "approval_status": result.get("approval_status"),
        "fhir_committed": result.get("fhir_committed"),
        "committed_resources": result.get("committed_resources"),
        "soap_note": result.get("soap_note"),
        "e_prescription": result.get("e_prescription"),
    }


@router.get("/api/encounter/{thread_id}/state")
async def get_encounter_state(thread_id: str) -> Dict[str, Any]:
    """Return current LangGraph checkpoint state for debugging or UI hydration."""
    config = {"configurable": {"thread_id": thread_id}}
    snapshot = phased_drgodly_graph.get_state(config)
    if not snapshot.values:
        raise HTTPException(status_code=404, detail=f"Encounter thread '{thread_id}' not found")
    return {
        "thread_id": thread_id,
        "next_nodes": list(snapshot.next),
        "state": snapshot.values,
    }


@router.get("/api/verify-rx/{qr_hash}")
async def verify_rx_qr(qr_hash: str) -> Dict[str, Any]:
    """Tamper-evident e-Prescription SHA-256 QR verification endpoint."""
    record = lookup_rx_verification(qr_hash)
    if not record:
        raise HTTPException(status_code=404, detail="e-Prescription cryptographic hash not found")
    return record


@router.post("/api/companion/chat")
async def patient_companion_chat(req: CompanionChatRequest) -> Dict[str, Any]:
    """Longitudinal Care & Patient Companion Agent (FastMCP + generic savings + adherence)."""
    result = await run_patient_companion(
        patient_id=req.patient_id,
        message=req.message,
        medications_to_compare=req.medications_to_compare,
        care_tasks=req.care_tasks,
    )
    record_companion_interaction(req.patient_id, f"Patient query: {req.message[:120]}")
    return result


@router.get("/api/observability/metrics")
async def get_observability_metrics(encounter_id: str | None = None) -> Dict[str, Any]:
    """Return LangFuse-aligned trace spans and quality metrics."""
    return observability.get_metrics_summary(encounter_id=encounter_id)


@router.get("/api/observability/assertions")
async def get_observability_assertions() -> Dict[str, Any]:
    """Execute SQL assertion queries for red-flag latency (<500ms) and hallucination scores."""
    return observability.run_safety_assertions()
