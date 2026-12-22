"""
Node 4 — Post-Consultation: e-Prescription & Safety Sentinel DeepAgent.

Evaluates prescribed medications against Mem0 patient allergies and active
medications via `verify_drug_interactions`, emits non-blocking safety alerts
requiring physician justification, computes the SHA-256 cryptographic signature
for tamper-evident QR verification, and sets approval_status to
`PENDING_PHYSICIAN_APPROVAL` ahead of the HITL interrupt.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List

from app.core.config import settings
from app.core.memory import mem0_client
from app.core.observability import observe
from app.state.encounter import ClinicalEncounterState
from app.tools.fhir_mcp_client import verify_drug_interactions


def save_rx_verification_record(
    qr_hash: str,
    encounter_id: str,
    patient_id: str,
    practitioner_id: str,
    e_prescription: Dict[str, Any],
    safety_alerts: List[str],
    approval_status: str,
) -> None:
    """Persist tamper-evident SHA-256 e-Rx verification payload in SQLite."""
    os.makedirs(os.path.dirname(os.path.abspath(settings.AGENTS_DB_PATH)), exist_ok=True)
    with sqlite3.connect(settings.AGENTS_DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rx_verifications (
                qr_hash TEXT PRIMARY KEY,
                encounter_id TEXT NOT NULL,
                patient_id TEXT NOT NULL,
                practitioner_id TEXT NOT NULL,
                medications_json TEXT NOT NULL,
                safety_alerts_json TEXT NOT NULL,
                approval_status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO rx_verifications
            (qr_hash, encounter_id, patient_id, practitioner_id, medications_json, safety_alerts_json, approval_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                qr_hash,
                encounter_id,
                patient_id,
                practitioner_id,
                json.dumps(e_prescription.get("medications", [])),
                json.dumps(safety_alerts),
                approval_status,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()


def lookup_rx_verification(qr_hash: str) -> Dict[str, Any] | None:
    """Retrieve stored e-Rx verification record by SHA-256 hash."""
    if not os.path.exists(settings.AGENTS_DB_PATH):
        return None
    with sqlite3.connect(settings.AGENTS_DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        table_exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='rx_verifications'"
        ).fetchone()
        if not table_exists:
            return None
        row = conn.execute(
            "SELECT * FROM rx_verifications WHERE qr_hash = ?",
            (qr_hash,),
        ).fetchone()
        if not row:
            return None
        return {
            "verified": True,
            "qr_hash": row["qr_hash"],
            "encounter_id": row["encounter_id"],
            "patient_id": row["patient_id"],
            "practitioner_id": row["practitioner_id"],
            "medications": json.loads(row["medications_json"]),
            "safety_alerts": json.loads(row["safety_alerts_json"]),
            "approval_status": row["approval_status"],
            "issued_at": row["created_at"],
        }


@observe(name="eRx_Safety_Sentinel_DeepAgent")
def safety_sentinel_node(state: ClinicalEncounterState) -> Dict[str, Any]:
    """Post-consultation e-Rx safety sentinel verifying drug interactions & generating QR hash."""
    patient_id = state["patient_id"]
    practitioner_id = state.get("practitioner_id", "prac-30001")
    encounter_id = state.get("encounter_id", "enc-default")
    soap_note = state.get("soap_note", {})
    existing_rx = state.get("e_prescription") or {}

    medications = existing_rx.get("medications") or [
        {"name": "Amlodipine", "dosage": "5 mg", "frequency": "OD", "duration": "30 days"},
        {"name": "Sumatriptan", "dosage": "50 mg", "frequency": "PRN", "duration": "10 days"},
    ]

    # Fetch allergies from Mem0 and run tool check
    allergies_mem = mem0_client.search(
        query="allergies",
        filters={"user_id": patient_id},
        top_k=5,
    )
    active_allergies = [m["memory"] for m in allergies_mem.get("results", [])]
    med_names = [str(m.get("name", "")) for m in medications if isinstance(m, dict)]

    interaction_check = verify_drug_interactions.invoke(
        {
            "patient_id": patient_id,
            "medications": med_names,
            "active_allergies": active_allergies,
        }
    )

    # Compute deterministic SHA-256 digital signature hash for tamper-evident QR verification
    rx_payload = f"{patient_id}:{json.dumps(medications, sort_keys=True)}:{json.dumps(soap_note.get('plan', ''))}:{practitioner_id}"
    qr_hash = hashlib.sha256(rx_payload.encode("utf-8")).hexdigest()

    e_prescription = {
        "medications": medications,
        "digital_signature_hash": qr_hash,
        "qr_verification_url": f"{settings.PUBLIC_APP_URL.rstrip('/')}/api/verify-rx/{qr_hash}",
        "local_verification_path": f"/api/verify-rx/{qr_hash}",
    }

    combined_alerts = list(
        dict.fromkeys(list(state.get("safety_alerts", [])) + list(interaction_check.get("alerts", [])))
    )

    save_rx_verification_record(
        qr_hash=qr_hash,
        encounter_id=encounter_id,
        patient_id=patient_id,
        practitioner_id=practitioner_id,
        e_prescription=e_prescription,
        safety_alerts=combined_alerts,
        approval_status="PENDING_PHYSICIAN_APPROVAL",
    )

    return {
        "e_prescription": e_prescription,
        "safety_alerts": combined_alerts,
        "approval_status": "PENDING_PHYSICIAN_APPROVAL",
    }
