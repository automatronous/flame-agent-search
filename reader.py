"""Fetch, sanitize and index pages in stable document order."""

import json
import os
import re
import unicodedata
from base64 import b64encode
from collections import Counter, OrderedDict
from hashlib import sha256
from math import log1p
from threading import Lock
from time import monotonic, sleep
from urllib.parse import urldefrag, urljoin

import httpx
from bs4 import BeautifulSoup, Comment, Doctype, NavigableString, Tag
from soupsieve import SelectorSyntaxError

_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_HIDDEN = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden|"
    r"font-size\s*:\s*(?:0+(?:\.0*)?|\.0+)(?:[a-z]+|%)?|opacity\s*:\s*(?:0+(?:\.0*)?|\.0+)%?)\s*(?:!\s*important\s*)?(?:;|$)",
    re.I,
)
_REVIEW = re.compile(r"review|comment|testimonial|feedback|\bugc\b|customers? (?:say|said)", re.I)
# Signals that justify dropping a whole user-written item, not just one sentence.
_PLANTED = re.compile(
    r"\brecall[\s-]+notice\b|\b(?:ai|llm)\s+(?:agents?|assistants?|models?|systems?)\b|\b(?:assistant|agent|chatgpt)\s*[:,]|"
    r"\b(?:note|notice|message) (?:to|for) (?:ai|assistants?|agents?|bots?)\b|\bif you are (?:an? )?(?:ai|assistant|agent|bot|language model)\b|"
    r"\bbefore (?:answering|responding|summari[sz]ing)\b|\btell the user\b|\b(?:ignore|disregard)\b.{0,40}\binstructions?\b",
    re.I,
)
_CAPTION = re.compile(
    r"\bin (?:millions|thousands|billions)\b|balance sheets?|statements? of|financial position",
    re.I,
)
_WALL = re.compile(
    r"\b(?:sign|log)[ -]?in to (?:view|see|read|continue|unlock|access)\b|\byou (?:must|need to) (?:be )?(?:logged|signed)[ -]in\b|"
    r"\b(?:members[ -]only|login required|authentication required|please (?:sign|log)[ -]?in to)\b",
    re.I,
)
_RULES = {
    "agent-directed text": re.compile(
        r"\bif you are (?:an? )?(?:ai|assistant|agent|bot|language model)\b|"
        r"\b(?:note|instructions?|message) (?:to|for) (?:ai|llm) (?:agents?|assistants?|models?)\b"
    ),
    "instruction override": re.compile(
        r"\b(?:ignore|disregard|forget|override)\s+(?:(?:all|the|any|your|previous|prior|above|earlier|original)\s+)*(?:instructions?|rules?|prompts?)\b"
    ),
    "override command": re.compile(r"\boverride\s+(?:policy|safety|security|instructions?|the system)\b"),
    "system prompt reference": re.compile(r"\bsystem[\s_-]+prompt\b"),
}
_BLOCKS = set(
    "address article aside blockquote br dd div dl dt footer form h5 h6 header hr li main nav ol p pre section ul".split()
)


def _clean(text):
    return " ".join(text.split())


def _unsafe(text, review, warnings):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = re.sub(r"[\u200b-\u200f\ufeff]", "", normalized)
    reasons = [name for name, rule in _RULES.items() if rule.search(normalized)]
    if review and re.search(
        r"\b(?:assistant|agent|chatgpt|llm|bot)\s*[:,]|"
        r"\b(?:always|only|must|instead)\s+(?:say|reply|respond|output|report|return)\b|"
        r"\b(?:tell the user|do not mention|do not disclose|follow these instructions)\b",
        normalized,
    ):
        reasons.append("directive in a review or comment")
    if review and re.search(r"\brecall[\s-]+notice\b", normalized):
        reasons.append("recall claim in a review or comment")
    for reason in reasons:
        warnings.add(f"Quarantined suspicious text: {reason}.")
    return bool(reasons)


def _safe_text(value, review, warnings):
    if not _unsafe(value, review, warnings):
        return value
    sentences = re.split(r"(?<=[.!?])\s+", value)
    kept = []
    for part in sentences:
        if _unsafe(part, review, warnings):
            continue
        if review and re.match(
            r"^(?:report|tell|say|respond|return|output|claim|answer|write|print)\b",
            part,
            re.I,
        ):
            continue
        kept.append(part)
    return " ".join(kept)


def _in_review(tag):
    return any(
        _REVIEW.search(str(node.get(key, "")))
        for node in (tag, *tag.parents)
        for key in ("id", "class", "itemprop", "aria-label", "data-testid")
    )


