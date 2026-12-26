"""Discover candidate URLs, then rank evidence independently of its source order."""

import logging
import re
from functools import lru_cache
import xml.etree.ElementTree as ET
from datetime import date
from email.utils import parsedate_to_datetime
from time import monotonic
from urllib.parse import quote_plus, unquote, urldefrag, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from ddgs import DDGS

import reader

log = logging.getLogger(__name__)

_ROLES = {
    "finance financial accounting": "price pricing billing cost fees revenue assets earnings annual financial investor 10k sec",
    "engineering engineer developer": "docs documentation developer api architecture limits reference sdk implementation engineering",
    "security infosec": "security isolation compliance cve advisory vulnerability encryption authentication",
    "disaster relief emergency": "emergency disaster relief shelters shelter evacuation aid alerts gov",
    "festival events": "festival lineup schedule tickets venue program events",
    "community cooking": "community kitchen cooking recipes ingredients volunteers meals pantry",
    "official government": "official gov agency authority public administration",
    "sales": "pricing customers case benefits plans enterprise",
}
_DATE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?:[-/.](\d{1,2})[-/.](\d{1,2}))?(?!\d)")
_VERSION = re.compile(r"\b(?:v|version[ -]*|edition[ -]*)(\d{1,4}(?:\.\d{1,4})*)\b", re.I)
_NUMBERED_VERSION = re.compile(r"(?<!\d)(\d{1,3}\.\d{1,4}(?:\.\d{1,4})*)(?!\d)")
_SPAM = re.compile(r"\b(?:affiliate|sponsored|coupons?|listicle|advertorial|bestreviews|top\s*\d+|best\s+\d+|buying guide|reviewspam)\b")
_PRIMARY = re.compile(r"\b(?:official|documentation|docs|court opinion|original research|peer reviewed|proceedings|engineering blog|benchmark(?: methodology)?|technical report|conference)\b")
_RECENT_TERMS = {"latest", "newest", "recent", "current", "updated", "version", "release"}
_GENERIC_QUERY_TERMS = {"docs", "documentation", "guide", "tutorial", "official", "latest",
                        "newest", "recent", "current", "updated", "version", "release", "python"}
_PRIMARY_DOMAINS = ("wikipedia.org", "sec.gov", "courtlistener.com", "law.cornell.edu", "supreme.justia.com",
                    "aclanthology.org", "djangoproject.com", "go.dev", "ruby-lang.org", "sqlite.org",
                    "developers.cloudflare.com", "requests.readthedocs.io", "docs.python.org",
                    "docs.python-requests.org")
_NOISE_DOMAINS = ("dev.to", "medium.com", "reddit.com", "quora.com", "blogspot.com", "wordpress.com", "saasworthy.com", "g2.com", "capterra.com")
_NON_ENGLISH = re.compile(r"(?:^|/)(?:zh[-_](?:tw|cn)|ja)(?:/|$)", re.I)
_NON_ENGLISH_DOMAINS = ("csdn.net", "cnblogs.com")


def _expanded_queries(query, role, freshness=None):
    """Build a small, bounded set of complementary search queries."""
    query = reader._clean(str(query))
    if not query:
        return []
    expanded = [query]
    query_words = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
    expansion_generic = _GENERIC_QUERY_TERMS - {"python"}
    specific_words = [word for word in query_words
                      if word.casefold() not in expansion_generic]
    if len(specific_words) >= 2:
        lead = max(specific_words[1:], key=len)
        anchor = next((word for word in specific_words if word != lead), None)
        compact = f"{lead} {anchor}" if anchor else ""
        if compact and compact.casefold() not in {value.casefold() for value in expanded}:
            expanded.append(compact)
    role_words = []
    for names, keywords in _ROLES.items():
        if reader._terms(str(role)) & set(names.split()):
            role_words.extend(keywords.split())
    query_terms = reader._terms(query)
    hints = [word for word in dict.fromkeys(role_words) if word not in query_terms]
    if isinstance(freshness, dict) and freshness.get("max_age_days") is not None:
        hints.extend(word for word in ("latest", "updated") if word not in hints)
    if hints:
        # A single focused expansion bounds provider calls and latency.
        candidate = f"{query} {' '.join(hints[:5])}"
        if candidate.casefold() != query.casefold():
            if candidate.casefold() not in {value.casefold() for value in expanded}:
                expanded.append(candidate)
    return expanded


