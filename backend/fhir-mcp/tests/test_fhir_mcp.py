"""Tests for FHIR MCP Gateway health, tag allowlist, and auth middleware."""

from __future__ import annotations

import os

os.environ["ENVIRONMENT"] = "development"
os.environ["SKIP_AUTH_IN_DEV"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import EXPOSED_RESOURCE_TAGS, app, route_maps  # noqa: E402

client = TestClient(app)


def test_health_endpoint_unauthenticated():
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "Patients" in data["exposed_tags"]
    assert "AllergyIntolerances" in data["exposed_tags"]
    assert "Vitals" in data["exposed_tags"]
    assert len(EXPOSED_RESOURCE_TAGS) >= 30


def test_mcp_requires_bearer_token_when_skip_auth_disabled():
    resp = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert resp.status_code == 401
    assert "Authorization" in resp.text


def test_route_maps_restrict_to_get_and_exclude_mutations():
    assert route_maps[-1].mcp_type.name == "EXCLUDE"
    get_maps = route_maps[:-1]
    assert len(get_maps) == len(EXPOSED_RESOURCE_TAGS)
    for rm in get_maps:
        assert rm.methods == ["GET"]
