from __future__ import annotations

from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.core.errors import NotFoundError, StaleVersionError, ValidationError
from app.main import app

router = APIRouter()


@router.get("/_test/boom")
async def _boom() -> None:
    raise NotFoundError("Widget not found", details={"widget_id": "abc"})


@router.get("/_test/stale")
async def _stale() -> None:
    raise StaleVersionError("Post was modified by someone else")


@router.get("/_test/echo")
async def _echo(count: int) -> dict[str, int]:
    return {"count": count}


app.include_router(router)
client = TestClient(app, raise_server_exceptions=False)


def test_health_returns_ok() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]


def test_request_id_is_echoed_when_supplied() -> None:
    response = client.get("/health", headers={"x-request-id": "trace-42"})
    assert response.headers["x-request-id"] == "trace-42"


def test_request_id_is_generated_when_absent() -> None:
    response = client.get("/health")
    assert len(response.headers["x-request-id"]) == 32


def test_security_headers_present() -> None:
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_app_error_uses_envelope() -> None:
    response = client.get("/_test/boom", headers={"x-request-id": "trace-99"})
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"] == "Widget not found"
    assert error["details"] == {"widget_id": "abc"}
    assert error["request_id"] == "trace-99"


def test_conflict_subclass_keeps_its_own_code() -> None:
    response = client.get("/_test/stale")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "stale_version"


def test_validation_error_envelope_lists_fields() -> None:
    response = client.get("/_test/echo?count=not-a-number")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_failed"
    assert error["details"]["fields"][0]["field"] == "count"


def test_unknown_route_uses_envelope() -> None:
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_error_classes_carry_expected_status_codes() -> None:
    assert ValidationError("x").status_code == 422
    assert NotFoundError("x").status_code == 404
    assert StaleVersionError("x").status_code == 409
