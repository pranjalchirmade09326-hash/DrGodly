"""Comprehensive unit & API tests for DrGodly Multi-Agent Orchestrator (:8018)."""

from __future__ import annotations

import json
import os
import tempfile

# Point SQLite DB paths to a clean temporary file before importing app modules
_TMP_DIR = tempfile.mkdtemp(prefix="drgodly_agents_test_")
os.environ["AGENTS_DB_PATH"] = os.path.join(_TMP_DIR, "test_agents.db")
os.environ["MEM0_DB_PATH"] = os.path.join(_TMP_DIR, "test_mem0.db")
os.environ["ENVIRONMENT"] = "development"

from fastapi.testclient import TestClient  # noqa: E402
from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

from app.core.memory import mem0_client  # noqa: E402
from app.graph.supervisor import build_drgodly_agent_graph  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def test_health_endpoint():
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "drgodly-agents"


def test_blueprint_graph_hitl_interrupt_and_resume():
    """Verify full blueprint graph halts before `fhir_commit` and commits after resume."""
    graph = build_drgodly_agent_graph(checkpointer=MemorySaver())
    thread_id = "test-blueprint-001"
    config = {"configurable": {"thread_id": thread_id}}

    initial_state = {
        "encounter_id": thread_id,
        "patient_id": "pt-blueprint-1",
        "practitioner_id": "prac-30001",
        "intake_messages": [
            {"role": "user", "content": "I have no chronic illnesses, just a throbbing morning headache."}
        ],
        "pain_score": 6,
        "body_region": "head",
        "transcript": [
            {"speaker": "patient", "text": "My home BP was 142/88 this morning with chest pain."}
        ],
        "clinician_scratchpad": "Evaluate hypertension & ACS rule-out.",
        "e_prescription": {
            "medications": [
                {"name": "Lisinopril", "dosage": "10 mg", "frequency": "OD", "duration": "30 days"}
            ]
        },
        "trace_id": "tr-bp-001",
    }

    # Add penicillin/ACE allergy to test discrepancy + safety alert
    mem0_client.add(
        "Patient allergy: Penicillin (Anaphylaxis); Chronic Condition: Essential Hypertension",
        user_id="pt-blueprint-1",
        category="condition",
    )

    paused = graph.invoke(initial_state, config)
    snap = graph.get_state(config)
    assert list(snap.next) == ["fhir_commit"]
    assert paused["approval_status"] == "PENDING_PHYSICIAN_APPROVAL"
    assert paused.get("fhir_committed", False) is False
    assert paused["pre_visit_brief"]["discrepancies"]
    assert any("RED_FLAG" in a for a in paused["safety_alerts"])
    qr_hash = paused["e_prescription"]["digital_signature_hash"]
    assert len(qr_hash) == 64

    # Resume after physician HITL approval
    committed = graph.invoke(None, config)
    after = graph.get_state(config)
    assert list(after.next) == []
    assert committed["fhir_committed"] is True
    assert committed["approval_status"] == "COMMITTED_TO_FHIR"

    # QR hash should now reflect COMMITTED_TO_FHIR
    verify_resp = client.get(f"/api/verify-rx/{qr_hash}")
    assert verify_resp.status_code == 200
    assert verify_resp.json()["verified"] is True
    assert verify_resp.json()["approval_status"] == "COMMITTED_TO_FHIR"


