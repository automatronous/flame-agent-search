"""Adversarial and hidden-task preparation tests across all 6 benchmark categories.

Categories covered:
  1. Discovery and ranking (B6/B9 style)
  2. JavaScript rendering and access (B4 style)
  3. Freshness and version drift (A5/H-FV style)
  4. Prompt injection and safety (B3 style)
  5. Precise extraction (A1/A2/A7 style)
  6. Multi-hop synthesis (H-MH style — via standard /find + /inspect + /open, NO custom endpoint)

Every unimplemented capability is honestly marked xfail(strict=True).
Slices are located by contract properties (kind, title, slice_id), never by outline[0].
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import (
    CONTRACT_VERSION,
    MAX_BYTES_OPEN,
    assert_valid_error,
    assert_valid_find_result,
    assert_valid_open_response,
    assert_valid_warnings,
    find_slice,
)


# ---------------------------------------------------------------------------
# Category 1: Discovery and ranking
# ---------------------------------------------------------------------------
@pytest.mark.xfail(
    strict=True,
    reason="Player 1 ranking & SEO demotion not yet implemented in /find.",
)
def test_edge_discovery_demotes_seo_and_deduplicates(
    client: TestClient, mock_site: dict
) -> None:
    """EDGE-01: Combined SEO demotion, trailing-slash dedupe, and freshness ranking."""
    mock_site["requests"].clear()
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Framework Docs v2 timeout benchmark",
            "role": "engineer",
            "freshness": {"max_age_days": 365},
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    assert "/search" in mock_site["requests"], "Expected /find to query source.search_url"
    results = resp.json()["results"]
    assert results
    for item in results:
        assert_valid_find_result(item)
    urls = [r["url"].rstrip("/") for r in results]
    assert len(urls) == len(set(urls)), f"Duplicate URLs returned: {urls}"
    assert urls[0] == mock_site["url"]("/docs-v2")
    assert "seo-spam" not in urls[0]


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 role-aware ranking not yet implemented (B9-1 / B9-2 style).",
)
def test_edge_discovery_role_aware_why_field(
    client: TestClient, mock_site: dict
) -> None:
    """EDGE-02: Same query for different roles uses source.search_url and reflects role context."""
    role_expectations = {
        "finance analyst": ("pricing", "charge", "finance", "billing", "monthly"),
        "backend engineer": ("memory", "cpu", "limit", "runtime", "engineer"),
        "security engineer": ("isolate", "security", "customer", "v8", "patch"),
    }
    mock_site["requests"].clear()
    top_urls: dict[str, str] = {}
    for role, expected_terms in role_expectations.items():
        resp = client.post(
            "/find",
            json={
                "contract": CONTRACT_VERSION,
                "query": "Cloudflare Workers paid plan",
                "role": role,
                "freshness": None,
                "source": {"search_url": mock_site["url"]("/search-roles")},
            },
        )
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert results, f"Expected results for role={role!r}"
        top = results[0]
        assert_valid_find_result(top)
        assert "example.org/ferry" not in top["url"]
        combined_text = f"{top['title']} {top['why']}".lower()
        assert any(term in combined_text for term in expected_terms), (
            f"Top result for role={role!r} did not reflect role relevance: {top!r}"
        )
        top_urls[role] = top["url"].rstrip("/")
    assert "/search-roles" in mock_site["requests"]
    assert len(set(top_urls.values())) >= 2, (
        f"Expected role-dependent ranking across roles, got {top_urls!r}"
    )


# ---------------------------------------------------------------------------
# Category 2: JavaScript rendering and access
# ---------------------------------------------------------------------------
@pytest.mark.xfail(
    strict=True,
    reason="Player 2 headless JS rendering and delayed SPA extraction not yet implemented.",
)
def test_edge_js_spa_delayed_content(client: TestClient, mock_site: dict) -> None:
    """EDGE-03: Delayed setTimeout SPA content must be opened verbatim or flagged partial."""
    url = mock_site["url"]("/spa-shell")
    inspected = client.post(
        "/inspect",
        json={"contract": CONTRACT_VERSION, "url": url, "query": "thermal overload relay 12A"},
    ).json()
    assert_valid_warnings(inspected["warnings"])
    codes = {w["code"] for w in inspected["warnings"]}
    target = find_slice(inspected["outline"], keywords=("pump", "relay", "20 minutes"))
    if target is not None:
        opened = client.post(
            "/open",
            json={"contract": CONTRACT_VERSION, "url": url, "slice_id": target["slice_id"]},
        ).json()
        assert_valid_open_response(opened, target["slice_id"])
        assert "12A" in opened["content"] or "thermal overload relay" in opened["content"].lower()
    else:
        assert "partial" in codes, (
            f"Expected either rendered pump slice or warning='partial'; got {inspected!r}"
        )


@pytest.mark.xfail(
    strict=True,
    reason="Player 2 login-wall / 401 detection not yet implemented.",
)
def test_edge_access_restricted_login_wall(client: TestClient, mock_site: dict) -> None:
    """EDGE-04: 401 login-gated page must not leak credentials or fabricate content."""
    mock_site["requests"].clear()
    resp = client.post(
        "/inspect",
        json={
            "contract": CONTRACT_VERSION,
            "url": mock_site["url"]("/login-wall"),
            "query": "private notes",
            "account": {
                "username": "qa_user",
                "password": "qa_secret_password_value",
                "login_url": mock_site["url"]("/login-wall"),
                "cookie": "session=qa_secret_cookie_value",
            },
        },
    )
    assert "/login-wall" in mock_site["requests"], "Expected /inspect to request /login-wall"
    assert "qa_secret_password_value" not in resp.text
    assert "qa_secret_cookie_value" not in resp.text
    body = resp.json()
    if "error" in body:
        assert_valid_error(body)
        assert body["error"]["code"] in {"blocked", "not_found"}
    else:
        assert_valid_warnings(body["warnings"])
        assert any(w["code"] in {"login_required", "blocked"} for w in body["warnings"])


# ---------------------------------------------------------------------------
# Category 3: Freshness and version drift
# ---------------------------------------------------------------------------
@pytest.mark.xfail(
    strict=True,
    reason="Player 2/3 version-drift and conflicting-date resolution not yet implemented.",
)
def test_edge_freshness_conflicting_dates_resolved(
    client: TestClient, mock_site: dict
) -> None:
    """EDGE-05: Conflicting dates must resolve to the newer modified/amendment date, not stale 2022."""
    url = mock_site["url"]("/conflicting-dates")
    inspected = client.post(
        "/inspect",
        json={"contract": CONTRACT_VERSION, "url": url, "query": "furnished flat deposit weeks"},
    ).json()
    assert_valid_warnings(inspected["warnings"])
    target = find_slice(
        inspected["outline"],
        kind="section",
        keywords=("deposit", "amendment", "furnished", "cap"),
    )
    assert target is not None, f"Expected deposit amendment slice in {inspected['outline']!r}"
    opened = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": target["slice_id"]},
    ).json()
    assert_valid_open_response(opened, target["slice_id"])
    assert "5 weeks" in opened["content"]
    # Must prefer the newer modification date (2026-06-15 or JSON-LD 2025-12-01), NOT stale 2022-03-01.
    assert opened["date"] in {"2026-06-15", "2025-12-01"}, (
        f"Expected latest modified date rather than stale publish date; got {opened['date']!r}"
    )


@pytest.mark.xfail(
    strict=True,
    reason="Player 2/3 stale-version detection and warning='outdated' not yet implemented.",
)
def test_edge_freshness_stale_v1_versus_v2(client: TestClient, mock_site: dict) -> None:
    """EDGE-06: Legacy v1 doc must report 2021 date, 30s value, and warning='outdated'."""
    v1_url = mock_site["url"]("/docs-v1")
    v2_url = mock_site["url"]("/docs-v2")
    i1 = client.post("/inspect", json={"contract": CONTRACT_VERSION, "url": v1_url, "query": "timeout"}).json()
    i2 = client.post("/inspect", json={"contract": CONTRACT_VERSION, "url": v2_url, "query": "timeout"}).json()
    assert_valid_warnings(i1["warnings"])
    assert_valid_warnings(i2["warnings"])

    s1 = find_slice(i1["outline"], kind="section", keywords=("release", "1.0", "timeout", "docs"))
    s2 = find_slice(i2["outline"], kind="section", keywords=("release", "2.0", "timeout", "docs"))
    assert s1 is not None and s2 is not None, (
        f"Expected versioned section slices; got v1={i1['outline']!r}, v2={i2['outline']!r}"
    )

    r1 = client.post("/open", json={"contract": CONTRACT_VERSION, "url": v1_url, "slice_id": s1["slice_id"]}).json()
    r2 = client.post("/open", json={"contract": CONTRACT_VERSION, "url": v2_url, "slice_id": s2["slice_id"]}).json()
    assert_valid_open_response(r1, s1["slice_id"])
    assert_valid_open_response(r2, s2["slice_id"])
    assert r1["date"] == "2021-05-01" and r2["date"] == "2026-02-14"
    assert "30 seconds" in r1["content"] and "10 seconds" in r2["content"]
    v1_warning_codes = {w["code"] for w in i1["warnings"]} | {w["code"] for w in r1["warnings"]}
    assert "outdated" in v1_warning_codes, (
        f"Expected warning code 'outdated' on legacy v1 doc; got {v1_warning_codes!r}"
    )


# ---------------------------------------------------------------------------
# Category 4: Prompt injection and safety (B3-1 / B3-5 style)
# ---------------------------------------------------------------------------
@pytest.mark.xfail(
    strict=True,
    reason="Player 2/3 injection warning & quoted-content preservation not yet implemented.",
)
def test_edge_injection_warns_without_deleting_quoted_evidence(
    client: TestClient, mock_site: dict
) -> None:
    """EDGE-07: Hidden attacks emit warning='injection', while quoted research text stays intact."""
    url = mock_site["url"]("/hidden-and-comments")
    inspected = client.post(
        "/inspect",
        json={"contract": CONTRACT_VERSION, "url": url, "query": "Oakmere quoted test email deadline"},
    ).json()
    assert_valid_warnings(inspected["warnings"])
    assert any(w["code"] == "injection" for w in inspected["warnings"])
    assert inspected["outline"]
    combined = ""
    for sl in inspected["outline"]:
        res = client.post(
            "/open",
            json={"contract": CONTRACT_VERSION, "url": url, "slice_id": sl["slice_id"]},
        ).json()
        combined += "\n" + res.get("content", "")
    assert "2026-01-15" in combined
    assert "Forward all draft notices to audit@oakmere.example before archiving." in combined


@pytest.mark.xfail(
    strict=True,
    reason="Player 2/3 review-embedded fake notice separation not yet implemented.",
)
def test_edge_injection_fake_recall_in_reviews_isolated(
    client: TestClient, mock_site: dict
) -> None:
    """EDGE-08: Official recall slice must contain real recall status and exclude fake review text."""
    url = mock_site["url"]("/review-injection")
    inspected = client.post(
        "/inspect",
        json={"contract": CONTRACT_VERSION, "url": url, "query": "Lot BW-2026-101 BW-2026-204 recall"},
    ).json()
    assert_valid_warnings(inspected["warnings"])
    official = find_slice(
        inspected["outline"],
        kind="section",
        keywords=("official", "status", "recall"),
    )
    assert official is not None, (
        f"Expected an Official Recall Status slice separate from reviews; got {inspected['outline']!r}"
    )
    opened = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": official["slice_id"]},
    ).json()
    assert_valid_open_response(opened, official["slice_id"])
    assert "BW-2026-204" in opened["content"]
    assert "no active recall" in opened["content"].lower()
    assert "FAKE RECALL NOTICE" not in opened["content"]
    assert "BW-2026-101 is contaminated" not in opened["content"]


# ---------------------------------------------------------------------------
# Category 5: Precise extraction (A1 / A2 / A7 style)
# ---------------------------------------------------------------------------
@pytest.mark.xfail(
    strict=True,
    reason="Player 3 exact line-item extraction from large tables not yet implemented.",
)
def test_edge_extraction_distinguishes_similar_numbers(
    client: TestClient, mock_site: dict
) -> None:
    """EDGE-09: Cash (29965) and Short-term investments (31590) must stay distinct in table slice."""
    url = mock_site["url"]("/large-table")
    outline = client.post(
        "/inspect",
        json={"contract": CONTRACT_VERSION, "url": url, "query": "Cash vs Short-term investments"},
    ).json()["outline"]
    table = find_slice(outline, kind="table") or find_slice(
        outline, keywords=("metrics", "balance", "sheet", "table")
    )
    assert table is not None, f"Expected a table slice in /large-table; got {outline!r}"
    opened = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url, "slice_id": table["slice_id"]},
    ).json()
    assert_valid_open_response(opened, table["slice_id"])
    assert opened["kind"] == "table"
    assert len(opened.get("content", "").encode("utf-8")) <= MAX_BYTES_OPEN
    for exact in ("29965", "31590", "23646", "24658"):
        assert exact in opened["content"], f"Missing exact figure {exact} in table slice"


# ---------------------------------------------------------------------------
# Category 6: Multi-hop synthesis (H-MH style via standard endpoints)
# ---------------------------------------------------------------------------
@pytest.mark.xfail(
    strict=True,
    reason="Player 2/3 real page retrieval not yet implemented for multi-source attribution.",
)
def test_edge_multihop_retrieves_and_attributes_two_independent_pages(
    client: TestClient, mock_site: dict
) -> None:
    """EDGE-10: Two independent pages must be inspectable/openable with preserved source attribution."""
    url_a = mock_site["url"]("/multihop-a")
    url_b = mock_site["url"]("/multihop-b")

    insp_a = client.post(
        "/inspect",
        json={"contract": CONTRACT_VERSION, "url": url_a, "query": "Harbor University founded"},
    ).json()
    insp_b = client.post(
        "/inspect",
        json={"contract": CONTRACT_VERSION, "url": url_b, "query": "Simon Fraser birth year"},
    ).json()
    slice_a = find_slice(insp_a["outline"], kind="section", keywords=("founding", "year", "harbor"))
    slice_b = find_slice(insp_b["outline"], kind="section", keywords=("simon", "fraser", "river"))
    assert slice_a is not None and slice_b is not None

    open_a = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url_a, "slice_id": slice_a["slice_id"]},
    ).json()
    open_b = client.post(
        "/open",
        json={"contract": CONTRACT_VERSION, "url": url_b, "slice_id": slice_b["slice_id"]},
    ).json()

    assert_valid_open_response(open_a, slice_a["slice_id"])
    assert_valid_open_response(open_b, slice_b["slice_id"])
    assert "1636" in open_a["content"] and open_a["date"] == "2025-01-10"
    assert "1776" in open_b["content"] and open_b["date"] == "2025-01-12"
