# DrGodly Multi-Agent Orchestration Service (`backend/agents`)

Stateful, deterministic, observable clinical multi-agent orchestration engine built with **LangGraph**, **DeepAgent reasoning loops**, **Mem0** layered memory, **LangFuse** observability, and **FastMCP** (`:8002/mcp`) tool integration.

## Endpoints

### Encounter Supervisor Graph (`interrupt_before=["fhir_commit"]`)
- `POST /api/encounter/start` — Phase 1: Pre-Consultation `intake_ocr_node` (Mem0 + FHIR + `fhir-staging` -> SBAR brief)
- `POST /api/encounter/{thread_id}/cds` — Phase 2: Intra-Consultation `cds_deep_agent_node` (FastMCP guideline tools + risk meter + differentials + red-flag latency)
- `POST /api/encounter/{thread_id}/finalize` — Phase 3: Post-Consultation `ambient_soap_node` + `safety_sentinel_node` (terminology check + Mem0 allergies + SHA-256 QR e-Rx -> HITL pause `PENDING_PHYSICIAN_APPROVAL`)
- `POST /api/encounter/{thread_id}/approve` — Phase 4: Resumes `fhir_commit_node` (persists `DocumentReference` & `MedicationRequest` to `fhir-server` + commits diagnosis to Mem0 + logs LangFuse encounter metrics)
- `GET /api/encounter/{thread_id}/state` — Inspect persisted checkpoint state
- `GET /api/verify-rx/{qr_hash}` — Tamper-evident e-Prescription SHA-256 QR verification
- `POST /api/companion/chat` — Longitudinal Care & Patient Companion Agent (FastMCP query + care adherence + generic vs. branded cost evaluation)
- `GET /api/observability/metrics` & `GET /api/observability/assertions` — LangFuse-aligned SQL telemetry & red-flag latency assertions

### Next.js BFF Proxy Compatibility (`/api/agent/*` on `:8018`)
- `POST /api/agent/intake` (streaming text + `X-Session-Id`)
- `POST /api/agent/consult` (streaming text + `X-Session-Id`)
- `POST /api/agent/assessment` (JSON clinical report)
- `POST /api/agent/consultation-workflow` (SOAP JSON report)
- `POST /api/agent/mcpagent` (streaming FastMCP natural language EMR query)
- `POST /api/agent/doctoragent` (`{ questions: string[] }`)
- `POST /api/agent/clinical-extraction` (`{ conditions, observations, medicationRequests, serviceRequests }`)
- `POST /api/agent/document` & `POST /api/agent/pdf-chat`
- `WS /ws/audio`, `WS /ws/consultaudio`, `WS /ws/diarize`
