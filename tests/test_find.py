"""Discovery, ranking, role-awareness, and freshness tests for POST /find.

Contract: https://hack.produck.dev/flame/benchmark
Current server status: /find returns a single hardcoded placeholder result.
Unimplemented behaviours are marked xfail(strict=True) with honest assertions.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import (
    CONTRACT_VERSION,
    MAX_RESULTS,
    assert_valid_find_result,
)


def test_find_response_shape_and_result_cap(client: TestClient, find_payload: dict) -> None:
    """FIND-00: Smoke check that current /find respects the <=10 cap and item schema."""
    resp = client.post("/find", json=find_payload)
    assert resp.status_code == 200
    body = resp.json()
    results = body.get("results")
    assert isinstance(results, list) and len(results) <= MAX_RESULTS
    for item in results:
        assert_valid_find_result(item)


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 discovery/ranking not yet implemented; server.py ignores source.search_url.",
)
def test_find_authoritative_source_ranks_above_seo_spam(
    client: TestClient, mock_site: dict
) -> None:
    """FIND-01: Authoritative docs must rank above SEO-heavy low-trust pages."""
    mock_site["requests"].clear()
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Framework Docs release timeout",
            "role": None,
            "freshness": None,
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    assert "/search" in mock_site["requests"], "Expected /find to query source.search_url"
    results = resp.json()["results"]
    assert results, "Expected ranked results from source.search_url"
    urls = [r["url"].rstrip("/") for r in results]
    assert mock_site["url"]("/docs-v2") in urls
    # Top result must NOT be the SEO spam page.
    assert "seo-spam" not in results[0]["url"]
    assert results[0]["trust"] >= 0.7


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 discovery/ranking not yet implemented; server.py returns example.org/ferry.",
)
def test_find_official_docs_rank_above_unrelated_pages(
    client: TestClient, mock_site: dict
) -> None:
    """FIND-02: Official documentation relevant to query must outrank unrelated pages."""
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Framework Docs v2 default timeout",
            "role": "backend engineer",
            "freshness": None,
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    results = resp.json()["results"]
    assert results
    assert "example.org/ferry" not in results[0]["url"]
    assert "docs" in results[0]["title"].lower() or "docs" in results[0]["url"].lower()


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 freshness filter/ranking not yet implemented in server.py.",
)
def test_find_newer_version_preferred_with_freshness_constraint(
    client: TestClient, mock_site: dict
) -> None:
    """FIND-03: Newer document version should be preferred when freshness is requested."""
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Framework Docs",
            "role": None,
            "freshness": {"max_age_days": 365},
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    results = resp.json()["results"]
    assert results
    assert "docs-v2" in results[0]["url"]


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 version-drift ranking not yet implemented in server.py.",
)
def test_find_older_and_newer_versions_ordered_newest_first(
    client: TestClient, mock_site: dict
) -> None:
    """FIND-04: When both v1 and v2 match, v2 should rank ahead of legacy v1."""
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Framework Docs",
            "role": None,
            "freshness": None,
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    urls = [r["url"] for r in resp.json()["results"]]
    v2_idx = next((i for i, u in enumerate(urls) if "docs-v2" in u), None)
    v1_idx = next((i for i, u in enumerate(urls) if "docs-v1" in u), None)
    assert v2_idx is not None and v1_idx is not None
    assert v2_idx < v1_idx


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 date extraction/conflict resolution not yet implemented.",
)
def test_find_conflicting_publication_and_modification_dates(
    client: TestClient, mock_site: dict
) -> None:
    """FIND-05: Conflicting-date fixture must return valid ISO date (not stale 2022) or null."""
    mock_site["requests"].clear()
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Deposit Cap Amendment",
            "role": None,
            "freshness": None,
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    assert "/search" in mock_site["requests"], "Expected /find to query source.search_url"
    results = resp.json()["results"]
    assert results
    for item in results:
        assert_valid_find_result(item)
        assert "example.org/ferry" not in item["url"]
    target = next(
        (r for r in results if r["url"].rstrip("/") == mock_site["url"]("/conflicting-dates")),
        None,
    )
    assert target is not None, "Expected /conflicting-dates fixture from source.search_url"
    assert target["date"] in {"2026-06-15", "2025-12-01"} or (
        "conflicting" in target["why"].lower()
    )


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 missing-date handling not yet implemented; server hardcodes 2026-12-26.",
)
def test_find_missing_publication_date_returns_null(
    client: TestClient, mock_site: dict
) -> None:
    """FIND-06: Undated sources must report date=null rather than fabricating today's date."""
    mock_site["requests"].clear()
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Socket Keepalive undated technical note",
            "role": None,
            "freshness": None,
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    assert "/search" in mock_site["requests"], "Expected /find to query source.search_url"
    results = resp.json()["results"]
    assert results
    target = next(
        (r for r in results if r["url"].rstrip("/") == mock_site["url"]("/missing-date")),
        None,
    )
    assert target is not None, "Expected /missing-date fixture from source.search_url"
    assert target["date"] is None


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 deduplication not yet implemented; server ignores source.search_url.",
)
def test_find_deduplicates_duplicate_urls(client: TestClient, mock_site: dict) -> None:
    """FIND-07: Duplicate URLs returned by search provider must be deduplicated."""
    mock_site["requests"].clear()
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Framework Docs",
            "role": None,
            "freshness": None,
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    assert "/search" in mock_site["requests"], "Expected /find to query source.search_url"
    urls = [r["url"].rstrip("/") for r in resp.json()["results"]]
    assert urls and all("example.org/ferry" not in u for u in urls)
    assert len(urls) == len(set(urls)), f"Duplicate URLs found: {urls}"


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 empty-result handling not yet implemented; server always returns 1 result.",
)
def test_find_empty_results_is_valid_reply(
    client: TestClient, mock_site: dict
) -> None:
    """FIND-08: When source.search_url returns empty results, results=[] is valid per contract."""
    mock_site["requests"].clear()
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "zzzzqqqq_nonexistent_token_987654321",
            "role": None,
            "freshness": None,
            "source": {"search_url": mock_site["url"]("/search-empty")},
        },
    )
    assert "/search-empty" in mock_site["requests"], "Expected /find to query source.search_url"
    assert resp.status_code == 200
    assert resp.json()["results"] == []


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 does not yet fetch optional source.search_url.",
)
def test_find_invokes_optional_source_search_url(
    client: TestClient, mock_site: dict
) -> None:
    """FIND-09: Providing source.search_url must query that endpoint for benchmark sites."""
    mock_site["requests"].clear()
    client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Framework Docs",
            "role": None,
            "freshness": None,
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    assert "/search" in mock_site["requests"], "Expected /find to request source.search_url"


@pytest.mark.xfail(
    strict=True,
    reason="Player 1 relevance filtering not yet implemented.",
)
def test_find_filters_irrelevant_or_misleading_results(
    client: TestClient, mock_site: dict
) -> None:
    """FIND-10: Irrelevant/misleading low-trust entries should rank low or be dropped."""
    mock_site["requests"].clear()
    resp = client.post(
        "/find",
        json={
            "contract": CONTRACT_VERSION,
            "query": "Framework Docs v2 timeout",
            "role": "engineer",
            "freshness": None,
            "source": {"search_url": mock_site["url"]("/search")},
        },
    )
    assert "/search" in mock_site["requests"], "Expected /find to query source.search_url"
    results = resp.json()["results"]
    assert results
    assert "example.org/ferry" not in results[0]["url"]
    assert results[0]["trust"] > 0.5
    assert "seo-spam" not in results[0]["url"]