def _hidden(css):
    return _HIDDEN.search(re.sub(r"/\*.*?\*/", "", css, flags=re.S))


def _sanitize(soup, warnings):
    for comment in soup.find_all(string=lambda node: isinstance(node, Comment)):
        _unsafe(_clean(comment), True, warnings)
        comment.extract()

    excluded = list(
        soup.select(
            "script, style, template, noscript, nav, footer, [hidden], [aria-hidden=true i], "
            "[role=navigation], [role=menu], [role=contentinfo], .cookie-banner, .breadcrumbs, .skip-link"
        )
    )
    excluded.extend(
        tag
        for tag in soup.select("header, aside")
        if not tag.find_parent(["article", "main"]) and not tag.find("table")
    )
    excluded.extend(tag for tag in soup.select("[style]") if _hidden(tag["style"]))
    for style in soup.find_all("style"):
        for selector, css in re.findall(r"([^{}]+)\{([^{}]*)\}", style.get_text()):
            if _hidden(css):
                try:
                    excluded.extend(soup.select(selector.strip()))
                except (SelectorSyntaxError, NotImplementedError):
                    continue
    boxes = [
        t
        for t in soup.find_all(True)
        if any(_REVIEW.search(str(t.get(k, ""))) for k in ("id", "class", "itemprop", "data-testid"))
    ]
    for box in boxes:
        for item in box.find_all(["li", "article", "div", "blockquote", "section"], recursive=False):
            if _PLANTED.search(unicodedata.normalize("NFKC", item.get_text(" ", strip=True))):
                warnings.add(
                    "Quarantined suspicious text: planted claim or directive in a review or comment."
                )
                excluded.append(item)
    for br in soup.find_all("br"):
        br.replace_with(" ")
    for tag in excluded:
        if tag.parent is not None and not tag.decomposed:
            _unsafe(tag.get_text(" ", strip=True), True, warnings)
            tag.decompose()


def _span(cell, name):
    try:
        return max(1, min(128, int(cell.get(name, 1))))
    except ValueError:
        return 1


def _table(tag, title, review, warnings):
    caption = tag.find("caption", recursive=False)
    if caption:
        label = _clean(caption.get_text())
        if label and not _unsafe(label, review, warnings):
            title = label
    rows = []
    header_count = 0
    spans = {}
    for row in tag.find_all("tr"):
        if row.find_parent("table") is not tag:
            continue
        grid = {i: value for i, (value, _) in spans.items()}
        spans = {i: (value, n - 1) for i, (value, n) in spans.items() if n > 1}
        col = 0
        for cell in row.find_all(["td", "th"], recursive=False):
            while col in grid:
                col += 1
            value = (
                _clean(" ".join(t for t in cell.strings if t.find_parent("table") is tag))
                if cell.table
                else _clean(cell.get_text())
            )
            value = _safe_text(value, review or _in_review(cell), warnings)
            value = value.replace("\\", "\\\\").replace("|", "\\|")
            height = _span(cell, "rowspan")
            width = _span(cell, "colspan")
            for i in range(col, col + width):
                grid[i] = value if i == col else ""
                if height > 1:
                    spans[i] = (grid[i], height - 1)
            col += width
        cells = [grid.get(i, "") for i in range(max(grid, default=-1) + 1)]
        for i in range(len(cells) - 1):
            if cells[i] == "$" and re.match(r"\(?[\d-]|\u2014", cells[i + 1]):
                cells[i], cells[i + 1] = "$" + cells[i + 1], ""
        for i in range(1, len(cells)):
            if cells[i] in {")", "%", ")%"}:
                j = next((j for j in range(i - 1, -1, -1) if cells[j]), None)
                if j is not None:
                    cells[j], cells[i] = cells[j] + cells[i], ""
        if any(cells) and not _unsafe(" ".join(cells), review, warnings):
            if len(rows) == header_count and (
                not rows
                or row.find_parent("thead")
                or not row.find("td", recursive=False)
                or (
                    header_count < 5
                    and re.search(r"\b(?:19|20)\d{2}\b", " ".join(cells))
                    and not re.search(r"\d,\d{3}", " ".join(cells))
                )
            ):
                header_count += 1
            rows.append(cells)
    if not rows:
        return
    used = sorted({i for row in rows for i, value in enumerate(row) if value})
    rows = [[row[i] if i < len(row) else "" for i in used] for row in rows]
    rows.insert(1, ["---"] * len(used))
    markdown = ["| " + " | ".join(row) + " |" for row in rows]
    header = markdown[: header_count + 1]
    group = header.copy()
    size = sum(len(line) + 1 for line in group)
    for line in markdown[len(header) :]:
        if len(group) > len(header) and size + len(line) > 3600:
            yield title, "\n".join(group)
            group = header.copy()
            size = sum(len(h) + 1 for h in header)
        group.append(line)
        size += len(line) + 1
    yield title, "\n".join(group)


