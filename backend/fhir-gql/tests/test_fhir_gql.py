"""Tests for FHIR GraphQL & REST BFF gateway."""

from __future__ import annotations

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


def test_fhir_gql_health_or_docs():
    resp = client.get("/docs")
    assert resp.status_code == 200


def test_api_v1_requires_bearer_token():
    resp = client.get("/api/v1/patients")
    assert resp.status_code == 401
