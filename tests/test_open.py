"""Precise slice extraction tests for POST /open.

Contract: https://hack.produck.dev/flame/benchmark
Current server status: /open echoes slice_id with placeholder text and omits
required 'kind' and 'date' fields. Unimplemented assertions are xfail(strict=True).
Slices are always located by actual contract properties (kind, title, slice_id),
never by assuming outline[0] ordering.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import (
    CONTRACT_VERSION,
    MAX_BYTES_OPEN,
    assert_valid_error,
    assert_valid_open_response,
    assert_valid_warnings,
    find_slice,
)


def _inspect_outline(client: TestClient, url: str, query: str) -> list[dict]:
    resp = client.post(
        "/inspect",
        json={"contract": CONTRACT_VERSION, "url": url, "query": query},
    )
    assert resp.status_code == 200
    outline = resp.json().get("outline", [])
    assert isinstance(outline, list) and outline, f"No outline slices returned for {url}"
    return outline


@pytest.mark.xfail(
    strict=True,
    reason="Player 3 /open does not yet extract real slice content or return kind/date.",
)
def test_open_section_by_slice_id(client: TestClient, mock_site: dict) -> None:
    """OPEN-01: Opening an overview/safety section returned by /inspect returns its content."""
    url = mock_site["url"]("/static-article")
    outline = _inspect_outline(client, url, "maximum vessel speed")
    target = find_slice(outline, kind="section", keywords=("overview", "safety", "speed"))
    assert target is not None, f"No matching section slice found in {outline!r}"
    slice_id = target["slice_id"]
    body = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": slice_id},
    ).json()
    assert_valid_open_response(body, slice_id)
    assert "5 knots" in body["content"]


@pytest.mark.xfail(
    strict=True,
    reason="Player 3 table extraction not yet implemented in /open.",
)
def test_open_specific_table_slice(client: TestClient, mock_site: dict) -> None:
    """OPEN-02: Opening a table slice must return kind='table' and preserve row/column structure."""
    url = mock_site["url"]("/large-table")
    outline = _inspect_outline(client, url, "balance sheet table")
    table = find_slice(outline, kind="table")
    assert table is not None, f"Expected /inspect to expose a kind='table' slice; got {outline!r}"
    body = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": table["slice_id"]},
    ).json()
    assert_valid_open_response(body, table["slice_id"])
    assert body["kind"] == "table"
    assert "Cash and cash equivalents" in body["content"]


@pytest.mark.xfail(
    strict=True,
    reason="Player 3 exact numerical extraction not yet implemented in /open.",
)
def test_open_preserves_exact_numerical_values(client: TestClient, mock_site: dict) -> None:
    """OPEN-03: Exact financial figures in the balance sheet table must not be rounded or dropped."""
    url = mock_site["url"]("/large-table")
    outline = _inspect_outline(client, url, "Property, plant and equipment, net FY2023")
    table = find_slice(outline, kind="table") or find_slice(
        outline, keywords=("metrics", "balance", "sheet", "table")
    )
    assert table is not None, f"Expected a table slice in /large-table; got {outline!r}"
    body = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": table["slice_id"]},
    ).json()
    assert_valid_open_response(body, table["slice_id"])
    assert body["kind"] == "table"
    assert "43715" in body["content"] or "43,715" in body["content"]
    assert "352583" in body["content"] or "352,583" in body["content"]


@pytest.mark.xfail(
    strict=True,
    reason="Player 3 exact sentence/paragraph extraction not yet implemented.",
)
def test_open_specific_paragraph_or_sentence(client: TestClient, mock_site: dict) -> None:
    """OPEN-04: Opening the docking rules section must return the exact sentence verbatim."""
    url = mock_site["url"]("/static-article")
    outline = _inspect_outline(client, url, "30 minutes before arrival")
    target = find_slice(outline, kind="section", keywords=("docking", "rules", "arrival"))
    assert target is not None, f"Expected a docking section slice; got {outline!r}"
    body = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": target["slice_id"]},
    ).json()
    assert_valid_open_response(body, target["slice_id"])
    assert "Commercial vessels must notify harbour control 30 minutes before arrival." in body["content"]


@pytest.mark.xfail(
    strict=True,
    reason="Player 3 nested section slicing not yet implemented.",
)
def test_open_nested_section_content(client: TestClient, mock_site: dict) -> None:
    """OPEN-05: Deeply nested h3 content (PKCE) must be directly addressable."""
    url = mock_site["url"]("/nested-sections")
    outline = _inspect_outline(client, url, "PKCE code_challenge_method")
    pkce = find_slice(outline, keywords=("pkce",))
    assert pkce is not None, f"Expected /inspect to expose a PKCE nested slice; got {outline!r}"
    body = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": pkce["slice_id"]},
    ).json()
    assert_valid_open_response(body, pkce["slice_id"])
    assert "code_challenge_method=S256" in body["content"]


@pytest.mark.xfail(
    strict=True,
    reason="server.py returns placeholder 200 OK for unknown slice_id instead of not_found error/warning.",
)
def test_open_missing_or_invalid_slice_id(client: TestClient, mock_site: dict) -> None:
    """OPEN-06: Requesting an unknown slice_id must return error.code='not_found' or warning."""
    resp = client.post(
        "/open",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/static-article"),
            "slice_id": "nonexistent-slice-id-99999",
        },
    )
    body = resp.json()
    if "error" in body:
        assert_valid_error(body)
        assert body["error"]["code"] == "not_found"
    else:
        assert_valid_warnings(body.get("warnings"))
        assert any(w["code"] == "not_found" for w in body["warnings"])


@pytest.mark.xfail(
    strict=True,
    reason="Player 3 large-content slicing and 256 KiB cap enforcement not yet implemented.",
)
def test_open_very_large_page_stays_within_byte_limit(
    client: TestClient, mock_site: dict
) -> None:
    """OPEN-07: Opening Section 250 of a huge page stays under 256 KiB and contains its marker."""
    url = mock_site["url"]("/huge-page")
    outline = _inspect_outline(client, url, "UNIQUE_MARKER_250")
    target = find_slice(outline, keywords=("sec-250", "section 250", "250"))
    assert target is not None, (
        f"Expected /inspect outline for /huge-page to expose Section 250; got {len(outline)} slices"
    )
    resp = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": target["slice_id"]},
    )
    assert resp.status_code == 200
    assert len(resp.content) <= MAX_BYTES_OPEN
    body = resp.json()
    assert_valid_open_response(body, target["slice_id"])
    assert "UNIQUE_MARKER_250" in body["content"]


@pytest.mark.xfail(
    strict=True,
    reason="Player 3 empty/unavailable page handling not yet implemented.",
)
@pytest.mark.parametrize("path", ["/empty-page", "/does-not-exist-404"])
def test_open_empty_or_unavailable_page(
    client: TestClient, mock_site: dict, path: str
) -> None:
    """OPEN-08: Empty or 404 URLs must return error='not_found' or warning instead of fake text."""
    resp = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": mock_site["url"](path), "slice_id": "s1"},
    )
    body = resp.json()
    if "error" in body:
        assert_valid_error(body)
    else:
        assert_valid_warnings(body.get("warnings"))
        assert body["content"] == "" or any(
            w["code"] in {"not_found", "partial"} for w in body["warnings"]
        )


@pytest.mark.xfail(
    strict=True,
    reason="Player 3 date preservation not yet implemented; /open omits 'date' entirely.",
)
def test_open_preserves_publication_date(client: TestClient, mock_site: dict) -> None:
    """OPEN-09: /open must return the page's YYYY-MM-DD publication date when present."""
    url = mock_site["url"]("/static-article")
    outline = _inspect_outline(client, url, "harbour safety")
    target = find_slice(outline, kind="section", keywords=("overview", "safety", "docking"))
    assert target is not None, f"No section slice found in {outline!r}"
    body = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": target["slice_id"]},
    ).json()
    assert_valid_open_response(body, target["slice_id"])
    assert body["date"] == "2025-04-10"


@pytest.mark.xfail(
    strict=True,
    reason="Player 3 precise slicing not yet implemented to exclude unrelated sections.",
)
def test_open_does_not_leak_unrelated_page_sections(
    client: TestClient, mock_site: dict
) -> None:
    """OPEN-10: Opening the PKCE slice should not dump the unrelated Burst Window section."""
    url = mock_site["url"]("/nested-sections")
    outline = _inspect_outline(client, url, "PKCE")
    pkce = find_slice(outline, keywords=("pkce",))
    assert pkce is not None, f"Expected PKCE slice in {outline!r}"
    body = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": pkce["slice_id"]},
    ).json()
    assert_valid_open_response(body, pkce["slice_id"])
    assert "code_challenge_method=S256" in body["content"]
    assert "20 requests per second" not in body["content"]
