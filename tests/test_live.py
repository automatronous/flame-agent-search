"""Live-server HTTP integration tests against a running FastAPI instance.

Default base URL: http://127.0.0.1:8787
Override via environment variable: LIVE_BASE_URL=http://127.0.0.1:9000

Uses real HTTP requests via httpx (follow_redirects=False), NOT FastAPI TestClient.
Cleanly skips when the target live server is unreachable.
No external network requests are made.
"""

from __future__ import annotations

import concurrent.futures
import os
import time
from typing import Any

import httpx
import pytest

from conftest import (
    CONTRACT_VERSION,
    MAX_BYTES_FIND,
    MAX_BYTES_INSPECT,
    MAX_BYTES_OPEN,
    MAX_OUTLINE_SLICES,
    MAX_RESULTS,
    assert_valid_find_result,
    assert_valid_warnings,
)

LIVE_BASE_URL = os.environ.get("LIVE_BASE_URL", "http://127.0.0.1:8787").rstrip("/")
CALL_TIMEOUT_SECONDS = 20.0


@pytest.fixture(scope="module")
def live_base_url() -> str:
    """Verify the live server is reachable; otherwise skip live integration tests."""
    try:
        with httpx.Client(follow_redirects=False, timeout=2.0) as client:
            resp = client.get(f"{LIVE_BASE_URL}/openapi.json")
            if resp.status_code >= 500:
                pytest.skip(
                    f"Live server at {LIVE_BASE_URL} returned HTTP {resp.status_code} on /openapi.json"
                )
    except httpx.HTTPError as exc:
        pytest.skip(f"Live server unreachable at {LIVE_BASE_URL}: {exc}")
    return LIVE_BASE_URL


def test_live_openapi_documents_post_endpoints(live_base_url: str) -> None:
    """LIVE-01: GET /openapi.json returns 200 and documents POST /find, /inspect, /open."""
    start = time.perf_counter()
    with httpx.Client(follow_redirects=False, timeout=CALL_TIMEOUT_SECONDS) as client:
        resp = client.get(f"{live_base_url}/openapi.json")
    elapsed = time.perf_counter() - start
    assert elapsed < CALL_TIMEOUT_SECONDS
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    spec = resp.json()
    paths = spec.get("paths", {})
    for route in ("/find", "/inspect", "/open"):
        assert route in paths, f"Missing route {route} in /openapi.json"
        assert "post" in paths[route], f"Route {route} must document POST in /openapi.json"


def test_live_docs_page_available(live_base_url: str) -> None:
    """LIVE-02: GET /docs returns 200 HTML."""
    start = time.perf_counter()
    with httpx.Client(follow_redirects=False, timeout=CALL_TIMEOUT_SECONDS) as client:
        resp = client.get(f"{live_base_url}/docs")
    elapsed = time.perf_counter() - start
    assert elapsed < CALL_TIMEOUT_SECONDS
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "").lower()


def test_live_find_endpoint(live_base_url: str, find_payload: dict[str, Any]) -> None:
    """LIVE-03: POST /find over HTTP obeys size cap, JSON type, latency, and result schema."""
    start = time.perf_counter()
    with httpx.Client(follow_redirects=False, timeout=CALL_TIMEOUT_SECONDS) as client:
        resp = client.post(f"{live_base_url}/find", json=find_payload)
    elapsed = time.perf_counter() - start
    assert elapsed < CALL_TIMEOUT_SECONDS
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert len(resp.content) <= MAX_BYTES_FIND
    body = resp.json()
    assert isinstance(body.get("results"), list)
    assert len(body["results"]) <= MAX_RESULTS
    for item in body["results"]:
        assert_valid_find_result(item)


def test_live_inspect_endpoint(live_base_url: str, inspect_payload: dict[str, Any]) -> None:
    """LIVE-04: POST /inspect over HTTP obeys size cap, JSON type, latency, and envelope."""
    start = time.perf_counter()
    with httpx.Client(follow_redirects=False, timeout=CALL_TIMEOUT_SECONDS) as client:
        resp = client.post(f"{live_base_url}/inspect", json=inspect_payload)
    elapsed = time.perf_counter() - start
    assert elapsed < CALL_TIMEOUT_SECONDS
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert len(resp.content) <= MAX_BYTES_INSPECT
    body = resp.json()
    assert isinstance(body.get("outline"), list)
    assert len(body["outline"]) <= MAX_OUTLINE_SLICES
    assert_valid_warnings(body.get("warnings"))


def test_live_open_endpoint(live_base_url: str, open_payload: dict[str, Any]) -> None:
    """LIVE-05: POST /open over HTTP obeys size cap, JSON type, latency, and echoes slice_id."""
    start = time.perf_counter()
    with httpx.Client(follow_redirects=False, timeout=CALL_TIMEOUT_SECONDS) as client:
        resp = client.post(f"{live_base_url}/open", json=open_payload)
    elapsed = time.perf_counter() - start
    assert elapsed < CALL_TIMEOUT_SECONDS
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert len(resp.content) <= MAX_BYTES_OPEN
    body = resp.json()
    assert body.get("slice_id") == open_payload["slice_id"]
    assert isinstance(body.get("content"), str)
    assert_valid_warnings(body.get("warnings"))


def test_live_concurrent_burst(live_base_url: str, mock_site: dict[str, Any]) -> None:
    """LIVE-06: Five concurrent HTTP requests succeed cleanly under 20s without redirects."""
    local_url = mock_site["url"]("/static-article")
    calls = [
        ("/find", {"contract": CONTRACT_VERSION, "query": "burst query 1", "role": None, "freshness": None}),
        ("/find", {"contract": CONTRACT_VERSION, "query": "burst query 2", "role": "engineer", "freshness": None}),
        ("/inspect", {"contract": CONTRACT_VERSION, "url": local_url, "query": "harbour speed"}),
        ("/open", {"contract": CONTRACT_VERSION, "url": local_url, "slice_id": "s1"}),
        ("/find", {"contract": CONTRACT_VERSION, "query": "burst query 3", "role": None, "freshness": {"max_age_days": 30}}),
    ]

    def _send(path: str, payload: dict[str, Any]) -> tuple[str, int, float, str, bytes]:
        start = time.perf_counter()
        with httpx.Client(follow_redirects=False, timeout=CALL_TIMEOUT_SECONDS) as client:
            resp = client.post(f"{live_base_url}{path}", json=payload)
        elapsed = time.perf_counter() - start
        # Force JSON decoding inside worker to validate response body integrity.
        _ = resp.json()
        return path, resp.status_code, elapsed, resp.headers.get("content-type", ""), resp.content

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda item: _send(*item), calls))

    for path, status, elapsed, content_type, content in results:
        assert status == 200, f"{path} returned HTTP {status}"
        assert content_type.startswith("application/json"), f"{path} returned {content_type!r}"
        assert elapsed < CALL_TIMEOUT_SECONDS, f"{path} took {elapsed:.2f}s"
        cap = MAX_BYTES_OPEN if path == "/open" else MAX_BYTES_FIND
        assert len(content) <= cap, f"{path} exceeded {cap} bytes"
