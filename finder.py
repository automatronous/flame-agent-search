"""Discover candidate URLs, then rank evidence independently of its source order."""

import re
from datetime import date
from time import monotonic
from urllib.parse import quote_plus, unquote, urldefrag, urljoin

import httpx
from bs4 import BeautifulSoup
from duckduckgo_search import DDGS
from duckduckgo_search.exceptions import DuckDuckGoSearchException

import reader

_ROLES = {
    "finance financial accounting": "price pricing billing cost fees revenue assets earnings annual financial investor 10k sec",
    "engineering engineer developer": "docs documentation developer api architecture limits reference sdk implementation engineering",
    "security infosec": "security isolation compliance cve advisory vulnerability encryption authentication",
    "disaster relief emergency": "emergency disaster relief shelters shelter evacuation aid alerts gov",
    "festival events": "festival lineup schedule tickets venue program events",
    "official government": "official gov agency authority public administration",
    "sales": "pricing customers case benefits plans enterprise",
}
_DATE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?:[-/.](\d{1,2})[-/.](\d{1,2}))?(?!\d)")
_SPAM = re.compile(r"\b(?:affiliate|sponsored|coupons?|listicle|advertorial|bestreviews|top\s*\d+|best\s+\d+|buying guide|reviewspam)\b")
_PRIMARY = re.compile(r"\b(?:official|documentation|docs|court opinion|original research|peer reviewed|proceedings|engineering blog|benchmark(?: methodology)?|technical report|conference)\b")


def _dates(text):
    dates = []
    for year, month, day in _DATE.findall(text):
        try:
            dates.append(date(int(year), int(month or 1), int(day or 1)))
        except ValueError:
            continue
    return dates


def _extract(response):
    base = str(response.url)
    text = response.text
    if text.lstrip().startswith(("{", "[")):
        obj = response.json()
        if isinstance(obj, dict):
            obj = obj.get("results") or obj.get("items") or obj.get("links") or []
        for row in obj:
            if isinstance(row, dict):
                link = row.get("url") or row.get("href") or row.get("link")
                if link:
                    yield (urljoin(base, link), row.get("title") or link,
                           str(row.get("snippet") or row.get("body") or "") + " " + str(row.get("date") or ""))
        return
    soup = BeautifulSoup(text, "html.parser")
    reader._sanitize(soup, set())
    for link in soup.select("a[href]"):
        href = link["href"].strip()
        if not href or href.startswith("#"):
            continue
        url = urljoin(base, href)
        if urldefrag(url)[0] == urldefrag(base)[0]:
            continue
        title = link.get_text(" ", strip=True) or link.get("title") or link.get("aria-label") or href
        parent = link.find_parent(["article", "li", "tr", "p", "div"])
        snippet = ""
        if parent and len(parent.find_all("a", limit=3)) < 3:
            snippet = parent.get_text(" ", strip=True)[:700]
            stamp = parent.find("time")
            if stamp:
                snippet += " " + stamp.get("datetime", "")
        yield url, title, snippet


def _site(url, query, account):
    start = monotonic()
    rows = []
    param = "q"
    try:
        first = reader._fetch(url, account, timeout=5)
        rows.extend(_extract(first))
        field = re.search(r"""<input\b[^>]*\bname\s*=\s*["']?(q|query|search|keyword|s)\b""",
                          first.text, re.I)
        if field:
            param = field.group(1)
    except (httpx.HTTPError, ValueError):
        pass
    if "{query}" in url:
        target = url.replace("{query}", quote_plus(query))
    else:
        target = str(httpx.URL(url).copy_set_param(param, query))
    if target != url and monotonic() - start < 9:
        try:
            response = reader._fetch(target, account, timeout=4)
            rows = list(_extract(response)) + rows
            if not rows and "<script" in response.text.lower() and monotonic() - start < 8:
                final = str(response.url)
                credentials = account if reader._origin(final) == reader._origin(url) else None
                rendered = reader._render(final, credentials, 12 - (monotonic() - start))
                rows = list(_extract(httpx.Response(200, text=rendered, request=response.request)))
        except Exception:
            # Keep any useful links from the original page on a failed refinement.
            pass
    return rows


