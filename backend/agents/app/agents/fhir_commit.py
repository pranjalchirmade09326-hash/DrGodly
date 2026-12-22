"""
Node 5 — Atomic Persistence: FHIR Database Commit & Mem0 Long-Term Sync.

Executed ONLY after the Human-in-the-Loop interrupt (`interrupt_before=["fhir_commit"]`)
is resumed by explicit physician approval. Persists DocumentReference (SOAP note)
and MedicationRequest (e-Rx) to `fhir-server`, updates QR verification status,
and writes confirmed diagnosis facts back to Mem0 `user_id` memory.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict

from app.agents.safety_sentinel import save_rx_verification_record
from app.core.memory import mem0_client
from app.core.observability import observe
from app.state.encounter import ClinicalEncounterState
from app.tools.fhir_mcp_client import persist_encounter_to_fhir


def _run_async(coro):
    try:
        asyncio.get_running_loop()
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result(timeout=8.0)
    except RuntimeError:
        return asyncio.run(coro)


@observe(name="fhir_atomic_commit")
def fhir_commit_node(state: ClinicalEncounterState) -> Dict[str, Any]:
    """Atomic FHIR database commit executed post human-in-the-loop approval."""
    patient_id = state["patient_id"]
    encounter_id = state.get("encounter_id", "enc-default")
    practitioner_id = state.get("practitioner_id", "prac-30001")
    org_id = state.get("org_id", "org-default")
    user_id = state.get("user_id", patient_id)
    soap_note = state.get("soap_note", {})
    e_prescription = state.get("e_prescription", {})

    # 1. Persist DocumentReference & MedicationRequest to fhir-server
    committed = _run_async(
        persist_encounter_to_fhir(
            patient_id=patient_id,
            practitioner_id=practitioner_id,
            org_id=org_id,
            user_id=user_id,
            encounter_id=encounter_id,
            soap_note=soap_note,
            e_prescription=e_prescription,
        )
    )

    # 2. Update QR verification status to COMMITTED_TO_FHIR
    qr_hash = e_prescription.get("digital_signature_hash")
    if qr_hash:
        save_rx_verification_record(
            qr_hash=qr_hash,
            encounter_id=encounter_id,
            patient_id=patient_id,
            practitioner_id=practitioner_id,
            e_prescription=e_prescription,
            safety_alerts=state.get("safety_alerts", []),
            approval_status="COMMITTED_TO_FHIR",
        )

    # 3. Commit finalized SOAP diagnosis back to Mem0 patient long-term memory
    assessment_summary = soap_note.get("assessment", "Clinical evaluation completed.")
    mem0_client.add(
        messages=[
            {
                "role": "assistant",
                "content": f"Encounter {encounter_id} Diagnosis: {assessment_summary}",
            }
        ],
        user_id=patient_id,
        category="condition",
        metadata={"encounter_id": encounter_id, "practitioner_id": practitioner_id},
    )

    return {
        "fhir_committed": True,
        "approval_status": "COMMITTED_TO_FHIR",
        "committed_resources": committed,
    }