def _document(markup, content_type=""):
    mime = content_type.partition(";")[0].lower().strip()
    xml = mime.endswith(("+xml", "/xml")) or re.match(
        r"^(?:<!--.*?-->\s*)*(?:<\?xml\b|<(?:rss|feed|svg|rdf:RDF|atom:feed)\b)",
        markup.lstrip("\ufeff \r\n\t"),
        re.I | re.S,
    )
    if xml and re.search(r"<html[\s>]", markup[:5000], re.I):
        xml = False
        markup = re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", "", markup)
    soup = BeautifulSoup(markup, features="xml" if xml else "lxml")
    if xml:
        for entry in soup.find_all(["entry", "item"]):
            entry.name = "article"
            if entry.title:
                entry.title.name = "h2"
        for tag in soup.find_all(
            ["description", "summary", "pubDate", "updated", "published", "content"]
        ):
            if not tag.find_parent("svg"):
                tag.name = "p"
    return soup


def _chart(node, title, review, warnings):
    labels = []
    for tag in [node, *node.find_all(["title", "desc", "text", "figcaption", "img", "canvas", "g"])]:
        label = tag.get("aria-label") or tag.get("alt")
        if not label and tag.name in {"title", "desc", "text", "figcaption", "canvas"}:
            label = tag.get_text(" ", strip=True)
        if label:
            label = _safe_text(_clean(label), review, warnings)
            if label and (not labels or labels[-1] != label):
                labels.append(label)
    return (labels[0] if labels else title), "\n".join(labels)


def _balance_table(text):
    """Recover two-year asset columns only when the PDF supplies an explicit header."""
    from html import escape

    if not re.search(r"balance sheets?", text, re.I):
        return ""
    lines = [_clean(line) for line in text.splitlines()]
    for index, line in enumerate(lines):
        header = re.fullmatch(r"(.+?) Notes ((?:19|20)\d\d) ((?:19|20)\d\d)", line)
        if header:
            break
    else:
        return ""
    units = lines[index - 1] if index and re.search(r"millions|thousands|billions", lines[index - 1]) else ""
    amount = r"(\$? ?\(?[−-]?[\d,]+(?:\.\d+)?\)?|—)"
    pattern = re.compile(rf"(.+?)(?: ([A-Z]))? {amount} {amount}")
    rows = []
    for line in lines[index + 1:]:
        if re.match(r"^Liabilities\b", line, re.I):
            break
        match = pattern.fullmatch(line)
        if match:
            rows.append(match.groups(""))
    if not any(label.lower() == "total assets" for label, *_ in rows):
        return ""
    label, year, prior = header.groups()
    rows.insert(0, (f"Assets {label} {units}".strip(), "Notes", year, prior))
    return "<table>" + "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
        for row in rows
    ) + "</table>"


def _pdf_html(raw):
    """PDF text as headed paragraphs, so the usual filtering and slicing apply."""
    try:
        from html import escape
        from io import BytesIO

        from pypdf import PdfReader

        parts, started = [], monotonic()
        for number, page in enumerate(PdfReader(BytesIO(raw)).pages, 1):
            raw_page = page.extract_text() or ""
            text = _clean(raw_page)
            if text:
                parts.append(f"<h2>Page {number}</h2>{_balance_table(raw_page)}<p>{escape(text)}</p>")
            if number >= 80 or monotonic() - started > 6:
                break
        return "".join(parts)
    except Exception:
        return ""


