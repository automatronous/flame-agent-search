"""Exercise public discovery with synchronized callers and no real network calls."""

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.parse import urlsplit
from unittest.mock import Mock

import httpx
import pytest

import finder


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for name in ("TAVILY_API_KEY", "EXA_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(finder, "_cache", finder.OrderedDict())
    monkeypatch.setattr(finder, "_next_ddgs", 0.0)
    monkeypatch.setattr(finder, "_bing", Mock(return_value=[]))
    monkeypatch.setattr(finder.httpx, "get", Mock(side_effect=AssertionError("Unexpected HTTP request")))


def simultaneous(queries):
    start = Barrier(len(queries))

    def search(query):
        start.wait(timeout=5)
        rows = finder.find_results(query)["results"]
        assert rows
        for row in rows:
            url = urlsplit(row["url"])
            assert url.scheme in ("http", "https") and url.hostname
        return rows

    with ThreadPoolExecutor(max_workers=len(queries)) as pool:
        return list(pool.map(search, queries))


def hits(query):
    return [{"href": f"https://docs.example/{i}", "title": query} for i in range(3)]


def test_eight_parallel_calls_share_results_and_space_requests(monkeypatch):
    starts = []

    def search(query, *, region, max_results):
        assert (region, max_results) == ("us-en", 20)
        starts.append(time.monotonic())
        time.sleep(0.03)
        return hits(query)

    provider = Mock()
    provider.return_value.text.side_effect = search
    monkeypatch.setattr(finder, "DDGS", provider)
    queries = ["Engine limits", " ENGINE   limits ", "engine LIMITS", "engine limits",
               "Compiler flags", "Memory quotas", "Disk access", "Storage pricing"]
    results = simultaneous(queries)
    assert results[0] == results[1] == results[2] == results[3]
    assert len(starts) == 5
    assert all(b - a >= 0.29 for a, b in zip(starts, starts[1:]))
    results[0].clear()
    assert finder.find_results("engine limits")["results"]
    assert len(starts) == 5


def test_shared_retry_html_and_wikipedia(monkeypatch):
    provider = Mock()
    provider.return_value.text.side_effect = finder.DDGSException("rate limited")
    monkeypatch.setattr(finder, "DDGS", provider)
    jitter = Mock(return_value=0.51)
    monkeypatch.setattr(finder, "uniform", jitter)

    def get(url, **kwargs):
        request = httpx.Request("GET", url)
        if "duckduckgo" in url:
            assert kwargs["headers"]["User-Agent"]
            return httpx.Response(200, request=request, text="""
              <div class="result"><a class="result__a"
              href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fmuseum.example%2Fhistory">Ada Lovelace</a>
              <a class="result__snippet">Mathematician</a></div>""")
        assert kwargs["params"]["action"] == "opensearch"
        return httpx.Response(200, request=request, json=[
            "Ada Lovelace", ["Ada Lovelace"], [""], ["https://en.wikipedia.org/wiki/Ada_Lovelace"]])

    http = Mock(side_effect=get)
    monkeypatch.setattr(finder.httpx, "get", http)
    results = simultaneous(["Ada Lovelace"] * 8)
    assert all({r["url"] for r in rows} == {
        "https://museum.example/history", "https://en.wikipedia.org/wiki/Ada_Lovelace"
    } for rows in results)
    jitter.assert_called_once_with(0.5, 1.2)
    assert provider.return_value.text.call_count == 2
    assert http.call_count == 2


def test_retry_recovers_and_caches(monkeypatch):
    provider = Mock()
    provider.return_value.text.side_effect = [finder.DDGSException("busy"), hits("physics")]
    monkeypatch.setattr(finder, "DDGS", provider)
    monkeypatch.setattr(finder, "uniform", lambda *_: 0)
    assert len(finder.find_results("physics")["results"]) == 3
    assert finder.find_results("Physics")["results"]
    assert provider.return_value.text.call_count == 2
    finder.httpx.get.assert_not_called()


@pytest.mark.parametrize("name", ["TAVILY", "EXA"])
def test_keyed_search_precedes_free_providers(name, monkeypatch):
    monkeypatch.setenv(name + "_API_KEY", "test-secret")
    request = httpx.Request("POST", "https://example.org")
    response = httpx.Response(200, request=request, json={"results": [
        {"title": "compiler manual", "url": f"https://docs.example/{i}"} for i in range(3)]})
    post = Mock(return_value=response)
    monkeypatch.setattr(finder.httpx, "post", post)
    monkeypatch.setattr(finder, "DDGS", Mock())
    assert len(finder.find_results("compiler manual")["results"]) == 3
    assert name.lower() in post.call_args.args[0]
    assert "test-secret" in str(post.call_args.kwargs["headers"])
    finder.DDGS.assert_not_called()


def test_forty_distinct_queries_survive_a_saturated_ddgs_queue(monkeypatch):
    # Hold the real DDGS mutex while 40 workers try unrelated queries. Only
    # provider responses are simulated. The queue timeout and pacing are real.
    monkeypatch.setattr(finder, "_next_start", {})
    monkeypatch.setattr(finder, "_ddgs_lock", finder.Lock())
    def html(query, timeout):
        return list(finder._hits(hits(query)))

    monkeypatch.setattr(finder, "_ddg_html", html)
    queries = [f"product{i} pricing" for i in range(40)]
    start = time.monotonic()
    with finder._ddgs_lock:
        results = simultaneous(queries)
    assert time.monotonic() - start < 14
    assert [rows[0]["title"] for rows in results] == queries
