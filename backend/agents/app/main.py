"""
DrGodly Multi-Agent Clinical Orchestrator — FastAPI Entrypoint (:8018).
"""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.routers.bff_compat import router as bff_router
from app.routers.encounter import router as encounter_router

app = FastAPI(
    title="DrGodly Multi-Agent Clinical Orchestrator",
    version="1.0.0",
    description=(
        "Enterprise LangGraph + DeepAgents + Mem0 + LangFuse + FastMCP clinical "
        "orchestration service implementing Pre-, Intra-, and Post-Consultation "
        "workflows with Human-in-the-Loop (HITL) safety gating."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(encounter_router)
app.include_router(bff_router)


@app.get("/health", tags=["Health"], operation_id="agents_health_check")
async def health_check():
    return {
        "status": "ok",
        "service": "drgodly-agents",
        "port": settings.PORT,
        "fhir_mcp_url": settings.FHIR_MCP_URL,
        "fhir_server_url": settings.FHIR_SERVER_URL,
        "langfuse_enabled": settings.has_langfuse_keys,
        "gemini_configured": settings.has_google_api_key,
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=settings.PORT)
