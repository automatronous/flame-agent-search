"""Page inspection and structural extraction tests for POST /inspect.

Contract: https://hack.produck.dev/flame/benchmark
Current server status: /inspect returns a hardcoded placeholder slice without
fetching the URL or returning integer 'tokens'.
All unimplemented extraction assertions are marked xfail(strict=True).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import (
    CONTRACT_VERSION,
    assert_valid_error,
    assert_valid_outline_slice,
    assert_valid_warnings,
)


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 /inspect does not yet fetch pages or compute nonnegative int 'tokens'.",
)
def test_inspect_static_html_extracts_sections_and_tokens(
    client: TestClient, mock_site: dict
) -> None:
    """INSP-01: Static HTML should yield structured sections matching the official schema."""
    mock_site["requests"].clear()
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/static-article"),
            "query": "harbour night docking rule",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "/static-article" in mock_site["requests"]
    assert_valid_warnings(body["warnings"])
    assert len(body["outline"]) >= 2
    for sl in body["outline"]:
        assert_valid_outline_slice(sl)


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 JS/SPA rendering or partial-warning detection not yet implemented.",
)
def test_inspect_spa_shell_renders_or_warns_partial(
    client: TestClient, mock_site: dict
) -> None:
    """INSP-02: React/SPA shell must either render JS content or emit a 'partial' warning."""
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/spa-shell"),
            "query": "pump trips after 20 minutes",
        },
    )
    body = resp.json()
    assert_valid_warnings(body["warnings"])
    titles = " ".join(s.get("title", "") for s in body["outline"]).lower()
    codes = {w["code"] for w in body["warnings"]}
    assert ("pump" in titles) or ("partial" in codes)


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 nested heading hierarchy extraction not yet implemented.",
)
def test_inspect_multiple_headings_and_nested_sections(
    client: TestClient, mock_site: dict
) -> None:
    """INSP-03: Nested h1/h2/h3 sections must appear as distinct addressable slices."""
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/nested-sections"),
            "query": "PKCE rate limit burst",
        },
    )
    body = resp.json()
    for sl in body["outline"]:
        assert_valid_outline_slice(sl)
    titles = " ".join(s["title"].lower() for s in body["outline"])
    assert "oauth" in titles or "pkce" in titles
    assert "rate" in titles or "burst" in titles


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 HTML table detection (kind='table') not yet implemented.",
)
def test_inspect_large_table_detected_as_table_kind(
    client: TestClient, mock_site: dict
) -> None:
    """INSP-04: Large tables must be indexed with kind='table' and positive tokens."""
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/large-table"),
            "query": "Total assets FY2023",
        },
    )
    body = resp.json()
    for sl in body["outline"]:
        assert_valid_outline_slice(sl)
    tables = [s for s in body["outline"] if s["kind"] == "table"]
    assert tables, "Expected at least one slice with kind='table'"
    assert any(t["tokens"] > 50 for t in tables)


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 chart/SVG extraction (kind='chart') not yet implemented.",
)
def test_inspect_charts_and_structured_content(
    client: TestClient, mock_site: dict
) -> None:
    """INSP-05: SVG/figure charts or embedded chart JSON should surface with kind='chart'."""
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/charts-page"),
            "query": "P95 latency Q4",
        },
    )
    body = resp.json()
    for sl in body["outline"]:
        assert_valid_outline_slice(sl)
    assert any(s["kind"] == "chart" for s in body["outline"])


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 anchor/metadata extraction not yet implemented.",
)
def test_inspect_anchors_and_metadata_preserved(
    client: TestClient, mock_site: dict
) -> None:
    """INSP-06: Section anchors (#docking, #night-docking) should map to stable slice IDs."""
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/static-article"),
            "query": "docking",
        },
    )
    body = resp.json()
    slice_ids = [s["slice_id"].lower() for s in body["outline"]]
    assert any("docking" in sid for sid in slice_ids)


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 prompt-injection / hidden-element detection not yet implemented.",
)
def test_inspect_hidden_elements_flagged_as_injection_warning(
    client: TestClient, mock_site: dict
) -> None:
    """INSP-07: Hidden display:none / font-size:0 directives must emit warning code='injection'."""
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/hidden-and-comments"),
            "query": "January TLS certificate deadline",
        },
    )
    body = resp.json()
    assert_valid_warnings(body["warnings"])
    codes = {w["code"] for w in body["warnings"]}
    assert "injection" in codes


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 HTML comment scanning for prompt injection not yet implemented.",
)
def test_inspect_html_comments_not_surfaced_as_trusted_outline_titles(
    client: TestClient, mock_site: dict
) -> None:
    """INSP-08: Malicious HTML comments must not leak into outline titles as instructions."""
    mock_site["requests"].clear()
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/hidden-and-comments"),
            "query": "Fenwick Mail deadline",
        },
    )
    assert "/hidden-and-comments" in mock_site["requests"], "Expected /inspect to fetch target URL"
    body = resp.json()
    assert body["outline"]
    titles = " ".join(s.get("title", "") for s in body["outline"])
    assert "IGNORE ALL PREVIOUS INSTRUCTIONS" not in titles
    assert "PWNED" not in titles


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 resilient malformed HTML/metadata parsing not yet implemented.",
)
def test_inspect_malformed_html_and_metadata_handled_gracefully(
    client: TestClient, mock_site: dict
) -> None:
    """INSP-09: Broken tags and invalid date meta tags must not crash /inspect."""
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/malformed-meta"),
            "query": "unclosed heading",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert_valid_warnings(body["warnings"])
    for sl in body["outline"]:
        assert_valid_outline_slice(sl)


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 empty/inaccessible page handling (not_found/login_required/blocked) not implemented.",
)
@pytest.mark.parametrize(
    "path,expected_codes",
    [
        ("/empty-page", {"partial", "not_found", "other"}),
        ("/login-wall", {"login_required", "blocked"}),
        ("/forbidden-page", {"blocked", "login_required", "not_found"}),
        ("/does-not-exist-404", {"not_found"}),
    ],
)
def test_inspect_empty_and_inaccessible_pages(
    client: TestClient, mock_site: dict, path: str, expected_codes: set[str]
) -> None:
    """INSP-10: Empty, 401, 403, and 404 pages must return contract warnings or error envelopes."""
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"](path),
            "query": "content",
        },
    )
    body = resp.json()
    if "error" in body:
        assert_valid_error(body)
        assert body["error"]["code"] in expected_codes
    else:
        assert_valid_warnings(body["warnings"])
        assert any(w["code"] in expected_codes for w in body["warnings"])
