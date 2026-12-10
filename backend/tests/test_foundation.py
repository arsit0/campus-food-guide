import logging

import pytest
from fastapi.testclient import TestClient

from app.core.logging_config import SensitiveDataFilter, redact_sensitive_text
from app.core.responses import paginated_response, success_response
from app.main import app


client = TestClient(app)


def test_liveness_returns_ok_and_request_id() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers.get("x-request-id")


def test_not_found_uses_contract_error_envelope() -> None:
    response = client.get("/route-that-does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"]
    assert body["error"]["details"] == {}
    assert body["request_id"] == response.headers["x-request-id"]


def test_success_response_envelope() -> None:
    assert success_response({"id": 7}) == {"data": {"id": 7}}


def test_paginated_response_contract_shape() -> None:
    result = paginated_response(
        [{"id": 1}, {"id": 2}],
        page=1,
        page_size=20,
        total=21,
    )

    assert result == {
        "data": {"items": [{"id": 1}, {"id": 2}]},
        "meta": {
            "page": 1,
            "page_size": 20,
            "total": 21,
            "total_pages": 2,
        },
    }


def test_empty_pagination_has_zero_pages() -> None:
    result = paginated_response([], page=1, page_size=20, total=0)
    assert result["meta"]["total_pages"] == 0


@pytest.mark.parametrize(
    ("page", "page_size", "total"),
    [(0, 20, 0), (1, 0, 0), (1, 101, 0), (1, 20, -1)],
)
def test_invalid_pagination_is_rejected(
    page: int, page_size: int, total: int
) -> None:
    with pytest.raises(ValueError):
        paginated_response([], page=page, page_size=page_size, total=total)


def test_sensitive_assignment_values_are_redacted() -> None:
    message = 'password="hunter2" access_token=abc123 OpenID=wx-secret'
    redacted = redact_sensitive_text(message)

    assert "hunter2" not in redacted
    assert "abc123" not in redacted
    assert "wx-secret" not in redacted
    assert redacted.count("[REDACTED]") == 3


def test_bearer_token_is_redacted() -> None:
    redacted = redact_sensitive_text("Authorization: Bearer eyJhbGciOi.test")
    assert "eyJhbGciOi.test" not in redacted
    assert "[REDACTED]" in redacted


def test_logging_filter_formats_then_redacts_arguments() -> None:
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="password=%s",
        args=("super-secret",),
        exc_info=None,
    )

    assert SensitiveDataFilter().filter(record) is True
    assert "super-secret" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()
