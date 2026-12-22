# DrGodly Workspace — Agent Guide

Root instructions for AI coding agents working in `D:\DrGodly\DrGodly`. Follow service-level guides (`backend/fhir-server/AGENTS.md`, `backend/fhir-gql/ARCHITECTURE.md`, `frontend/AGENTS.md`) where present, noting the overrides below.

---

## 1. Folder Ownership & Architectural Boundaries

| Path | Role | Touch Policy |
|---|---|---|
| `frontend/` | Next.js 16 UI, Prisma app DB, BFF `/api/*` proxies, A2UI workflows | **Do NOT modify** unless the task explicitly asks for frontend changes. |
| `backend/fhir-server/` | Core HL7 FHIR R4 FastAPI data plane + terminology + vitals (PostgreSQL + Redis) | Owns ORM models, Alembic migrations, FHIR mappers, OpenAPI schema. No auth logic here. |
| `backend/fhir-gql/` | FastAPI RBAC, JWKS JWT auth, Redis rate-limiting & Strawberry GraphQL proxy | Owns auth/RBAC, business rules, and `FhirClient` proxying. Never connects directly to Postgres. |
| `backend/fhir-mcp/` | FastMCP streamable-HTTP gateway (`/mcp`) generated from `fhir-server` OpenAPI | Read-only (`GET`) tool exposure + JWT forwarding (`AuthForwardingMiddleware`). |
| `backend/fhir-staging/` | Internal staging store for AI-extracted document Observations (`configs/config.yaml`) | Internal service (`org_id`/`user_id` forwarded); no direct promotion into `fhir-server` without explicit review step. |
| `backend/agents/` | Multi-agent clinical orchestration service (LangGraph Supervisor, DeepAgents, Mem0, LangFuse, FastMCP client) | Owns stateful encounter orchestration, BFF `/api/agent/*` routes, and e-Rx verification. Must consume FHIR via `fhir-mcp` / `fhir-server` / `fhir-gql` and never bypass HITL approvals. |

---

## 2. Build, Run & Test Commands

### Standard Port Allocation (Local Dev)
Consistent with `frontend/.env` and service defaults without port collisions:
- `frontend`: `4000`
- `fhir-server`: `8001` (matches `frontend/.env` `FHIR_SERVER_URL` & `fhir-gql` defaults; `8000` in Docker prod)
- `fhir-mcp`: `8002` (`/mcp` streamable-HTTP gateway)
- `fhir-staging`: `8003` (avoids colliding with `fhir-mcp` on `8002`)
- `fhir-gql`: `8005`
- `agents` (LangGraph Multi-Agent Orchestrator): `8018`
- `backend/docker-compose.yml` infra: Postgres on `5436`, Redis on `6381` (or host Postgres `5432`)

### Backend Python Services
Run from each service directory (`backend/<service>/`):

- **Install dependencies**:
  - `uv sync` (or `python -m pip install -e .` / `pip install -r requirements.txt` if `uv` is unavailable)
- **Database migrations** (`fhir-server`, `fhir-staging`):
  - `uv run alembic upgrade head` (or `alembic upgrade head`)
- **Run dev servers**:
  - `fhir-server`: `uv run uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload`
  - `fhir-mcp`: `uv run uvicorn app.main:app --host 0.0.0.0 --port 8002`
  - `fhir-staging`: `uv run uvicorn app.main:app --host 0.0.0.0 --port 8003 --reload`
  - `fhir-gql`: `uv run uvicorn app.main:app --host 0.0.0.0 --port 8005 --reload`
  - `agents`: `uv run uvicorn app.main:app --host 0.0.0.0 --port 8018 --reload`
- **Run tests**:
  - `fhir-server`: `pytest tests/ -v`
  - `fhir-staging`: `pytest tests/ -v`
  - `fhir-mcp`: `pytest tests/ -v`
  - `fhir-gql`: `pytest tests/ -v`
  - `agents`: `pytest tests/ -v`

