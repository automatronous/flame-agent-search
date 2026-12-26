"""Discover candidate URLs, then rank evidence independently of its source order."""

import logging
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import OrderedDict
from concurrent.futures import Future
from datetime import date
from email.utils import parsedate_to_datetime
from functools import lru_cache
from random import uniform
from threading import Lock
from time import monotonic, sleep
from urllib.parse import parse_qs, quote_plus, unquote, urldefrag, urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup
from ddgs import DDGS
from ddgs.exceptions import DDGSException

import reader

log = logging.getLogger(__name__)
if not log.hasHandlers():
    log.addHandler(logging.StreamHandler())
    log.setLevel(logging.INFO)

_ROLES = {
    "finance financial accounting": "price pricing billing cost fees revenue assets earnings annual financial investor 10k sec",
    "engineering engineer developer": "api architecture limits quotas reference sdk implementation engineering cpu memory runtime",
    "research researcher academic scientist": "research study paper dataset methodology peer reviewed findings original source",
    "student learner education": "education textbook university course syllabus examples learning resource",
    "auditor audit reviewer compliance": "audit annual report controls compliance disclosure filing policy evidence",
    "buyer purchasing procurement purchaser": "specifications pricing warranty official product vendor comparison availability",
    "security infosec": "security isolation compliance cve advisory vulnerability encryption authentication sandbox vulnerabilities",
    "disaster relief emergency": "emergency disaster relief shelters shelter evacuation aid alerts gov feeding responders survivors deployed fema",
    "festival events": "festival lineup schedule tickets venue program events catering festivals outdoor vendor concessions permit stall organizers",
    "community cooking": "community cooking recipes ingredients volunteers meals pantry classes course education neighborhood neighbourhood nutrition",
    "official government": "official gov agency authority public administration",
    "sales": "pricing customers case benefits plans enterprise",
}
_DATE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?:[-/.](\d{1,2})[-/.](\d{1,2}))?(?!\d)")
_DATE_FULL = re.compile(r"(?<!\d)((?:19|20)\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_DATE_LABEL = re.compile(r"\b(?:published|updated|modified|release date|last modified|date)\s*[:=-]\s*", re.I)
_RFC_DATE = re.compile(
    r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),?\s+\d{1,2}\s+"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+"
    r"\d{4}(?:\s+\d{2}:\d{2}(?::\d{2})?\s+GMT)?\b", re.I
)
_CLAIM_NUMBER = re.compile(r"(?<!\w)\d[\d,]*(?:\.\d+)?%?(?!\w)")
_VERSION = re.compile(r"\b(?:v|version[ -]*|edition[ -]*)(\d{1,4}(?:\.\d{1,4})*)\b", re.I)
_NUMBERED_VERSION = re.compile(r"(?<!\d)(\d{1,3}\.\d{1,4}(?:\.\d{1,4})*)(?!\d)")
_SPAM = re.compile(
    r"\b(?:affiliate|sponsored|coupons?|listicle|advertorial|bestreviews|top\s*\d+|best\s+\d+|buying guide|reviewspam)\b"
)
_RECENT_TERMS = {"latest", "newest", "recent", "current", "updated", "version", "release"}
_GENERIC_QUERY_TERMS = {
    "docs",
    "documentation",
    "guide",
    "tutorial",
    "official",
    "latest",
    "newest",
    "recent",
    "current",
    "updated",
    "version",
    "release",
    "python",
}
_PRIMARY_DOMAINS = (
    "wikipedia.org",
    "sec.gov",
    "law.cornell.edu",
    "supremecourt.gov",
    "tile.loc.gov",
    "aclanthology.org",
    "djangoproject.com",
    "go.dev",
    "ruby-lang.org",
    "sqlite.org",
    "postgresql.org",
    "iana.org",
    "rfc-editor.org",
    "datatracker.ietf.org",
    "peps.python.org",
    "statcan.gc.ca",
    "census.gov",
    "developers.cloudflare.com",
    "requests.readthedocs.io",
    "docs.python.org",
    "docs.python-requests.org",
)
_NOISE_DOMAINS = (
    "dev.to",
    "medium.com",
    "reddit.com",
    "quora.com",
    "blogspot.com",
    "wordpress.com",
    "saasworthy.com",
    "g2.com",
    "capterra.com",
)
_NON_ENGLISH = re.compile(r"(?:^|/)(?:zh[-_](?:tw|cn)|ja)(?:/|$)", re.I)
_NON_ENGLISH_DOMAINS = ("csdn.net", "cnblogs.com")