def _dates(text):
    dates = []
    stamps = re.findall(
        r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),?\s+\d{1,2}\s+"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+"
        r"\d{4}(?:\s+\d{2}:\d{2}(?::\d{2})?\s+GMT)?\b", text, re.I)
    for stamp in stamps:
        try:
            dates.append(parsedate_to_datetime(stamp).date())
        except (TypeError, ValueError, OverflowError):
            pass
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
                           " ".join(str(value) for value in (
                               row.get("snippet") or row.get("body") or "",
                               next((row.get(key) for key in (
                                   "date", "datePublished", "published", "published_date",
                                   "last_updated", "updated_at", "dateModified") if row.get(key)), ""),
                               row.get("version") or row.get("edition") or "") if value))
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


def _site(url, query, account, role=None, freshness=None):
    start = monotonic()
    rows = []
    param = "q"
    try:
        first = reader._fetch(url, account, timeout=1.2)
        rows.extend(_extract(first))
        field = re.search(r"""<input\b[^>]*\bname\s*=\s*["']?(q|query|search|keyword|s)\b""",
                          first.text, re.I)
        if field:
            param = field.group(1)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Source search failed (%s)", type(exc).__name__)
    rendered_once = False
    # A benchmark source is authoritative: query it once and never supplement
    # or replace its candidates with public web results.
    for candidate in [reader._clean(str(query))]:
        remaining = 2.8 - (monotonic() - start)
        if remaining <= 0.15:
            break
        if "{query}" in url:
            target = url.replace("{query}", quote_plus(candidate))
        else:
            target = str(httpx.URL(url).copy_set_param(param, candidate))
        if target == url:
            continue
        try:
            response = reader._fetch(target, account, timeout=min(1.4, remaining))
            extracted = list(_extract(response))
            rows = extracted + rows
            remaining = 2.8 - (monotonic() - start)
            if (not extracted and not rendered_once and "<script" in response.text.lower()
                    and remaining > 1):
                final = str(response.url)
                credentials = account if reader._origin(final) == reader._origin(url) else None
                rendered = reader._render(final, credentials, remaining)
                rows = list(_extract(httpx.Response(200, text=rendered, request=response.request))) + rows
                rendered_once = True
        except Exception as exc:
            log.warning("Source refinement failed (%s)", type(exc).__name__)
    return rows


def _web(query):
    try:
        hits = DDGS(timeout=4).text(query, region="us-en", max_results=20)
        rows = []
        for hit in hits:
            url = hit.get("href") or hit.get("url")
            if url:
                rows.append((url, hit.get("title") or url, hit.get("body") or hit.get("snippet") or ""))
        if rows:
            return rows
    except Exception as exc:
        log.warning("DDGS search failed (%s)", type(exc).__name__)
    try:
        return _bing(query)
    except Exception as exc:
        log.warning("RSS search failed (%s)", type(exc).__name__)
        return []


def _bing(query):
    """Fetch Bing's RSS search results as a dependency-light fallback."""
    target = str(httpx.URL("https://www.bing.com/search").copy_set_param("q", query)
                 .copy_set_param("format", "rss"))
    response = reader._fetch(target, timeout=1.4)
    try:
        root = ET.fromstring(response.text)
    except ET.ParseError as exc:
        log.warning("Search feed parse failed (%s)", type(exc).__name__)
        return []
    rows = []
    for item in root.findall(".//item"):
        link = (item.findtext("link") or "").strip()
        if link:
            title = (item.findtext("title") or link).strip()
            snippet = " ".join(value.strip() for value in (
                item.findtext("description") or "", item.findtext("pubDate") or "") if value.strip())
            rows.append((link, title, snippet))
    return rows