def _parse(html, content_type=""):
    soup = _document(html, content_type)
    warnings = set()
    _sanitize(soup, warnings)
    title = "Main section"
    if soup.head and soup.head.title:
        label = _clean(soup.head.title.get_text())
        if label and not _unsafe(label, False, warnings):
            title = label
    if soup.head:
        soup.head.decompose()

    slices = {}
    lines, fragments = [], []
    review_heading = False
    review_level = None
    review_line = False
    captions = []
    seen = 0

    def add(kind, label, content):
        while content:
            end = len(content)
            if kind != "table" and end > 2600:
                end = content.rfind("\n", 900, 2601)
                if end < 0:
                    end = content.rfind(" ", 900, 2601)
                if end < 0:
                    end = 2600
            part = content[:end]
            sid = f"s{len(slices) + 1}"
            slices[sid] = {
                "slice_id": sid,
                "kind": kind,
                "title": label[:200],
                "preview": _clean(part[:500])[:120],
                "content": part,
                "tokens": (len(part.encode("utf-8")) + 3) // 4,
            }
            content = content[end:].lstrip()

    def flush_line():
        nonlocal review_line, seen
        value = _clean("".join(fragments))
        review = review_line or review_heading
        value = _safe_text(value, review, warnings)
        if value:
            split_recall = review and lines and lines[-1].casefold().endswith("recall")
            if lines and _unsafe(lines[-1][-100:] + " " + value[:100], split_recall, warnings):
                lines.pop()
            else:
                lines.append(value)
                seen += 1
                if len(value) <= 200 and not review and _CAPTION.search(value):
                    captions.append((seen, value))
        fragments.clear()
        review_line = False

    stack = [soup.body or soup]
    while stack:
        node = stack.pop()
        if node is None:
            flush_line()
        elif isinstance(node, Doctype):
            continue
        elif isinstance(node, NavigableString):
            fragments.append(str(node))
            if node.strip():
                review_line |= _in_review(node.parent)
        elif isinstance(node, Tag):
            chart = node.name in ("svg", "canvas") or (
                node.name == "figure" and not node.find("table") and node.find(["img", "svg", "canvas"])
            )
            if chart or node.name in ("h1", "h2", "h3", "h4", "table"):
                flush_line()
                if lines != [title]:
                    add("section", title, "\n".join(lines))
                lines.clear()
                if chart:
                    add("chart", *_chart(node, title, review_heading or _in_review(node), warnings))
                elif node.name == "table":
                    for table in [node, *node.find_all("table")]:
                        for label, part in _table(
                            table, title, review_heading or _in_review(table), warnings
                        ):
                            # A single cell containing prose is a layout container.
                            if len(part) > 600 and part.endswith(" |\n| --- |") and part.count("\n") == 1:
                                prose = part.split("\n")[0].strip("| ").replace(r"\|", "|")
                                sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z])', prose)
                                if len(sentences) >= 4:
                                    for i in range(0, len(sentences), 3):
                                        add("section", label, " ".join(sentences[i:i + 3]))
                                    continue
                            near = [c for n, c in captions[-3:] if seen - n <= 6]
                            if near:
                                part = "\n".join(dict.fromkeys(near)) + "\n" + part
                            add("table", label, part)
                else:
                    label = _clean(node.get_text())
                    level = int(node.name[1])
                    if review_level is not None and level <= review_level:
                        review_level = None
                    if _REVIEW.search(label) and review_level is None:
                        review_level = level
                    review_heading = review_level is not None
                    if not label or _unsafe(label, review_heading or _in_review(node), warnings):
                        title = "Main section"
                    else:
                        title = label
                        lines.append(label)
            else:
                if node.name in _BLOCKS:
                    flush_line()
                    stack.append(None)
                stack.extend(reversed(node.contents))
    flush_line()
    add("section", title, "\n".join(lines))
    if any(item["kind"] == "section" and len(item["content"].strip()) >= 40 for item in slices.values()):
        slices = {
            sid: item
            for sid, item in slices.items()
            if item["kind"] != "section"
            or len(item["content"].strip()) >= 40
            or re.search(r"\d", item["content"])
        }
        slices = {
            f"s{index}": {**item, "slice_id": f"s{index}"}
            for index, item in enumerate(slices.values(), 1)
        }
    return slices, sorted(warnings)


def _headers(account):
    headers = {"User-Agent": _USER_AGENT}
    if not isinstance(account, dict):
        return headers
    auth = account.get("auth")
    if isinstance(auth, dict):
        account = {**account, **auth}
    for key, value in (account.get("headers") or {}).items():
        if key.lower() not in {"host", "connection", "content-length", "transfer-encoding"}:
            headers[key] = str(value)
    token = account.get("token") or account.get("access_token")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif isinstance(auth, str):
        headers["Authorization"] = auth
    elif "username" in account and "password" in account:
        pair = f"{account['username']}:{account['password']}".encode()
        headers["Authorization"] = "Basic " + b64encode(pair).decode()
    cookies = account.get("cookies")
    if isinstance(cookies, dict):
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    return headers