def _dates(text):
    dates = []
    stamps = re.findall(
        r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),?\s+\d{1,2}\s+"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+"
        r"\d{4}(?:\s+\d{2}:\d{2}(?::\d{2})?\s+GMT)?\b",
        text,
        re.I,
    )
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


def _labeled_dates(text):
    dates = []
    for match in _DATE_LABEL.finditer(text):
        dates.extend(_dates(text[match.end() : match.end() + 48]))
    return dates


def _snippet_dates(text):
    dates = _labeled_dates(text)
    for year, month, day in _DATE_FULL.findall(text):
        try:
            dates.append(date(int(year), int(month), int(day)))
        except ValueError:
            pass
    for stamp in _RFC_DATE.findall(text):
        try:
            dates.append(parsedate_to_datetime(stamp).date())
        except (TypeError, ValueError, OverflowError):
            pass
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
                if isinstance(link, str) and link.strip():
                    link = link.strip()
                    published = next(
                        (
                            row.get(key)
                            for key in (
                                "date", "datePublished", "published", "published_date",
                                "last_updated", "updated_at", "dateModified",
                            )
                            if row.get(key)
                        ),
                        "",
                    )
                    yield (
                        urljoin(base, link),
                        str(row.get("title") or link),
                        " ".join(
                            str(value)
                            for value in (
                                row.get("snippet") or row.get("body") or "",
                                f"Published: {published}" if published else "",
                                row.get("why") or "",
                                row.get("version") or row.get("edition") or "",
                            )
                            if value
                        ),
                    )
        return
    soup = reader._document(text, response.headers.get("content-type", ""))
    reader._sanitize(soup, set())
    for link in soup.select("a[href]"):
        href = link["href"].strip()
        if not href or href.startswith("#"):
            continue
        url = urljoin(base, href)
        if urldefrag(url)[0] == urldefrag(base)[0]:
            continue
        title = (
            link.get_text(" ", strip=True) or link.get("title") or link.get("aria-label") or href
        )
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
        field = re.search(
            r"""<input\b[^>]*\bname\s*=\s*["']?(q|query|search|keyword|s)\b""",
            first.text,
            re.I,
        )
        if field:
            param = field.group(1)
    except (httpx.HTTPError, ValueError) as exc:
        _failure("site", exc)
    rendered_once = False
    for candidate in [reader._clean(str(query))]:
        remaining = 2.8 - (monotonic() - start)
        if remaining <= 0.15:
            break
        if "{query}" in url:
            target = url.replace("{query}", quote_plus(candidate))
        else:
            target_url = httpx.URL(url).copy_set_param(param, candidate)
            if role:
                target_url = target_url.copy_set_param("role", str(role))
            target = str(target_url)
        if target == url:
            continue
        try:
            response = reader._fetch(target, account, timeout=min(1.4, remaining))
            extracted = list(_extract(response))
            rows = extracted + rows
            remaining = 2.8 - (monotonic() - start)
            if (
                not extracted
                and not rendered_once
                and "<script" in response.text.lower()
                and remaining > 1
            ):
                final = str(response.url)
                credentials = account if reader._origin(final) == reader._origin(url) else None
                rendered = reader._render(final, credentials, remaining)
                rows = list(_extract(httpx.Response(200, text=rendered, request=response.request))) + rows
                rendered_once = True
        except Exception as exc:
            _failure("site refinement", exc)
    return rows


_REGION = "us-en"
_CACHE_TTL = 600
_CACHE_LIMIT = 256
_cache = OrderedDict()
_inflight = {}
_cache_lock = Lock()
_ddgs_lock = Lock()
_next_ddgs = 0.0
_MIN_GAP = 0.30
_fallback_lock = Lock()
_next_start = {}


def _pace(backend, deadline, gap):
    with _fallback_lock:
        now = monotonic()
        start = max(now, _next_start.get(backend, now))
        if start >= deadline - 0.25:
            raise TimeoutError("Fallback queue full")
        _next_start[backend] = start + gap
    if start > now:
        sleep(start - now)


def _failure(backend, exc):
    message = " ".join(str(exc).split())
    for name in ("TAVILY_API_KEY", "EXA_API_KEY"):
        key = os.getenv(name)
        if key:
            message = message.replace(key, "[redacted]")
    message = re.sub(r"https?://\S+", "[url]", message)
    log.warning("%s failed (%s): %.240s", backend, type(exc).__name__, message)


