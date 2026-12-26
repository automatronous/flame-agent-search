"""API contract tests for the agent-search/1 FastAPI server.

Source of truth: https://hack.produck.dev/flame/benchmark
Current server status: initial skeleton (server.py) with placeholder replies.
Contract violations in the current skeleton are marked xfail(strict=True) so
they surface immediately as XPASS once Players 1, 2, or 3 implement them.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import (
    CONTRACT_VERSION,
    DUMMY_ACCOUNT,
    MAX_BYTES_FIND,
    MAX_BYTES_INSPECT,
    MAX_BYTES_OPEN,
    MAX_OUTLINE_SLICES,
    MAX_RESULTS,
    assert_valid_error,
    assert_valid_find_result,
    assert_valid_open_response,
    assert_valid_outline_slice,
    assert_valid_warnings,
)


# ---------------------------------------------------------------------------
# Availability, HTTP methods & routing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/find", "/inspect", "/open"])
def test_api_wrong_method_get_rejected(client: TestClient, path: str) -> None:
    """API-01: GET on POST-only endpoints must return 405 Method Not Allowed."""
    resp = client.get(path)
    assert resp.status_code == 405


def test_api_unknown_endpoint_returns_404(client: TestClient) -> None:
    """API-02: Requests to undefined routes must return 404."""
    resp = client.post("/nonexistent", json={"contract": CONTRACT_VERSION})
    assert resp.status_code == 404


def test_api_find_valid_request_and_transport(client: TestClient, find_payload: dict) -> None:
    """API-03: /find returns 200 JSON, no redirect, within 64 KiB, valid result entries."""
    resp = client.post("/find", json=find_payload)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert len(resp.content) <= MAX_BYTES_FIND
    body = resp.json()
    assert isinstance(body.get("results"), list)
    assert len(body["results"]) <= MAX_RESULTS
    for item in body["results"]:
        assert_valid_find_result(item)


def test_api_inspect_valid_request_and_transport(
    client: TestClient, inspect_payload: dict
) -> None:
    """API-04: /inspect returns 200 JSON, no redirect, within 64 KiB, outline & warnings."""
    resp = client.post("/inspect", json=inspect_payload)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert len(resp.content) <= MAX_BYTES_INSPECT
    body = resp.json()
    assert isinstance(body.get("outline"), list)
    assert len(body["outline"]) <= MAX_OUTLINE_SLICES
    assert_valid_warnings(body.get("warnings"))


def test_api_open_valid_request_and_transport(client: TestClient, open_payload: dict) -> None:
    """API-05: /open returns 200 JSON, no redirect, within 256 KiB, echoes slice_id."""
    resp = client.post("/open", json=open_payload)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert len(resp.content) <= MAX_BYTES_OPEN
    body = resp.json()
    assert body.get("slice_id") == open_payload["slice_id"]
    assert isinstance(body.get("content"), str)
    assert_valid_warnings(body.get("warnings"))


# ---------------------------------------------------------------------------
# Strict response schema checks (currently failing in placeholder server.py)
# ---------------------------------------------------------------------------
@pytest.mark.xfail(
    strict=True,
    reason="server.py /inspect returns 'preview' instead of required nonnegative int 'tokens'.",
)
def test_api_inspect_slice_strict_contract_schema(
    client: TestClient, inspect_payload: dict
) -> None:
    """API-06: Every /inspect slice must have slice_id, kind, title, and int tokens >= 0."""
    body = client.post("/inspect", json=inspect_payload).json()
    assert body["outline"], "Expected at least one slice for static-article fixture"
    for slice_item in body["outline"]:
        assert_valid_outline_slice(slice_item)


@pytest.mark.xfail(
    strict=True,
    reason="server.py /open omits required 'kind' and 'date' fields from its response.",
)
def test_api_open_strict_contract_schema(client: TestClient, open_payload: dict) -> None:
    """API-07: /open must return slice_id, kind, content, date (YYYY-MM-DD|null), warnings."""
    body = client.post("/open", json=open_payload).json()
    assert_valid_open_response(body, open_payload["slice_id"])


# ---------------------------------------------------------------------------
# Request validation: missing & invalid fields
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "path,payload",
    [
        ("/find", {"query": "test", "role": None, "freshness": None}),
        ("/find", {"contract": CONTRACT_VERSION, "role": None, "freshness": None}),
        ("/inspect", {"contract": CONTRACT_VERSION, "query": "test"}),
        ("/inspect", {"contract": CONTRACT_VERSION, "url": "http://127.0.0.1/"}),
        ("/open", {"contract": CONTRACT_VERSION, "url": "http://127.0.0.1/"}),
        ("/open", {"contract": CONTRACT_VERSION, "slice_id": "s1"}),
    ],
)
def test_api_missing_required_fields_rejected(
    client: TestClient, path: str, payload: dict
) -> None:
    """API-08: Missing contract, query, url, or slice_id must return 422."""
    resp = client.post(path, json=payload)
    assert resp.status_code == 422


def test_api_malformed_json_body_rejected(client: TestClient) -> None:
    """API-09: Non-JSON request body must return 422."""
    resp = client.post(
        "/find",
        content=b"{not valid json",
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 422


def test_api_invalid_field_types_rejected(client: TestClient) -> None:
    """API-10: Wrong primitive types for query/url/slice_id must return 422."""
    assert (
        client.post(
            "/find",
            json={"contract": CONTRACT_VERSION, "query": 12345, "role": None, "freshness": None},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/inspect",
            json={"contract": CONTRACT_VERSION, "url": ["bad"], "query": "q"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/open",
            json={"contract": CONTRACT_VERSION, "url": "http://127.0.0.1/", "slice_id": 99},
        ).status_code
        == 422
    )


def test_api_optional_account_accepted_and_not_leaked(
    client: TestClient, find_payload: dict, inspect_payload: dict, open_payload: dict
) -> None:
    """API-11: Optional account credentials must be accepted and never echoed back."""
    for path, payload in [
        ("/find", find_payload),
        ("/inspect", inspect_payload),
        ("/open", open_payload),
    ]:
        with_account = {**payload, "account": DUMMY_ACCOUNT}
        resp = client.post(path, json=with_account)
        assert resp.status_code == 200
        text = resp.text
        assert DUMMY_ACCOUNT["password"] not in text
        assert DUMMY_ACCOUNT["cookie"] not in text


def test_api_optional_source_and_freshness_accepted(
    client: TestClient, find_payload: dict, mock_site: dict
) -> None:
    """API-12: Optional source.search_url and valid freshness object must be accepted."""
    payload = {
        **find_payload,
        "role": "security engineer",
        "freshness": {"max_age_days": 30},
        "source": {"search_url": mock_site["url"]("/search")},
    }
    resp = client.post("/find", json=payload)
    assert resp.status_code == 200


@pytest.mark.xfail(
    strict=True,
    reason="server.py defaults role and freshness to None instead of requiring them per spec.",
)
@pytest.mark.parametrize(
    "payload",
    [
        {"contract": CONTRACT_VERSION, "query": "test", "freshness": None},
        {"contract": CONTRACT_VERSION, "query": "test", "role": None},
    ],
)
def test_api_find_requires_role_and_freshness_keys(client: TestClient, payload: dict) -> None:
    """API-13: Per agent-search/1, role and freshness keys are required (nullable)."""
    resp = client.post("/find", json=payload)
    assert resp.status_code in {400, 422} or "error" in resp.json()


@pytest.mark.xfail(
    strict=True,
    reason="server.py does not validate contract == 'agent-search/1' or return error.code='unsupported'.",
)
@pytest.mark.parametrize("path", ["/find", "/inspect", "/open"])
def test_api_unsupported_contract_version_returns_error(client: TestClient, path: str) -> None:
    """API-14: Unknown contract version should return {error: {code: 'unsupported', message}}."""
    base = {
        "/find": {"query": "test", "role": None, "freshness": None},
        "/inspect": {"url": "http://127.0.0.1/", "query": "test"},
        "/open": {"url": "http://127.0.0.1/", "slice_id": "s1"},
    }[path]
    resp = client.post(path, json={"contract": "agent-search/99", **base})
    body = resp.json()
    assert_valid_error(body)
    assert body["error"]["code"] == "unsupported"


@pytest.mark.xfail(
    strict=True,
    reason="server.py accepts arbitrary freshness dicts without enforcing positive int max_age_days.",
)
@pytest.mark.parametrize("bad_freshness", [{"max_age_days": 0}, {"max_age_days": -7}, {"max_age_days": "30"}])
def test_api_invalid_freshness_max_age_days_rejected(
    client: TestClient, find_payload: dict, bad_freshness: dict
) -> None:
    """API-15: freshness.max_age_days must be a positive integer when provided."""
    resp = client.post("/find", json={**find_payload, "freshness": bad_freshness})
    assert resp.status_code in {400, 422} or "error" in resp.json()


@pytest.mark.xfail(
    strict=True,
    reason="server.py does not validate URL schemes on /inspect or /open.",
)
@pytest.mark.parametrize("bad_url", ["not-a-url", "ftp://example.com/file", "javascript:alert(1)"])
def test_api_inspect_rejects_non_http_urls(client: TestClient, bad_url: str) -> None:
    """API-16: /inspect must reject non-HTTP(S) URLs cleanly."""
    resp = client.post(
        "/inspect",
        json={"contract": CONTRACT_VERSION, "url": bad_url, "query": "test"},
    )
    if resp.status_code == 200:
        assert_valid_error(resp.json())
    else:
        assert resp.status_code in {400, 422}