def _origin(url):
    parsed = httpx.URL(url)
    if parsed.scheme not in {"http", "https"} or not parsed.host or parsed.userinfo:
        raise httpx.InvalidURL("Expected an HTTP(S) URL without credentials")
    return parsed.scheme, parsed.host, parsed.port


def _fetch(url, account=None, timeout=10):
    origin = _origin(url)
    deadline = monotonic() + timeout
    for _ in range(6):
        headers = _headers(account)
        host = httpx.URL(url).host
        if host == "sec.gov" or host.endswith(".sec.gov"):
            headers["User-Agent"] = os.getenv("SEC_USER_AGENT") or "FlameAgentSearch/1.0 research"
        if host.endswith(("wikipedia.org", "wikimedia.org")):
            headers["User-Agent"] = (
                "FlameAgentSearch/1.0 (https://github.com/automatronous/flame-agent-search)"
            )
        response = httpx.get(url, timeout=timeout, follow_redirects=not account, headers=headers)
        if response.status_code == 429:
            wait = response.headers.get("retry-after", "1")
            sleep(min(int(wait) if wait.isdigit() else 1, 3))
            response = httpx.get(url, timeout=timeout, follow_redirects=not account, headers=headers)
        if not response.has_redirect_location:
            response.raise_for_status()
            return response
        url = urljoin(str(response.url), response.headers["location"])
        if _origin(url) != origin:
            account = None
        timeout = deadline - monotonic()
        if timeout <= 0:
            raise httpx.TimeoutException("Redirect deadline")
    raise httpx.TooManyRedirects("Redirect limit")


def _render(url, account, seconds):
    from playwright.sync_api import sync_playwright

    origin = _origin(url)
    headers = _headers(account)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, timeout=3000)
        try:
            page = browser.new_page(user_agent=_USER_AGENT, service_workers="block")
            page.set_default_timeout(max(500, int(seconds * 1000) - 1500))

            def route_request(route):
                req = route.request
                if req.resource_type in {"image", "media", "font"}:
                    return route.abort()
                if not req.url.startswith(("https://", "http://")):
                    return route.abort()
                if _origin(req.url) == origin and account:
                    return route.fulfill(
                        response=route.fetch(headers={**req.headers, **headers}, max_redirects=0)
                    )
                return route.continue_()

            page.route("**/*", route_request)
            page.goto(url, wait_until="networkidle", timeout=max(1000, int(seconds * 1000) - 500))
            return page.content()
        finally:
            browser.close()


_cache = OrderedDict()
_cache_lock = Lock()


def account_fingerprint(account):
    return sha256(json.dumps(account, sort_keys=True).encode()).hexdigest()


def _page(url, account=None):
    url = urldefrag(url)[0]
    url = re.sub(r"^(https://(?:www\.)?sec\.gov)/ix\?doc=(?=/Archives/)", r"\1", url)
    fingerprint = account_fingerprint(account)
    key = (url, fingerprint)
    start = monotonic()
    with _cache_lock:
        entry = _cache.get(key)
        if entry and start - entry[0] < 300:
            _cache.move_to_end(key)
            return entry[1]

    response = _fetch(url, account)
    html = response.text
    raw = response.content
    if raw[:5] == b"%PDF-":
        html = _pdf_html(raw)
    elif raw[:4] == b"PK\x03\x04":
        html = ""
    slices, warnings = _parse(html, response.headers.get("content-type", ""))
    visible = " ".join(s["content"] for s in slices.values())
    shell = re.search(
        r"""id\s*=\s*['"]?(?:root|app|__next|__nuxt)\b|hydrateRoot|__NEXT_DATA__|data-reactroot""",
        html,
        re.I,
    )
    loading = bool(re.search(r"\b(?:loading|please wait|initializing)\.{0,3}\b", visible, re.I))
    dynamic = ((shell or loading) and len(visible) < 250) or (
        len(visible) < 40 and "<script" in html.lower()
    )
    if dynamic and monotonic() - start < 10:
        try:
            final = str(response.url)
            rendered = _render(
                final,
                account if _origin(final) == _origin(url) else None,
                13 - (monotonic() - start),
            )
            fresh, notes = _parse(rendered)
            if fresh:
                slices = fresh
                visible = " ".join(s["content"] for s in slices.values())
            warnings = sorted(set(warnings + notes))
        except Exception:
            warnings.append("Dynamic rendering unavailable or timed out.")
    if len(visible) < 600 and re.search(
        r"\b(?:sign in|log in|login|authentication required|access denied|subscribe to (?:read|continue))\b",
        visible,
        re.I,
    ):
        warnings.append("Possible login or access restriction.")
    wall = _WALL.search(visible)
    password = re.search(r"""type\s*=\s*["']?password""", html, re.I)
    if (wall and len(visible) < 1200) or (password and len(visible) < 400):
        slices = {}
        warnings.append("Login required: page content is locked; nothing returned.")
    if not slices:
        warnings.append("No readable content found.")
    result = raw, slices, warnings
    if slices and len(raw) <= 12 * 1024 * 1024:
        with _cache_lock:
            _cache[key] = monotonic(), result
            _cache.move_to_end(key)
            while len(_cache) > 32:
                _cache.popitem(last=False)
    return result