def test_phased_4_step_api_workflow_and_rejection():
    """Verify /start -> /cds -> /finalize -> /approve (and rejection guard)."""
    start_resp = client.post(
        "/api/encounter/start",
        json={
            "patient_id": "pt-louise",
            "practitioner_id": "prac-30001",
            "pain_score": 5,
            "body_region": "head",
            "symptoms": ["Morning headache", "Elevated BP"],
        },
    )
    assert start_resp.status_code == 200
    start_data = start_resp.json()
    thread_id = start_data["thread_id"]
    assert start_data["next_nodes"] == ["cds_deep_agent"]
    assert start_data["pre_visit_brief"]["pain_score"] == 5

    cds_resp = client.post(
        f"/api/encounter/{thread_id}/cds",
        json={
            "transcript": [
                {"speaker": "patient", "text": "Sometimes I feel dizzy on standing up."}
            ],
            "clinician_scratchpad": "Rule out orthostatic hypotension",
        },
    )
    assert cds_resp.status_code == 200
    cds_data = cds_resp.json()
    assert cds_data["next_nodes"] == ["ambient_soap"]
    assert len(cds_data["differential_diagnoses"]) >= 1
    assert cds_data["cds_tool_calls"][0]["tool"] == "fhir_mcp_search_guidelines"

    fin_resp = client.post(
        f"/api/encounter/{thread_id}/finalize",
        json={
            "prescribed_medications": [
                {"name": "Amoxicillin", "dosage": "500 mg", "frequency": "TID", "duration": "7 days"},
                {"name": "Amlodipine", "dosage": "5 mg", "frequency": "OD", "duration": "30 days"},
            ]
        },
    )
    assert fin_resp.status_code == 200
    fin_data = fin_resp.json()
    assert fin_data["next_nodes"] == ["fhir_commit"]
    assert fin_data["approval_status"] == "PENDING_PHYSICIAN_APPROVAL"
    assert fin_data["fhir_committed"] is False
    # Amoxicillin triggers penicillin allergy alert
    assert any("Penicillin" in alert or "CRITICAL" in alert for alert in fin_data["safety_alerts"])

    # Test physician approval commits cleanly
    app_resp = client.post(
        f"/api/encounter/{thread_id}/approve",
        json={"approved": True, "physician_justification": "Switched to Azithromycin prior to dispense"},
    )
    assert app_resp.status_code == 200
    app_data = app_resp.json()
    assert app_data["next_nodes"] == []
    assert app_data["fhir_committed"] is True
    assert app_data["approval_status"] == "COMMITTED_TO_FHIR"

    # Also test rejection workflow on a fresh encounter
    rej_start = client.post("/api/encounter/start", json={"patient_id": "pt-reject-test"})
    rej_id = rej_start.json()["thread_id"]
    client.post(f"/api/encounter/{rej_id}/finalize", json={})
    rej_resp = client.post(
        f"/api/encounter/{rej_id}/approve",
        json={"approved": False, "physician_justification": "Needs repeat vitals first"},
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["approval_status"] == "REJECTED_BY_PHYSICIAN"
    assert rej_resp.json()["fhir_committed"] is False


def test_patient_companion_and_observability_assertions():
    chat_resp = client.post(
        "/api/companion/chat",
        json={
            "patient_id": "pt-louise",
            "message": "Can I switch Norvasc to a cheaper generic?",
            "medications_to_compare": ["Norvasc", "Imitrex"],
            "care_tasks": [{"id": 1, "completed": True}, {"id": 2, "completed": False}],
        },
    )
    assert chat_resp.status_code == 200
    body = chat_resp.json()
    assert len(body["generic_savings"]) == 2
    assert body["care_adherence"] == {"completed": 1, "total": 2}
    assert "Amlodipine" in body["reply"]

    assertions_resp = client.get("/api/observability/assertions")
    assert assertions_resp.status_code == 200
    adata = assertions_resp.json()
    assert adata["total_spans"] >= 1
    assert adata["sla_red_flag_latency_ms_pass"] is True


def test_nextjs_bff_compat_routes():
    # Streaming NDJSON routes
    for path, payload in [
        ("/api/agent/intake", {"message": "I have chest tightness"}),
        ("/api/agent/consult", {"message": "Explain my meds"}),
        ("/api/agent/mcpagent", {"query": "Show my blood pressure trend and Norvasc cost"}),
        ("/api/agent/document", {"file_id": "lab-101", "message": "Summarize lipid panel"}),
    ]:
        resp = client.post(path, json=payload)
        assert resp.status_code == 200, path
        assert "X-Session-Id" in resp.headers
        lines = [json.loads(line) for line in resp.text.strip().splitlines() if line.strip()]
        assert any(l["type"] == "text_delta" for l in lines)
        assert lines[-1]["type"] == "agent_end"

    # Multipart PDF chat route
    pdf_resp = client.post(
        "/api/agent/pdf-chat",
        data={"message": "Extract glucose value"},
        files={"file": ("report.pdf", b"%PDF-1.4 dummy lab report", "application/pdf")},
    )
    assert pdf_resp.status_code == 200
    assert "text_delta" in pdf_resp.text

    # Structured JSON routes
    doc_q = client.post("/api/agent/doctoragent", json={"conversation": ["Patient has severe morning headache"]})
    assert doc_q.status_code == 200
    assert len(doc_q.json()["questions"]) >= 2

    assess = client.post("/api/agent/assessment", json={"conversation": ["BP 142/88, headache"]})
    assert assess.status_code == 200
    assert "differential_diagnosis" in assess.json()

    soap = client.post("/api/agent/consultation-workflow", json={"conversation": ["DOCTOR: Take Amlodipine 5mg"]})
    assert soap.status_code == 200
    assert "icd10_codes" in soap.json()

    ext = client.post("/api/agent/clinical-extraction", json={"soap": soap.json()})
    assert ext.status_code == 200
    assert len(ext.json()["medicationRequests"]) >= 1