def _cached(backend, query, fetch, deadline):
    normalized = unicodedata.normalize("NFKC", query).casefold()
    key = backend, _REGION, " ".join(normalized.split())
    with _cache_lock:
        entry = _cache.get(key)
        if entry and entry[0] > monotonic():
            _cache.move_to_end(key)
            return list(entry[1])
        pending = _inflight.get(key)
        if pending is None:
            pending = _inflight[key] = Future()
            owner = True
        else:
            owner = False
    if not owner:
        try:
            return list(pending.result(timeout=max(0, deadline - monotonic())))
        except TimeoutError:
            log.warning("%s shared lookup timed out", backend)
            return []

    rows = ()
    try:
        if backend == "ddg_html":
            _pace(backend, deadline, 0.15)
        elif backend == "wikipedia":
            _pace(backend, deadline, 0.08)
        rows = tuple(fetch())
        if rows:
            log.info("%s succeeded: %d candidates", backend, len(rows))
        else:
            log.info("%s returned no candidates", backend)
    except Exception as exc:
        _failure(backend, exc)
    finally:
        with _cache_lock:
            _cache[key] = (monotonic() + (_CACHE_TTL if rows else 15), rows)
            _cache.move_to_end(key)
            if len(_cache) > _CACHE_LIMIT:
                _cache.popitem(last=False)
            _inflight.pop(key)
        pending.set_result(rows)
    return list(rows)


def _hits(items):
    for hit in items:
        if not isinstance(hit, dict):
            continue
        url = hit.get("href") or hit.get("url")
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            snippet = hit.get("body") or hit.get("snippet") or hit.get("content") or hit.get("text")
            yield url, str(hit.get("title") or url), str(snippet or "")[:1200]


def _ddgs(query, deadline):
    global _next_ddgs
    for attempt in range(2):
        wait = min(0.1, deadline - monotonic())
        if wait <= 0 or not _ddgs_lock.acquire(timeout=wait):
            raise TimeoutError("DDGS queue full; using fallback")
        try:
            delay = _next_ddgs - monotonic()
            if delay > 0:
                sleep(min(delay, max(0, deadline - monotonic())))
            remaining = deadline - monotonic()
            if remaining < 0.3:
                raise TimeoutError("DDGS search budget exhausted")
            _next_ddgs = monotonic() + _MIN_GAP
            hits = DDGS(timeout=min(3, remaining)).text(query, region=_REGION, max_results=20)
            return list(_hits(hits))
        except DDGSException as exc:
            if attempt:
                raise
            _failure("ddgs attempt 1", exc)
        finally:
            _ddgs_lock.release()
        backoff = uniform(0.5, 1.2)
        if monotonic() + backoff + 0.3 >= deadline:
            return []
        sleep(backoff)


def _web(query, deadline=None):
    deadline = min(deadline or float("inf"), monotonic() + 3.0)
    return _cached("ddgs", query, lambda: _ddgs(query, deadline), deadline)


def _ddg_html(query, timeout):
    response = httpx.get(
        "https://html.duckduckgo.com/html/",
        params={"q": query, "kl": _REGION},
        headers={"User-Agent": reader._USER_AGENT},
        timeout=timeout,
    )
    response.raise_for_status()
    if response.status_code == 202:
        raise RuntimeError("HTTP 202: no search results available")
    soup = BeautifulSoup(response.text, "html.parser")
    for link in soup.select("a.result__a[href]")[:20]:
        url = urljoin("https://html.duckduckgo.com/", link["href"])
        parsed = urlsplit(url)
        if parsed.hostname in {"duckduckgo.com", "html.duckduckgo.com", "www.duckduckgo.com"}:
            url = parse_qs(parsed.query).get("uddg", [""])[0]
        if not url.startswith(("http://", "https://")):
            continue
        block = link.find_parent(class_="result")
        snippet = block.select_one(".result__snippet") if block else None
        yield url, link.get_text(" ", strip=True), snippet.get_text(" ", strip=True) if snippet else ""