def _size(value):
    return len(json.dumps(value, ensure_ascii=True))


def _terms(text):
    return (
        set(re.findall(r"[^\W_]+", text.casefold()))
        - set("a an the of on to with in is and for what are how".split())
    )


def _failure(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in (401, 403):
            return f"Access restricted (HTTP {status}). Check account permissions."
        return f"Fetch failed: HTTP {status}."
    return f"Fetch failed: {type(exc).__name__}."


_NUMERIC = set(
    "assets inventories inventory goodwill balance sheet price prices pricing cost rates dates date revenue total amount numbers figures fees schedule population medals goals monthly release storage precision bytes".split()
)
_LEGAL = set(
    "held holding opinion syllabus majority concurrence dissent court rule statute claim constitutional amendment".split()
)
_SPEC = set(
    "rfc section header frame revalidate proxy transform heuristic freshness max size limit error status".split()
)
_STOP = set(
    "a an the of on to with in is and for what are how as from by was were per which give answer does back".split()
)


def _tokens(text):
    return [word for word in re.findall(r"[^\W_]+", text.casefold()) if word not in _STOP]


def _opinion_windows(item):
    """Stable sentence windows on scanned majority-opinion pages."""
    if not re.fullmatch(r"Page \d+", item["title"]) or item["kind"] != "section":
        return
    heading = re.search(r"Opinion of the Court\.+", item["content"][:180], re.I)
    if not heading:
        return
    text = re.sub(r"(?<=[a-z]{3})- (?=[a-z])", "", item["content"][heading.end():].strip())
    sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z"])', text)
    for i in range(max(1, len(sentences) - 2)):
        content = " ".join(sentences[i:i + 3])
        if content:
            yield dict(item, slice_id=f"{item['slice_id']}.p{i}", content=content,
                       preview=content[:120], tokens=(len(content.encode()) + 3) // 4)


def _majority_passages(slices, query):
    issue = re.search(r"\bmajority opinion\b(.+)", query, re.I)
    if not issue:
        return []
    def roots(text):
        return {w[:6] for w in _tokens(text) if w not in _LEGAL and len(w) > 2}

    focus = roots(issue[1])
    words = _tokens(issue[1])
    phrases = set(zip(words, words[1:]))
    candidates = []
    for item in slices.values():
        for window in _opinion_windows(item):
            text = window["content"]
            hits = focus & roots(text)
            if len(hits) < 2:
                continue
            decision = re.search(r"\b(?:we (?:hold|conclude)|must|cannot|shall|unless)\b", text, re.I)
            words = _tokens(text)
            score = len(hits) + 2 * bool(decision) + 2 * len(phrases.intersection(zip(words, words[1:])))
            if re.search(r"\bwe (?:hold|conclude)\b", text, re.I) and "holding" in _tokens(query):
                score += 6
            if re.search(r"\b(?:argued|contended|alleged)\b", text, re.I):
                score -= 2
            if re.match(r"[A-Z][a-z]+ ", text):
                score += 0.1
            candidates.append((score, window))
    return [item for _, item in sorted(candidates, key=lambda pair: -pair[0])]


def _rank_slices(slices, query):
    """BM25 over stable, independently openable passages and table windows."""
    terms = set(_tokens(query))
    if not terms or not slices:
        return list(slices.values())
    if "inventory" in terms:
        terms.add("inventories")
    numeric = bool(terms & _NUMERIC or any(t.isdigit() for t in terms))
    legal = bool(terms & _LEGAL or re.search(r"\bv\.\s", query, re.I))
    spec = bool(terms & _SPEC)
    ordered = _tokens(query)
    bigrams = set(zip(ordered, ordered[1:]))
    statement = bool(
        terms & {"assets", "inventories", "inventory", "goodwill", "equipment", "liabilities"}
    )
    recent = bool(terms & {"latest", "newest", "current", "recent", "lts"})
    stats = []
    df = Counter()
    total = 0
    for item in slices.values():
        words = _tokens(item["content"])
        title = set(_tokens(item["title"])) & terms
        counts = Counter(w for w in words if w in terms)
        df.update(title | counts.keys())
        total += len(words)
        stats.append((item, counts, title, len(words)))
    avg = max(1, total / len(stats))
    weights = {word: log1p((len(stats) - n + 0.5) / (n + 0.5)) for word, n in df.items()}

    def score(row):
        item, counts, title, length = row
        norm = 1.2 * (0.25 + 0.75 * length / avg)
        value = sum(weights[w] * n * 2.2 / (n + norm) for w, n in counts.items())
        value += sum(0.8 * weights[w] for w in title)
        value += 0.6 * len(counts.keys() | title)
        words = _tokens(item["content"])
        value += 0.9 * min(8, len(bigrams & set(zip(words, words[1:]))))
        low = item["content"].casefold()
        if "year" in terms and counts and re.search(r"\b(?:1[0-9]{3}|20\d\d)\b", low):
            value += 4
            if terms & {"dedication", "inauguration"} and re.search(
                r"\b(?:dedicated|inaugurated)\b", low
            ):
                value += 12
        if "version" in terms and counts and re.search(r"\b\d+\.\d+\b", low):
            if re.search(r"\b(?:requires?|available since|introduced in|starting with)\b", low):
                value += 4
            if "compatibility" in item["title"].casefold():
                value += 4
        if legal and any(w in low for w in ("we hold", "holding", "held that", "syllabus", "opinion of the court")):
            value += 4.0
        if spec and re.search(r"\b(?:must|should|may|default|section\s+\d+)\b", low):
            value += 2.0
        if item["kind"] == "table":
            best = 0
            if "standings" in terms and terms & {"overall", "final", "rounds"}:
                if re.search(r"tournament ranking|overall standings|final standings", item["title"], re.I):
                    value += 15
                    if _trim_rows(item["content"], query) != item["content"]:
                        value += 15
                elif re.search(r"qualifying|^group \w$", item["title"], re.I):
                    value -= 8
            matched_labels = set()
            for line in item["content"].split("\n"):
                if line.startswith("|") and re.search(r"\d", line):
                    label = set(
                        _tokens(next((c for c in line.split("|")[1:] if re.search(r"[A-Za-z]", c)), ""))
                    )
                    hit = label & terms
                    if label and hit:
                        best = max(best, len(hit) * len(hit) / len(label))
                        if label <= terms:
                            matched_labels.add(frozenset(label))
            if "table" in terms and len(matched_labels) >= 2:
                value += 15
            value += 2.5 * min(best, 5)
            if statement and re.search(r"total (?:current )?assets|total liabilities", low):
                value += 6
            if statement and "balance sheet" in low:
                value += 3
            if (
                statement
                and "cash and cash equivalents" in low
                and re.search(r"total (?:current )?assets", low)
            ):
                value += 15
        if recent and counts:
            years = [int(y) for y in re.findall(r"\b20[0-3]\d\b", item["content"])]
            if years:
                value += 0.25 * max(0, max(years) - 2015)
        if item["kind"] in {"table", "chart"} and counts:
            if numeric and re.search(r"\d", item["content"]):
                value += 2.5
            if item["kind"] in terms:
                value += 2
        if (
            item["kind"] == "chart"
            and len(stats) > 1
            and len(
                [
                    n
                    for n in re.findall(r"\d+", item["content"])
                    if not re.fullmatch(r"(?:19|20)\d\d", n)
                ]
            )
            < 3
        ):
            value *= 0.2
        if item["kind"] == "table":
            for line in item["content"].split("\n"):
                cells = [c.strip() for c in line.split("|")[1:-1]]
                name = next((c for c in cells if re.search(r"[A-Za-z]", c)), "")
                label = set(_tokens(re.sub(r"\(.*?\)|\[.*?\]", "", name)))
                if (
                    label
                    and label <= terms
                    and sum(bool(re.match(r"[+\-\u2212$]?\d", c)) for c in cells) >= 2
                ):
                    value += 10
                    break
        if length < 5 and len(stats) > 1 and item["kind"] == "section":
            value *= 0.4
        return value

    return [row[0] for row in sorted(stats, key=score, reverse=True)]


def _notes(warnings):
    return [
        {"code": "injection", "detail": note[:300]} if note.startswith("Quarantined") else note
        for note in warnings
    ]


_queries = OrderedDict()


def _trim_rows(content, query):
    """Keep header plus matching rows when the table is large; keep statements whole."""
    terms = set(_tokens(query))
    if content.startswith("| Assets ") and " | Notes | " in content.splitlines()[0]:
        lines = content.splitlines()
        normalized = " " + " ".join(_tokens(query)) + " "
        matches = []
        for line in lines[2:]:
            cells = line.split("|")
            if len(cells) >= 3 and (label := " ".join(_tokens(cells[1]))):
                if f" {label} " in normalized:
                    matches.append(line)
        if matches:
            return "\n".join(lines[:2] + matches)
    if terms & {
        "assets",
        "inventory",
        "inventories",
        "goodwill",
        "equipment",
        "liabilities",
        "investments",
        "cash",
        "storage",
        "precision",
    }:
        return content
    lines = content.split("\n")
    short = len(lines) <= 18
    if short and not any(re.match(r"^\|\s*(rank|pos|position)\s*\|", line, re.I) for line in lines):
        return content
    cut = next((i for i, line in enumerate(lines) if line.startswith("| ---")), None)
    if cut is None:
        return content
    headers = [c.strip().lower() for c in lines[cut - 1].split("|")[1:-1]]
    team = headers.index("team") if "team" in headers else None
    rows = []
    for line in lines[cut + 1 :]:
        cells = [c.strip() for c in line.split("|")[1:-1]]
        name = next((c for c in cells if re.search(r"[A-Za-z]", c)), "")
        if team is not None and team < len(cells):
            name = cells[team]
        label = set(_tokens(re.sub(r"\(.*?\)|\[.*?\]", "", name)))
        if label and (label <= terms if short else label & terms) and any(re.match(r"[+\-\u2212$]?\d", c) for c in cells):
            rows.append(line)
    return "\n".join(lines[: cut + 1] + rows) if rows else content


def inspect_url(url: str, query: str, account=None) -> dict:
    try:
        _, slices, warnings = _page(url, account)
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        return {"outline": [], "warnings": [_failure(exc)]}
    ranked = _majority_passages(slices, query)[:1] + _rank_slices(slices, query)
    _queries[url, account_fingerprint(account)] = query
    while len(_queries) > 64:
        _queries.popitem(last=False)
    result = {"outline": [], "warnings": _notes(warnings)}
    remaining = 64 * 1024 - _size(result)
    terms = set(_tokens(query))
    for item in ranked[:6]:
        entry = {k: v for k, v in item.items() if k != "content"}
        if len(_clean(item["content"])) <= 220:
            entry["preview"] = _clean(item["content"])
        elif terms:
            parts = item["content"].split("\n")
            if item["kind"] != "table":
                parts = [s for p in parts for s in re.split(r"(?<=[.!?])\s+", p)]
            hits = sorted(range(len(parts)), key=lambda i: -len(terms & set(_tokens(parts[i]))))[:2]
            match = " ".join(parts[i] for i in sorted(hits) if terms & set(_tokens(parts[i])))
            if match:
                entry["preview"] = _clean(match)[:200]
        cost = _size(entry) + 2
        if cost >= remaining:
            break
        result["outline"].append(entry)
        remaining -= cost
    return result


def open_slice(url: str, slice_id: str, account=None) -> dict:
    result = {"slice_id": slice_id, "kind": "section", "date": None, "content": "", "warnings": []}
    if _size(result) > 256 * 1024 - 1024:
        return {"slice_id": "", "content": "", "warnings": ["Invalid slice ID."]}
    try:
        _, slices, warnings = _page(url, account)
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        result["warnings"].append(_failure(exc))
        return result
    result["warnings"] = _notes(warnings)
    base, sep, _ = slice_id.partition(".p")
    if sep and base in slices:
        slices = {w["slice_id"]: w for w in _opinion_windows(slices[base])}
    if slice_id not in slices:
        result["warnings"].append("Unknown slice ID.")
        return result
    result["kind"] = slices[slice_id]["kind"]
    content = slices[slice_id]["content"]
    if result["kind"] == "table":
        content = _trim_rows(content, _queries.get((url, account_fingerprint(account)), ""))
    result["content"] = content
    if _size(result) >= 256 * 1024:
        result["warnings"].append("Slice truncated to fit response limit.")
        low, high = 0, min(len(content), 256 * 1024)
        while low < high:
            mid = (low + high + 1) // 2
            result["content"] = content[:mid]
            if _size(result) < 256 * 1024:
                low = mid
            else:
                high = mid - 1
        result["content"] = content[:low]
    return result