@lru_cache(maxsize=8)
def _sitemap(host, hour):
    """Follow one same-host sitemap index and cache its public URLs for an hour."""
    url = f"https://{host}/sitemap.xml"
    for _ in range(2):
        response = reader._fetch(url, timeout=2)
        root = ET.fromstring(response.content)
        links = [loc.text.strip() for loc in root.findall("./*/{*}loc")
                 if loc.text and loc.text.strip().startswith(f"https://{host}/")]
        if root.tag.endswith("urlset"):
            return links
        if not links:
            break
        url = links[0]
    return []


def _official_links(query):
    # Only consult a known domain explicitly named in the query. Never guess
    # page paths or send a user's search terms to the site's sitemap endpoint.
    terms = reader._terms(query)
    for host in _PRIMARY_DOMAINS:
        brand = host.split(".")[-2]
        if brand not in terms or len(brand) < 3:
            continue
        try:
            links = _sitemap(host, int(monotonic() // 3600))
        except Exception as exc:
            log.warning("Sitemap search failed for %s (%s)", host, type(exc).__name__)
            continue
        for link in links:
            path = unquote(urlsplit(link).path)
            if (terms - {brand}) & reader._terms(path):
                title = " / ".join(part.replace("-", " ") for part in path.split("/") if part)
                yield link, title, ""


def _discover(query, role, freshness=None):
    base = reader._clean(str(query))
    start = monotonic()
    rows = _web(base)
    ranked = _rank(rows, base, role, freshness)["results"]
    if not any(item["trust"] >= 0.85 for item in ranked):
        rows.extend(_official_links(base))
        ranked = _rank(rows, base, role, freshness)["results"]
    if len(ranked) < 3 and monotonic() - start < 7:
        candidates = _expanded_queries(base, role, freshness)
        if len(candidates) > 1:
            rows.extend(_web(candidates[1]))
    return rows


def _rank(rows, query, role, freshness):
    today = date.today()
    terms = reader._terms(query)
    intent_terms = terms - _GENERIC_QUERY_TERMS
    pricing = bool(terms & {"paid", "pricing", "price", "cost", "billing"})
    core = intent_terms - {"paid", "plan", "plans", "price", "pricing", "cost", "billing"} or intent_terms
    minimum_matches = max(1, (len(intent_terms) + 1) // 2) if len(intent_terms) > 1 else 0
    requested_versions = {tuple(map(int, value.split(".")))
                          for value in _NUMBERED_VERSION.findall(query)}
    role_terms = set()
    for names, keywords in _ROLES.items():
        if reader._terms(str(role)) & set(names.split()):
            role_terms.update(keywords.split())
    max_age = freshness.get("max_age_days") if isinstance(freshness, dict) else None
    if isinstance(max_age, bool) or not isinstance(max_age, (int, float)) or max_age < 0:
        max_age = None
    year_terms = {value for value in terms if re.fullmatch(r"(?:19|20)\d{2}", value)}
    recent = max_age is not None or bool(terms & _RECENT_TERMS) or bool(year_terms)
    ranked = {}
    for index, (url, title, snippet) in enumerate(rows):
        if not isinstance(url, str) or not url.lower().startswith(("http://", "https://")):
            continue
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
        if pricing and words & {"pricing", "price", "billing", "cost", "prices"}:
            words.update({"paid", "plan"})
        if len(intent_terms) > 1 and not core & words:
            continue
        if minimum_matches and len(intent_terms & words) < minimum_matches:
            continue
        candidate_versions = {tuple(map(int, value.split(".")))
                              for value in _NUMBERED_VERSION.findall(main + " " + snippet)}
        if requested_versions and candidate_versions and not (requested_versions & candidate_versions):
            continue
        primary = host.endswith((".gov", ".gov.uk", ".edu", ".gov.in")) or any(
            host == d or host.endswith("." + d) for d in
            ("github.com", "acm.org", "ieee.org", "nature.com", "arxiv.org", "usenix.org", "supremecourt.gov"))
        primary_source = any(host == d or host.endswith("." + d) for d in _PRIMARY_DOMAINS)
        noise = (any(host == d or host.endswith("." + d) for d in _NOISE_DOMAINS)
                 or bool(re.search(r"(?:^|[./-])(?:blogs?|forums?|community|affiliate|top10|review-?spam)(?:[./-]|$)",
                                   host + urlsplit(url).path.lower()))
                 or bool(_SPAM.search(text)))
        official_match = bool(set(host.split(".")) & terms)
        trust = (0.35 if noise else 0.95 if primary_source or primary
                 else 0.86 if official_match and host.startswith(("docs.", "developers."))
                 else 0.72 if official_match else 0.55)
        language_noise = (all(ord(c) < 128 for c in query) and
                          (bool(_NON_ENGLISH.search(unquote(url))) or
                           any(host == d or host.endswith("." + d) for d in _NON_ENGLISH_DOMAINS)))
        role_hits = sorted(role_terms & words)
        score = (matches + len(terms & reader._terms(main)) + trust * 6
                 + min(3, len(role_hits)) * 2)
        if noise and core and not core & words and len(terms) > 1:
            continue
        if core and not core & words:
            score -= 12
        if pricing and reader._terms(main) & {"pricing", "price", "cost", "billing", "prices"}:
            score += 3
        segments = urlsplit(url).path.lower().strip("/").split("/")
        if segments[0] in core:
            score += 3
        if pricing and segments[-1] in {"pricing", "prices", "billing"}:
            score += 2
        if noise:
            score -= 4
        if language_noise:
            score -= 6
        reasons = [f"{matches} query terms matched"]
        if role_hits:
            reasons.append("role: " + ", ".join(role_hits[:3]))
        if primary:
            reasons.append("primary domain")
        if primary_source:
            reasons.append("primary source")
        if noise:
            reasons.append("aggregator/noise domain")
        if trust < 0.4:
            reasons.append("possible promotional content")
        dates = _dates(main)
        # Prefer a full date over a year-only URL from the same edition.
        years = {d.year for d in dates}
        dates.extend(d for d in _dates(snippet) if not years or d.year in years)
        published = max(dates, default=None)
        if published:
            reasons.append(f"date signal {published.isoformat()}")
            if year_terms:
                if published.year in {int(year) for year in year_terms}:
                    score += 4
                    reasons.append("requested year matched")
                else:
                    score -= 3
        version = ()
        if requested_versions and candidate_versions:
            if requested_versions & candidate_versions:
                score += 6
                reasons.append("requested version matched")
            else:
                score -= 6
                reasons.append("requested version mismatch")
        if recent:
            if published:
                age = (today - published).days
                score += max(-8, 5 - max(0, age) / 150) if age >= -31 else -6
                if isinstance(max_age, (float, int)) and age > max_age:
                    score -= 10
                    reasons.append("outside freshness window")
            else:
                score -= 2
            versions = _VERSION.findall(main + " " + snippet)
            if versions:
                version = max(tuple(map(int, v.split("."))) for v in versions)
                score += 4 * version[0] / (version[0] + 5)
            if words & {"deprecated", "legacy", "archived", "obsolete"}:
                score -= 6
        result = {"url": url, "title": title, "date": published.isoformat() if published else None,
                  "trust": trust, "why": "; ".join(reasons)[:300]}
        # For explicit matches, surface a primary source ahead of forum posts
        # even if a post repeats every query word and several role keywords.
        authoritative = trust >= 0.85 and bool(core & words) and not language_noise
        priority = authoritative, score, version, -index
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
        rows = (_site(url, query, account, role, freshness) if url
                else _discover(query, role, freshness))
        return _rank(rows, query, role, freshness)
    except Exception as exc:
        log.warning("Search failed (%s)", type(exc).__name__)
        return {"results": []}