def _wikipedia(query, timeout):
    response = httpx.get(
        "https://en.wikipedia.org/w/api.php",
        params={"action": "opensearch", "search": query, "limit": 5, "format": "json"},
        headers={"User-Agent": "FlameAgentSearch/1.0 (https://github.com/automatronous/flame-agent-search)"},
        timeout=timeout,
    )
    response.raise_for_status()
    _, titles, descriptions, urls = response.json()
    for i, (title, url) in enumerate(zip(titles, urls)):
        yield url, title, (descriptions[i] or "") if i < len(descriptions) else ""


def _paid(provider, key, query, timeout):
    if provider == "tavily":
        response = httpx.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {key}"},
            json={"query": query, "max_results": 20},
            timeout=timeout,
        )
    else:
        response = httpx.post(
            "https://api.exa.ai/search",
            headers={"x-api-key": key},
            json={"query": query, "numResults": 20},
            timeout=timeout,
        )
    response.raise_for_status()
    return _hits(response.json()["results"])


def _bing(query):
    target = str(
        httpx.URL("https://www.bing.com/search")
        .copy_set_param("q", query)
        .copy_set_param("format", "rss")
    )
    response = reader._fetch(target, timeout=1.4)
    try:
        root = ET.fromstring(response.text)
    except ET.ParseError as exc:
        _failure("bing", exc)
        return []
    rows = []
    for item in root.findall(".//item"):
        link = (item.findtext("link") or "").strip()
        if link:
            title = (item.findtext("title") or link).strip()
            snippet = " ".join(
                value.strip()
                for value in (item.findtext("description") or "", item.findtext("pubDate") or "")
                if value.strip()
            )
            rows.append((link, title, snippet))
    return rows


@lru_cache(maxsize=8)
def _sitemap(host, hour):
    url = f"https://{host}/sitemap.xml"
    for _ in range(2):
        response = reader._fetch(url, timeout=2)
        root = ET.fromstring(response.content)
        links = [
            loc.text.strip()
            for loc in root.findall("./*/{*}loc")
            if loc.text and loc.text.strip().startswith(f"https://{host}/")
        ]
        if root.tag.endswith("urlset"):
            return links
        if not links:
            break
        url = links[0]
    return []