def _web(query):
    return [(r["href"], r.get("title") or r["href"], r.get("body") or "")
            for r in DDGS(timeout=5).text(query, max_results=20) if r.get("href")]


def _rank(rows, query, role, freshness):
    today = date.today()
    terms = reader._terms(query)
    role_terms = set()
    for names, keywords in _ROLES.items():
        if reader._terms(str(role)) & set(names.split()):
            role_terms.update(keywords.split())
    max_age = freshness.get("max_age_days") if isinstance(freshness, dict) else None
    recent = max_age is not None or terms & {"latest", "newest", "recent", "current", str(today.year)}
    ranked = {}
    for index, (url, title, snippet) in enumerate(rows):
        try:
            url = urldefrag(url)[0]
            _, host, _ = reader._origin(url)
        except (ValueError, httpx.InvalidURL):
            continue
        title = reader._clean(title)[:240]
        if len(url) > 2048 or reader._unsafe(title, bool(reader._REVIEW.search(url)), set()):
            continue
        if reader._unsafe(snippet, True, set()):
            snippet = ""
        main = title + " " + unquote(url)
        text = (main + " " + snippet).casefold()
        words = reader._terms(text.replace("10-k", "10k"))
        matches = len(terms & words)
        primary = host.endswith((".gov", ".gov.uk", ".edu", ".gov.in")) or any(
            host == d or host.endswith("." + d) for d in
            ("github.com", "acm.org", "ieee.org", "nature.com", "arxiv.org", "usenix.org", "supremecourt.gov"))
        trust = 0.55 + 0.32 * primary + 0.14 * bool(_PRIMARY.search(text))
        if _SPAM.search(text) or re.search(r"affiliate|top10|best-?reviews|review-?spam", host):
            trust -= 0.52
        trust = round(min(1.0, max(0.02, trust)), 2)
        role_hits = sorted(role_terms & words)
        score = (matches + len(terms & reader._terms(main)) + trust * 6
                 + min(3, len(role_hits)) * 2)
        reasons = [f"{matches} query terms matched"]
        if role_hits:
            reasons.append("role: " + ", ".join(role_hits[:3]))
        if primary:
            reasons.append("primary domain")
        if trust < 0.4:
            reasons.append("possible promotional content")
        dates = _dates(main)
        # Prefer a full date over a year-only URL from the same edition.
        years = {d.year for d in dates}
        dates.extend(d for d in _dates(snippet) if not years or d.year in years)
        published = max(dates, default=None)
        if published:
            reasons.append(f"date signal {published.isoformat()}")
        version = ()
        if recent:
            if published:
                age = (today - published).days
                score += max(-8, 5 - max(0, age) / 150) if age >= -31 else -6
                if isinstance(max_age, (float, int)) and age > max_age:
                    score -= 10
                    reasons.append("outside freshness window")
            else:
                score -= 2
            versions = re.findall(r"\b(?:v|version[ -]*|edition[ -]*)(\d{1,4}(?:\.\d{1,4})*)\b", main, re.I)
            if versions:
                version = max(tuple(map(int, v.split("."))) for v in versions)
                score += 4 * version[0] / (version[0] + 5)
            if words & {"deprecated", "legacy", "archived", "obsolete"}:
                score -= 6
        result = {"url": url, "title": title, "date": published.isoformat() if published else None,
                  "trust": trust, "why": "; ".join(reasons)[:300]}
        priority = score, version, -index
        if url not in ranked or priority > ranked[url][0]:
            ranked[url] = priority, result
    output = {"results": []}
    for _, row in sorted(ranked.values(), key=lambda pair: pair[0], reverse=True):
        if reader._size(output) + reader._size(row) + 2 < 65536:
            output["results"].append(row)
        if len(output["results"]) == 10:
            break
    return output


def find_results(query, role=None, freshness=None, source=None, account=None) -> dict:
    url = source.get("search_url") if isinstance(source, dict) else None
    try:
        rows = _site(url, query, account) if url else _web(query)
        return _rank(rows, query, role, freshness)
    except (DuckDuckGoSearchException, httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError):
        return {"results": []}
