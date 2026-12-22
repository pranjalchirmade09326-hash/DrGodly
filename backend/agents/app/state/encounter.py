"""
ClinicalEncounterState & Structured Clinical Schemas.

Defines the shared LangGraph TypedDict state across all 4 consultation phases
plus Pydantic models used to validate agent inputs/outputs and HTTP payloads.
"""

from typing import Any, Dict, List, Optional, TypedDict
from pydantic import BaseModel, Field


class ClinicalEncounterState(TypedDict, total=False):
    encounter_id: str
    patient_id: str
    practitioner_id: str
    patient_language: str
    org_id: str
    user_id: str
    auth_token: Optional[str]

    # Phase 1: Pre-Consultation
    intake_messages: List[Dict[str, str]]
    pain_score: Optional[int]
    body_region: Optional[str]
    staging_record_id: Optional[int]
    pre_visit_brief: Dict[str, Any]

    # Phase 2: Intra-Consultation
    transcript: List[Dict[str, str]]
    clinician_scratchpad: str
    risk_assessment: Dict[str, Any]
    differential_diagnoses: List[Dict[str, Any]]
    guideline_actions: List[Dict[str, Any]]
    cds_tool_calls: List[Dict[str, Any]]

    # Phase 3: Post-Consultation
    soap_note: Dict[str, Any]
    e_prescription: Dict[str, Any]
    safety_alerts: List[str]
    approval_status: str
    physician_justification: Optional[str]

    # Phase 4: Atomic FHIR Persistence
    fhir_committed: bool
    committed_resources: Dict[str, Any]
    trace_id: str


# ── API Request / Response Schemas ────────────────────────────────────────────


class StartEncounterRequest(BaseModel):
    encounter_id: Optional[str] = None
    patient_id: str
    practitioner_id: str = "prac-30001"
    patient_language: str = "EN"
    org_id: str = "org-default"
    user_id: Optional[str] = None
    pain_score: Optional[int] = Field(default=None, ge=0, le=10)
    body_region: Optional[str] = None
    symptoms: List[str] = Field(default_factory=list)
    intake_messages: List[Dict[str, str]] = Field(default_factory=list)
    ocr_text: Optional[str] = None
    staging_record_id: Optional[int] = None


class CdsUpdateRequest(BaseModel):
    transcript: List[Dict[str, str]] = Field(default_factory=list)
    clinician_scratchpad: str = ""


class FinalizeEncounterRequest(BaseModel):
    transcript: Optional[List[Dict[str, str]]] = None
    clinician_scratchpad: Optional[str] = None
    prescribed_medications: Optional[List[Dict[str, Any]]] = None


class ApproveEncounterRequest(BaseModel):
    approved: bool = True
    soap_note_edits: Optional[Dict[str, Any]] = None
    e_prescription_edits: Optional[Dict[str, Any]] = None
    physician_justification: Optional[str] = None
    staging_record_id: Optional[int] = None


class CompanionChatRequest(BaseModel):
    patient_id: str
    message: str
    medications_to_compare: List[str] = Field(default_factory=list)
    care_tasks: List[Dict[str, Any]] = Field(default_factory=list)
