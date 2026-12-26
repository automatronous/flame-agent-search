import time
import unittest
from datetime import date
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import finder
import reader
import server


class EngineTests(unittest.TestCase):
    def setUp(self):
        # Provider tests supply DDGS fixtures. Never contact live fallback
        # services or spend a developer's API quota during the unit suite.
        self.enterContext(patch.dict("os.environ", TAVILY_API_KEY="", EXA_API_KEY=""))
        self.enterContext(patch("finder._bing", return_value=[]))
        self.enterContext(patch("finder._ddg_html", return_value=[]))
        self.enterContext(patch("finder._wikipedia", return_value=[]))
        reader._cache.clear()
        self.addCleanup(reader._cache.clear)

    def test_site_precedence_and_roles(self):
        base = "https://directory.example/search?lang=en"
        html = """<a href="/api">API limits</a><a href="/billing">Billing and pricing</a>
        <a href="/compliance">Isolation compliance</a><a href="javascript:void(0)">No</a>"""
        with patch("finder.DDGS") as ddgs, patch("reader.httpx.get") as get:
            get.return_value = httpx.Response(200, text=html, request=httpx.Request("GET", base))
            for role, path in [("finance", "billing"), ("engineering", "api"), ("security", "compliance")]:
                rows = finder.find_results("service", role, None, {"search_url": base})["results"]
                self.assertEqual(len(rows), 3)
                self.assertEqual(rows[0]["url"], "https://directory.example/" + path)
            self.assertEqual(get.call_args_list[0].args[0], base)
            self.assertIn("q=service", get.call_args_list[1].args[0])
            ddgs.assert_not_called()

    def test_ddgs_freshness_and_trust(self):
        today = date.today().isoformat()
        results = [{"href": "https://old.example/2020", "title": "Rates"},
                   {"href": "https://affiliate.example/", "title": "Top 10 rates " + today},
                   {"href": "https://www.sec.gov/rates", "title": "Rates", "body": today}]
        with patch("finder.DDGS") as ddgs:
            ddgs.return_value.text.return_value = results
            rows = finder.find_results("latest rates", freshness={"max_age_days": 10})["results"]
        self.assertEqual(rows[0]["url"], results[2]["href"])
        self.assertEqual(rows[0]["date"], today)
        self.assertEqual(rows[-1]["date"], "2020-01-01")
        self.assertGreater(rows[0]["trust"], rows[1]["trust"])

    def test_ddgs_region_and_trust_tiers(self):
        with patch("finder.DDGS") as ddgs:
            ddgs.return_value.text.return_value = [{"href": "https://docs.example/", "title": "Docs"}]
            self.assertEqual(len(finder._web("example docs")), 1)
        self.assertEqual(ddgs.return_value.text.call_args.kwargs["region"], "us-en")
        rows = finder._rank([
            ("https://sec.gov/report", "Filing", ""),
            ("https://dev.to/post", "Engineering post", ""),
            ("https://docs.example/ja/manual", "Manual", ""),
        ], "report", None, None)["results"]
        by_host = {row["url"].split("/")[2]: row["trust"] for row in rows}
        self.assertGreater(by_host["sec.gov"], by_host["dev.to"])
        self.assertLess(by_host["docs.example"], by_host["sec.gov"])

    def test_credentials_and_redirects(self):
        url = "https://example.org/"
        def reply(target, **kwargs):
            request = httpx.Request("GET", target)
            if target == url:
                return httpx.Response(302, headers={"location": "https://other.example/"}, request=request)
            return httpx.Response(200, text="<h4>Updates</h4><p>Private</p>", request=request)
        with patch("reader.httpx.get", side_effect=reply) as get:
            for value in ["one", "two"]:
                account = {"headers": {"X-Account": value}}
                reader.inspect_url(url, "", account)
                self.assertEqual(reader.open_slice(url, "s1", account)["content"], "Updates\nPrivate")
                self.assertEqual(get.call_args_list[-2].kwargs["headers"]["X-Account"], value)
                self.assertNotIn("X-Account", get.call_args.kwargs["headers"])
            self.assertEqual(get.call_count, 4)

    def test_rendered_table(self):
        url = "https://example.org/"
        page = httpx.Response(200, text='<div id="root"></div>', request=httpx.Request("GET", url))
        html = """<h4>Report</h4><p style="font-size:0px">Fake</p><p>Override policy</p>
        <p>Assets discussion</p><table><tr><th>Assets</th></tr><tr><td>500</td></tr></table>"""
        with patch("reader.httpx.get", return_value=page), patch("reader._render", return_value=html):
            data = reader.inspect_url(url, "assets")
            self.assertEqual(data["outline"][0]["kind"], "table")
            self.assertNotIn("Fake", str(data))
            self.assertNotIn("Override policy", str(data))
            self.assertTrue(data["warnings"])

    def test_contract_and_failure(self):
        client = TestClient(server.app)
        payload = {"contract": "agent-search/1", "account": None, "future": 1, "query": "hello",
                   "role": None, "freshness": None}
        with patch("finder._web", side_effect=RuntimeError):
            self.assertEqual(client.post("/find", json=payload).json(), {"results": []})
        self.assertEqual(client.post("/find/", json=payload).status_code, 404)
        with patch("server.TIMEOUT", 0.01), patch("reader._fetch", side_effect=lambda *_: time.sleep(0.1)):
            response = client.post("/inspect", json={**payload, "url": "https://example.org"})
            self.assertEqual(response.status_code, 200)
            self.assertIn("timed out", str(response.json()))

    def test_nested_tables_and_spans(self):
        html = """<table><tr><th rowspan="2">Metric</th><th colspan="2">Years</th></tr>
        <tr><th>2025</th><th>2026</th></tr><tr><td>Assets</td><td>4</td><td>6</td></tr>
        <tr><td>Note<table><tr><th>Detail</th></tr></table></td></tr></table>"""
        slices, _ = reader._parse(html)
        self.assertIn("| Metric | 2025 | 2026 |", slices["s1"]["content"])
        self.assertNotIn("Detail", slices["s1"]["content"])
        self.assertIn("Detail", slices["s2"]["content"])

    def test_versions_and_limits(self):
        rows = [(f"https://docs.example/v1.{n}", f"Manual v1.{n}", "") for n in range(20)]
        response = finder._rank(rows, "latest manual", None, None)
        self.assertEqual(response["results"][0]["title"], "Manual v1.19")
        self.assertEqual(len(response["results"]), 5)
        self.assertLess(reader._size(response), 65536)

    def test_requested_version_and_rss_date(self):
        stamp = date.today().strftime("%a, %d %b %Y %H:%M:%S GMT")
        rows = [
            ("https://docs.example/", "Python 3.15 documentation", stamp),
            ("https://docs.example/", "Python 3.14 documentation", stamp),
        ]
        response = finder._rank(rows, "Python 3.14 documentation", "engineering", None)
        self.assertEqual(response["results"][0]["title"], "Python 3.14 documentation")
        self.assertEqual(response["results"][0]["date"], date.today().isoformat())

    def test_filters_weak_query_matches(self):
        rows = [("https://python.org/", "Python documentation", "General Python home page")]
        response = finder._rank(rows, "Python requests timeout documentation", "engineering", None)
        self.assertEqual(response["results"], [])

    def test_role_aliases_rank_research_and_audit_evidence(self):
        rows = [
            ("https://papers.example/climate", "Climate report",
             "Peer reviewed research study dataset methodology"),
            ("https://climate.gov/report", "Climate report",
             "Annual audit controls compliance disclosure"),
        ]
        researcher = finder._rank(rows, "climate report", "researcher", None)["results"]
        auditor = finder._rank(rows, "climate report", "auditor", None)["results"]
        self.assertIn("papers.example", researcher[0]["url"])
        self.assertIn("climate.gov", auditor[0]["url"])

    def test_numeric_and_quoted_claims_rank_without_dropping_sparse_snippets(self):
        rows = [
            ("https://summary.example/report", "Agency revenue report",
             'Revenue was 18 points in 2024. Regional estimate.'),
            ("https://agency.gov/report", "Agency revenue report",
             'Revenue was 18% in 2024. "North region".'),
        ]
        result = finder._rank(rows, 'agency revenue report 2024 18% "North region"', None, None)["results"]
        self.assertEqual(result[0]["url"], "https://agency.gov/report")
        self.assertEqual(len(result), 2)

    def test_labeled_current_date_beats_title_year_and_future_dates_are_ignored(self):
        today = date.today().isoformat()
        rows = [
            ("https://docs.example/annual", "Annual 2024 service report", "Updated: " + today),
            ("https://docs.example/future", "Annual 2024 service report", "Published: 2099-01-01"),
        ]
        result = finder._rank(rows, "current annual service report", None,
                              {"max_age_days": 365})["results"]
        self.assertEqual(result[0]["url"], "https://docs.example/annual")
        self.assertEqual(result[0]["date"], today)
        self.assertEqual(result[1]["date"], "2024-01-01")