### Frontend (Only when explicitly in scope — use `pnpm`, NOT `npm`)
Run from `frontend/`:
- Install: `pnpm install`
- Dev / Build: `pnpm dev` / `pnpm build`
- Lint & Typecheck: `pnpm lint` and `pnpm typecheck`

---

## 3. Rules for Multi-Agent Framework Changes (`LangGraph` / `DeepAgents` / `Mem0` / `LangFuse`)

1. **Strict Read/Write Boundaries**:
   - Agents read clinical data via **`fhir-mcp`** (`:8002/mcp`) or `fhir-server`/`fhir-gql` and stage extracted observations via **`fhir-staging`** (`PATCH /api/v1/staging-records/{id}`).
   - Agents must **never** query `fhir-server`'s PostgreSQL database directly.
   - Non-`/mcp` routes on `fhir-mcp` (such as `/health`, `/docs`) must not fail when unauthenticated.
2. **Human-in-the-Loop (HITL) Gating**:
   - Every clinical mutation (`DocumentReference` SOAP commit, `MedicationRequest` e-Rx creation, `Condition` persistence) **must** pause behind LangGraph `interrupt_before=["fhir_commit"]` with `approval_status="PENDING_PHYSICIAN_APPROVAL"`.
   - Graph execution resumes to `fhir_commit` only upon explicit physician approval.
3. **State, Checkpointing & Determinism**:
   - Maintain `ClinicalEncounterState(TypedDict)` (`encounter_id`, `patient_id`, `practitioner_id`, `patient_language`, `pre_visit_brief`, `transcript`, `clinician_scratchpad`, `risk_assessment`, `differential_diagnoses`, `soap_note`, `e_prescription`, `safety_alerts`, `approval_status`, `fhir_committed`).
   - Validate structured LLM outputs (SBAR, CDS, SOAP, e-Rx) via Pydantic schemas and fall back cleanly when offline/unkeyed.
   - Use durable checkpointer persistence (SQLite/Postgres/Redis checkpointer) so HITL pauses survive requests.
4. **Contextual Memory (`Mem0`)**:
   - Isolate long-term memories by `user_id` (`patient_id`) and `practitioner_id`, and session context by `session_id` (`encounter_id`).
   - Query allergies/chronic conditions in Pre-Consultation and e-Rx Safety Sentinel; write confirmed diagnoses only in `fhir_commit` post-approval.
5. **Observability (`LangFuse`)**:
   - Trace all orchestrator, agent, and tool calls with `@observe` and record `clinical_fidelity`, `hallucination_index`, `red_flag_latency_ms`, and `intake_memory_relevance` alongside local SQLite/SQL assertion metrics.
6. **OpenAPI & BFF Compatibility**:
   - Keep `EXPOSED_RESOURCE_TAGS` in `fhir-mcp` aligned with `fhir-server` routers.
   - Preserve the streaming (`X-Session-Id`) and JSON contracts expected by `frontend/src/app/api/*-agent/route.ts`.

---

## 4. Required Verification Checks Before Marking Any Task Complete

1. **Scope check**: `git status` confirms `frontend/` files remain untouched.
2. **Backend tests**: Run `pytest tests/ -v` across all backend services (`fhir-server`, `fhir-staging`, `fhir-mcp`, `fhir-gql`, `agents`) with 0 failures.
3. **Import & Health check**: Every service starts cleanly and returns HTTP 200 on `/health`.
4. **End-to-End Verification**: Execute live HTTP checks verifying:
   - `fhir-server` + `fhir-mcp` tool generation
   - Pre-Consultation `intake_ocr` SBAR + Mem0 retrieval
   - Intra-Consultation `cds_deep_agent` + FastMCP tool execution + red-flag latency
   - Post-Consultation `ambient_soap` + `safety_sentinel` SHA-256 QR generation + HITL pause (`PENDING_PHYSICIAN_APPROVAL`)
   - Physician approval resume -> `fhir_commit` persistence (`DocumentReference` + `MedicationRequest`) + Mem0 update + LangFuse assertion metrics.