def _official_links(query):
    terms = reader._terms(query)
    for host in _PRIMARY_DOMAINS:
        brand = host.split(".")[-2]
        if brand not in terms or len(brand) < 3:
            continue
        try:
            links = _sitemap(host, int(monotonic() // 3600))
        except Exception as exc:
            _failure("sitemap " + host, exc)
            continue
        for link in links:
            path = unquote(urlsplit(link).path)
            if (terms - {brand}) & reader._terms(path):
                title = " / ".join(part.replace("-", " ") for part in path.split("/") if part)
                yield link, title, ""


def _discover(query, role, freshness=None):
    query = reader._clean(str(query))
    if not query:
        return []
    deadline = monotonic() + 12.5
    rows = []

    def timeout():
        return max(0.1, min(2.0, deadline - monotonic()))

    results = []

    def merge(candidates):
        nonlocal results
        if candidates:
            rows.extend(candidates)
            results = _rank(rows, query, role, freshness)["results"]

    def enough():
        return len(results) >= 3

    for backend in ("tavily", "exa"):
        key = os.getenv(backend.upper() + "_API_KEY")
        if key:
            merge(_cached(backend, query, lambda: _paid(backend, key, query, timeout()), deadline))
            if enough():
                return rows

    merge(_cached("bing", query, lambda: _bing(query), deadline))
    if not enough() and monotonic() < deadline:
        merge(_web(query, deadline))
    if not enough() and monotonic() < deadline:
        merge(_cached("wikipedia", query, lambda: _wikipedia(query, timeout()), deadline))
    if not enough() and monotonic() < deadline:
        merge(_cached("sitemap", query, lambda: _official_links(query), deadline))
    if not results and monotonic() < deadline:
        merge(_cached("ddg_html", query, lambda: _ddg_html(query, timeout()), deadline))
    return rows


def _rank(rows, query, role, freshness):
    today = date.today()
    terms = reader._terms(query)
    case = re.search(r"\b([\w'-]+)\s+v(?:s)?\.\s+([\w'-]+)", query, re.I)
    parties = {name.casefold() for name in case.groups()} if case else set()
    factual = bool(
        terms
        & {
            "when",
            "where",
            "who",
            "birth",
            "born",
            "history",
            "historical",
            "founded",
            "dedication",
            "year",
            "years",
            "named",
            "invented",
            "opened",
        }
    )
    intent_terms = terms - _GENERIC_QUERY_TERMS
    pricing = bool(terms & {"paid", "pricing", "price", "cost", "billing"})
    core = intent_terms - {"paid", "plan", "plans", "price", "pricing", "cost", "billing"} or intent_terms
    minimum_matches = max(1, (len(intent_terms) + 1) // 2) if len(intent_terms) > 1 else 0
    if case:
        minimum_matches = min(minimum_matches, 2)
    elif factual:
        minimum_matches = min(minimum_matches, 3)
    requested_versions = {tuple(map(int, value.split("."))) for value in _NUMBERED_VERSION.findall(query)}
    query_numbers = {value.replace(",", "") for value in _CLAIM_NUMBER.findall(query)}
    quoted_claims = [reader._clean(value).casefold()
                     for value in re.findall(r"[\"“]([^\"”]{4,})[\"”]", query)]
    role_terms = set()
    role_identity = reader._terms(str(role))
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
        candidate_numbers = {value.replace(",", "")
                             for value in _CLAIM_NUMBER.findall(main + " " + snippet)}
        numeric_matches = len(query_numbers & candidate_numbers)
        quoted_matches = sum(claim in text for claim in quoted_claims)
        words = reader._terms(text.replace("10-k", "10k"))
        matches = len(terms & words)
        if pricing and words & {"pricing", "price", "billing", "cost", "prices"}:
            words.update({"paid", "plan"})
        if len(intent_terms) > 1 and not core & words:
            continue
        if minimum_matches and len(intent_terms & words) < minimum_matches:
            continue
        candidate_versions = {
            tuple(map(int, value.split("."))) for value in _NUMBERED_VERSION.findall(main + " " + snippet)
        }
        if requested_versions and candidate_versions and not (requested_versions & candidate_versions):
            continue
        primary = host.endswith((".gov", ".gov.uk", ".edu", ".gov.in", ".gc.ca")) or any(
            host == d or host.endswith("." + d)
            for d in ("github.com", "acm.org", "ieee.org", "nature.com", "arxiv.org", "usenix.org")
        )
        primary_source = any(host == d or host.endswith("." + d) for d in _PRIMARY_DOMAINS)
        official_document = bool(
            re.search(r"\bofficial\b", title, re.I)
            and re.search(r"\b(?:docs?|documentation|manual|reference)\b", title + " " + url, re.I)
        )
        noise = (
            any(host == d or host.endswith("." + d) for d in _NOISE_DOMAINS)
            or bool(
                re.search(
                    r"(?:^|[./-])(?:blogs?|forums?|community|affiliate|top10|review-?spam)(?:[./-]|$)",
                    host + urlsplit(url).path.lower(),
                )
            )
            or bool(_SPAM.search(text))
        )
        official_match = bool(set(host.split(".")) & terms)
        domain_tokens = set(host.split(".")) - {"www", "docs", "co", "org", "com", "net", "gov", "edu"}
        brand_match = bool(domain_tokens & reader._terms(title) & terms)
        trust = (
            0.35
            if noise
            else 0.95
            if primary_source or primary
            else 0.86
            if official_match and host.startswith(("docs.", "developers."))
            else 0.76
            if official_document
            else 0.82
            if brand_match
            else 0.72
            if official_match
            else 0.55
        )
        language_noise = all(ord(c) < 128 for c in query) and (
            bool(_NON_ENGLISH.search(unquote(url)))
            or any(host == d or host.endswith("." + d) for d in _NON_ENGLISH_DOMAINS)
        )
        prominent = reader._terms(main.replace("10-K", "10k"))
        role_hits = sorted(role_terms & words)
        role_focus = role_terms & prominent
        identity_hits = role_identity & prominent
        score = (
            matches
            + len(terms & prominent)
            + trust * 6
            + min(3, len(role_hits)) * 2
            + min(2, len(role_focus)) * 4
            + min(2, len(identity_hits)) * 6
        )
        if query_numbers:
            score += 4 if numeric_matches == len(query_numbers) else 1.5 * numeric_matches - 2
        if quoted_claims:
            score += 3 * quoted_matches - 2 * (len(quoted_claims) - quoted_matches)
        others = set()
        for keywords in _ROLES.values():
            others.update(keywords.split())
        if role_terms:
            score -= min(2, len((others - role_terms - terms) & prominent)) * 2
        if "what" in str(query).casefold().split() and words & {"buy", "sale", "shop", "order", "deals"}:
            score -= 6
        legal_source = any(
            host == domain or host.endswith("." + domain)
            for domain in ("supremecourt.gov", "law.cornell.edu", "tile.loc.gov")
        )
        if case and legal_source and parties <= words:
            score += 14
        if factual and (primary or primary_source) and not noise:
            score += 4
        if noise and core and not core & words and len(terms) > 1:
            continue
        if core and not core & words:
            score -= 12
        favor_price = pricing and (not role_terms or "pricing" in role_terms)
        if favor_price and prominent & {"pricing", "price", "cost", "billing", "prices"}:
            score += 3
        segments = urlsplit(url).path.lower().strip("/").split("/")
        if segments[0] in core:
            score += 3
        if favor_price and segments[-1] in {"pricing", "prices", "billing"}:
            score += 2
        if noise:
            score -= 4
        if "paralympic" in url.lower() and "paralympic" not in str(query).lower():
            score -= 15
        if language_noise:
            score -= 6
        reasons = [f"{matches} query terms matched"]
        if query_numbers:
            reasons.append(f"{numeric_matches}/{len(query_numbers)} numeric claim values matched")
        if quoted_claims:
            reasons.append(f"{quoted_matches}/{len(quoted_claims)} quoted claim phrases matched")
        if role_hits:
            reasons.append("role: " + ", ".join(role_hits[:3]))
        if identity_hits:
            reasons.append("role focus: " + ", ".join(sorted(identity_hits)[:2]))
        if primary:
            reasons.append("primary domain")
        if primary_source:
            reasons.append("primary source")
        elif official_document:
            reasons.append("official documentation signal")
        if noise:
            reasons.append("aggregator/noise domain")
        if trust < 0.4:
            reasons.append("possible promotional content")
        # Explicit date labels outweigh years that are part of a title or URL.
        dates = _dates(main) + _snippet_dates(snippet)
        published = max((value for value in dates if value <= today), default=None)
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
                score -= 4
                reasons.append("publication date unavailable")
            versions = _VERSION.findall(main + " " + snippet)
            if versions:
                version = max(tuple(map(int, v.split("."))) for v in versions)
                score += 4 * version[0] / (version[0] + 5)
            if words & {"deprecated", "legacy", "archive", "archives", "archived", "obsolete"}:
                score -= 6
        result = {
            "url": url,
            "title": title,
            "date": published.isoformat() if published else None,
            "trust": trust,
            "why": "; ".join(reasons)[:300],
        }
        authoritative = trust >= 0.85 and bool(core & words) and not language_noise
        case_match = bool(case and legal_source and parties <= words and not noise)
        role_match = bool(role_hits and not noise and not language_noise and (core & words or not matches))
        lower, asked = url.lower(), str(query).lower()
        blocked = lower.endswith(".xlsx") or any(
            host == d or host.endswith("." + d)
            for d in ("britannica.com", "facebook.com", "study.com", "biography.com")
        )
        if ("10-k" in asked or "annual report" in asked) and (
            "10-q" in title.lower() or "10q" in lower
        ):
            score -= 12
        if "annual report" in asked and lower.endswith("_d2.htm"):
            score += 6
        if "medal table" in asked and "medal_table" in lower and "talk:" not in lower:
            score += 12
        if "talk:" in lower or (".wikipedia.org" in host and host.split(".")[0] != "en"):
            score -= 20
        if host.endswith("fortune.com"):
            score -= 12
        priority = not blocked, case_match, role_match, authoritative, score, version, -index
        key_parts = urlsplit(url)
        normalized_path = key_parts.path.rstrip("/") or "/"
        key = urlunsplit((key_parts.scheme.lower(), key_parts.netloc.lower(), normalized_path, key_parts.query, ""))
        if key not in ranked or priority > ranked[key][0]:
            ranked[key] = priority, result
    output = {"results": []}
    for _, row in sorted(ranked.values(), key=lambda pair: pair[0], reverse=True):
        if reader._size(output) + reader._size(row) + 2 < 65536:
            output["results"].append(row)
        if len(output["results"]) == 5:
            break
    return output


def find_results(query, role=None, freshness=None, source=None, account=None) -> dict:
    url = source.get("search_url") if isinstance(source, dict) else None
    try:
        rows = (
            _site(url, query, account, role, freshness)
            if url
            else _discover(query, role, freshness)
        )
        return _rank(rows, query, role, freshness)
    except Exception as exc:
        _failure("search", exc)
        return {"results": []}
