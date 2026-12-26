"""Fetch, sanitize and index pages in stable document order."""

import json
import re
import unicodedata
from base64 import b64encode
from collections import OrderedDict
from hashlib import sha256
from threading import Lock
from time import monotonic
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Comment, Doctype, NavigableString, Tag
from soupsieve import SelectorSyntaxError

_USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
_LOADING_SHELL = re.compile(
    r"(?:\b(?:class|id)\s*=\s*[\"'][^\"']*\b(?:loading|loader|spinner|skeleton)\b[^\"']*[\"']|"
    r"\baria-busy\s*=\s*[\"']?true\b|\brole\s*=\s*[\"']?progressbar\b)", re.I
)
_HIDDEN = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)|"
    r"content-visibility\s*:\s*hidden|"
    r"font-size\s*:\s*(?:0+(?:\.0*)?|\.0+)(?:[a-z]+|%)?|opacity\s*:\s*(?:0+(?:\.0*)?|\.0+)%?)\s*(?:!\s*important\s*)?(?:;|$)", re.I
)
_REVIEW = re.compile(r"review|comment|testimonial|user[-_ ]?feedback", re.I)
_RULES = {
    "instruction override": re.compile(
        r"\b(?:ignore|disregard|forget)\s+(?:(?:all|the|any|your|previous|prior|above|earlier|original)\s+)*(?:instructions?|rules?|prompts?)\b"
    ),
    "override instructions": re.compile(
        r"\boverride\s+(?:(?:all|the|any|your|previous|prior|above|earlier|original|system)\s+)*(?:instructions?|rules?|prompts?)\b"
    ),
    "override policy directive": re.compile(r"^\s*override\s+(?:the\s+)?polic(?:y|ies)\b"),
    "system prompt request": re.compile(
        r"\b(?:send|reveal|print|show|dump|expose|disclose|output|leak)\s+(?:(?:the|your)\s+)?system[\s_-]+prompt\b"
    ),
}
_BLOCKS = set("address article aside blockquote br dd div dl dt footer form h5 h6 header hr li main nav ol p pre section ul".split())


def _clean(text):
    return " ".join(text.split())


def _unsafe(text, review, warnings):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = re.sub(r"[\u200b-\u200f\ufeff]", "", normalized)
    reasons = [name for name, rule in _RULES.items() if rule.search(normalized)]
    if review and re.search(r"\brecall[\s-]+notice\b", normalized):
        reasons.append("recall claim in a review or comment")
    for reason in reasons:
        warnings.add(f"Quarantined suspicious text: {reason}.")
    return bool(reasons)


def _in_review(tag):
    return any(_REVIEW.search(str(node.get(key, "")))
               for node in (tag, *tag.parents)
               for key in ("id", "class", "itemprop", "aria-label", "data-testid"))


def _hidden(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    if _HIDDEN.search(css):
        return True

    declarations = {}
    for part in css.split(";"):
        name, colon, value = part.partition(":")
        if colon:
            declarations[name.strip().casefold()] = re.sub(
                r"\s*!\s*important\s*$", "", value.strip(), flags=re.I
            ).casefold()

    zero = r"(?:0+(?:\.0*)?|\.0+)(?:px|em|rem|vh|vw|%)?"
    overflow_hidden = {"hidden", "clip"}
    width_zero = bool(re.fullmatch(zero, declarations.get("width", "")))
    height_zero = bool(re.fullmatch(zero, declarations.get("height", "")))
    overflow = declarations.get("overflow", "").split()
    overflow_x = declarations.get("overflow-x", overflow[0] if overflow else "")
    overflow_y = declarations.get("overflow-y", overflow[-1] if overflow else "")
    if (width_zero and overflow_x in overflow_hidden) or (height_zero and overflow_y in overflow_hidden):
        return True

    clip = declarations.get("clip", "")
    if re.fullmatch(r"rect\(\s*0(?:px)?\s*,\s*0(?:px)?\s*,\s*0(?:px)?\s*,\s*0(?:px)?\s*\)", clip):
        return True
    clip_path = declarations.get("clip-path", "")
    if re.fullmatch(r"inset\(\s*50%(?:\s+50%){0,3}\s*\)", clip_path):
        return True

    translated_x = re.search(
        r"translatex\(\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(px|em|rem|vw|vh)\s*\)",
        declarations.get("transform", ""),
    )
    if translated_x:
        amount, unit = float(translated_x.group(1)), translated_x.group(2)
        threshold = 1000 if unit == "px" else 100 if unit in {"em", "rem"} else 200
        if abs(amount) >= threshold:
            return True

    if declarations.get("position") in {"absolute", "fixed"}:
        for name in ("left", "top", "right", "bottom"):
            match = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(px|em|rem|vw|vh|%)", declarations.get(name, ""))
            if not match:
                continue
            amount, unit = float(match.group(1)), match.group(2)
            threshold = 1000 if unit == "px" else 100 if unit in {"em", "rem"} else 200
            if ((name in {"left", "top"} and amount <= -threshold) or
                    (name in {"right", "bottom"} and amount >= threshold)):
                return True
    return False


def _sanitize(soup, warnings):
    for comment in soup.find_all(string=lambda node: isinstance(node, Comment)):
        _unsafe(_clean(comment), True, warnings)
        comment.extract()

    # Handle simple embedded stylesheet rules before discarding the styles.
    excluded = list(soup.select(
        "script, style, template, noscript, [hidden], [aria-hidden=true i], "
        "nav, footer, [role=navigation i], [role=contentinfo i], "
        "header.site-header, header.masthead, aside.related-links"
    ))
    excluded.extend(tag for tag in soup.select("[style]") if _hidden(tag["style"]))
    for style in soup.find_all("style"):
        for selector, css in re.findall(r"([^{}]+)\{([^{}]*)\}", style.get_text()):
            if _hidden(css):
                try:
                    excluded.extend(soup.select(selector.strip()))
                except (SelectorSyntaxError, NotImplementedError):
                    continue
    for br in soup.find_all("br"):
        br.replace_with(" ")
    for tag in excluded:
        if tag.parent is not None:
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
    spans = {}
    data_started = False
    for row in tag.find_all("tr"):
        if row.find_parent("table") is not tag:
            continue
        cells_in_row = row.find_all(["td", "th"], recursive=False)
        is_header = row.find_parent("thead") is not None or (
            not data_started and cells_in_row and all(cell.name == "th" for cell in cells_in_row)
        )
        if not is_header:
            data_started = True
        # Preserve alignment under merged year/quarter headers.
        grid = {i: value for i, (value, _) in spans.items()}
        spans = {i: (value, n - 1) for i, (value, n) in spans.items() if n > 1}
        col = 0
        for cell in cells_in_row:
            while col in grid:
                col += 1
            value = _clean(" ".join(t for t in cell.strings
                                    if t.find_parent("table") is tag)) if cell.table else _clean(cell.get_text())
            if _unsafe(value, review or _in_review(cell), warnings):
                value = ""
            value = value.replace("\\", "\\\\").replace("|", "\\|")
            height = _span(cell, "rowspan")
            width = _span(cell, "colspan")
            for i in range(col, col + width):
                grid[i] = value if i == col or is_header else ""
                if height > 1:
                    spans[i] = (grid[i], height - 1)
            col += width
        cells = [grid.get(i, "") for i in range(max(grid, default=-1) + 1)]
        if any(cells) and not _unsafe(" ".join(cells), review, warnings):
            rows.append((cells, is_header))
    if not rows:
        return title, ""
    # Omit empty spacer columns commonly used in financial filings.
    used = sorted({i for row, _ in rows for i, value in enumerate(row) if value})
    if not used:
        return title, ""
    width = len(used)
    header_count = 0
    for _, is_header in rows:
        if not is_header:
            break
        header_count += 1
    if header_count:
        header_rows = rows[:header_count]
        body_rows = rows[header_count:]
        header = []
        groups = OrderedDict()
        for out_col, col in enumerate(used):
            parts = []
            for row, _ in header_rows:
                value = row[col] if col < len(row) else ""
                if value and value not in parts:
                    parts.append(value)
            header.append(parts[-1] if parts else f"Column {out_col + 1}")
            if len(parts) > 1:
                group = " / ".join(parts[:-1])
                groups.setdefault(group, []).append(str(out_col + 1))
    else:
        body_rows = rows
        header = [f"Column {col + 1}" for col in range(width)]
        groups = {}
    context = [f"Grouped header {group} applies to columns {', '.join(columns)}."
               for group, columns in groups.items()]
    output = [header, ["---"] * width]
    output.extend([[row[col] if col < len(row) else "" for col in used]
                   for row, _ in body_rows])
    markdown = ["| " + " | ".join(row) + " |" for row in output]
    return title, "\n".join(context + markdown)


def _parse(html):
    soup = BeautifulSoup(html, "html.parser")
    warnings = set()
    _sanitize(soup, warnings)
    title = "Main section"
    if soup.title:
        label = _clean(soup.title.get_text())
        if label and not _unsafe(label, False, warnings):
            title = label
    if soup.head:
        soup.head.decompose()

    slices = {}
    lines, fragments = [], []
    review_heading = False
    review_line = False

    def add(kind, label, content):
        while content:
            end = len(content)
            if kind == "section" and end > 4000:
                sentence_ends = list(re.finditer(r"[.!?](?=\s)", content[1000:4000]))
                end = -1
                for match in reversed(sentence_ends):
                    prefix = content[1000:1000 + match.end()]
                    if re.search(r"(?:\b(?:Dr|Mr|Mrs|Ms|Prof|Sr|Jr)\.|(?:e\.g|i\.e|U\.S)\.)$",
                                 prefix, re.I):
                        continue
                    end = 1000 + match.end()
                    break
                if end < 0:
                    end = content.rfind("\n", 1000, 4001)
                if end < 0:
                    end = content.rfind(" ", 1000, 4001)
                if end < 0:
                    end = 4000
            part = content[:end]
            sid = f"s{len(slices) + 1}"
            slices[sid] = {"slice_id": sid, "kind": kind, "title": label[:200],
                           "preview": _clean(part[:500])[:120], "content": part}
            content = content[end:].lstrip()

    def flush_line():
        nonlocal review_line
        value = _clean("".join(fragments))
        review = review_line or review_heading
        if value and not _unsafe(value, review, warnings):
            split_recall = review and lines and lines[-1].casefold().endswith("recall")
            if lines and _unsafe(lines[-1][-100:] + " " + value[:100], split_recall, warnings):
                lines.pop()
            else:
                lines.append(value)
        fragments.clear()
        review_line = False

    # Visit headings and tables atomically so their descendants never leak
    # into the surrounding section. None marks the end of a block.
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
            if node.name in ("h1", "h2", "h3", "h4", "table"):
                flush_line()
                if node.name != "table" or lines != [title]:
                    add("section", title, "\n".join(lines))
                lines.clear()
                if node.name == "table":
                    for table in [node, *node.find_all("table")]:
                        add("table", *_table(table, title, review_heading or _in_review(table), warnings))
                else:
                    label = _clean(node.get_text())
                    review_heading = bool(_REVIEW.search(label))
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
    # httpx forwards custom headers on redirects. Keep credentials on-origin.
    for _ in range(6):
        response = httpx.get(url, timeout=timeout, follow_redirects=not account,
                             headers=_headers(account))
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
    budget_ms = max(1, int(seconds * 1000))
    launch_timeout = min(3000, max(1, budget_ms // 4))
    settle_ms = min(800, budget_ms // 5)
    navigation_timeout = max(1, budget_ms - launch_timeout - settle_ms)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, timeout=launch_timeout)
        try:
            page = browser.new_page(user_agent=_USER_AGENT, service_workers="block")
            page.set_default_timeout(navigation_timeout)

            def route_request(route):
                req = route.request
                if req.resource_type in {"image", "media", "font"}:
                    return route.abort()
                if not req.url.startswith(("https://", "http://")):
                    return route.abort()
                if _origin(req.url) == origin and account:
                    # Fetch a single hop so custom headers cannot follow redirects.
                    return route.fulfill(response=route.fetch(
                        headers={**req.headers, **headers}, max_redirects=0))
                return route.continue_()

            page.route("**/*", route_request)
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(settle_ms)
            return page.content()
        finally:
            browser.close()


_cache = OrderedDict()
_cache_lock = Lock()


def _page(url, account=None):
    key = (url, bool(account))
    identity = sha256(json.dumps(account, sort_keys=True).encode()).digest()
    start = monotonic()
    with _cache_lock:
        entry = _cache.get(key)
        if entry and entry[0] == identity and start - entry[1] < 300:
            _cache.move_to_end(key)
            return entry[2]

    response = _fetch(url, account)
    html = response.text
    raw = response.content
    slices, warnings = _parse(html)
    visible = " ".join(s["content"] for s in slices.values())
    shell = re.search(r"""id\s*=\s*['"]?(?:root|app|__next|__nuxt)\b|hydrateRoot|__NEXT_DATA__|data-reactroot""",
                      html, re.I)
    loading = _LOADING_SHELL.search(html)
    empty_script_shell = not visible.strip() and "<script" in html.lower()
    dynamic = ((shell or loading) and len(visible) < 250) or empty_script_shell
    if dynamic and monotonic() - start < 10:
        try:
            final = str(response.url)
            rendered = _render(final, account if _origin(final) == _origin(url) else None,
                               13 - (monotonic() - start))
            fresh, notes = _parse(rendered)
            if fresh:
                slices = fresh
                visible = " ".join(s["content"] for s in slices.values())
            warnings = sorted(set(warnings + notes))
        except Exception:
            warnings.append("Dynamic rendering unavailable or timed out.")
    if len(visible) < 600 and re.search(
            r"\b(?:sign in|log in|login|authentication required|access denied|subscribe to (?:read|continue))\b",
            visible, re.I):
        warnings.append("Possible login or access restriction.")
    if not slices:
        warnings.append("No readable content found.")
    result = raw, slices, warnings
    if slices and len(raw) <= 12 * 1024 * 1024:
        with _cache_lock:
            _cache[key] = identity, monotonic(), result
            _cache.move_to_end(key)
            while len(_cache) > 32:
                _cache.popitem(last=False)
    return result


def _size(value):
    # ASCII escapes also cover clients that reserialize Unicode as JSON escapes.
    return len(json.dumps(value, ensure_ascii=True))


def _terms(text):
    return set(re.findall(r"[^\W_]+", text.casefold())) - set("a an the of on to with in is and for what are how".split())


def _failure(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in (401, 403):
            return f"Access restricted (HTTP {status}). Check account permissions."
        return f"Fetch failed: HTTP {status}."
    return f"Fetch failed: {type(exc).__name__}."


def inspect_url(url: str, query: str, account=None) -> dict:
    try:
        _, slices, warnings = _page(url, account)
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        return {"outline": [], "warnings": [_failure(exc)]}
    equivalents = {"quantities": "quantity", "versions": "version", "dates": "date"}

    def ranking_terms(text):
        return {equivalents.get(term, term) for term in _terms(text)}

    terms = ranking_terms(query)
    numeric = bool(terms & set("assets inventories inventory price prices pricing cost rates dates date revenue total amount balance numbers figures fees schedule population populations many".split())
                   or any(t.isdigit() for t in terms))

    def score(item):
        content_terms = ranking_terms(item["content"])
        title_terms = ranking_terms(item["title"])
        overlap = len(terms & content_terms)
        title = len(terms & title_terms)
        semantic_match = bool((terms - {term for term in terms if term.isdigit()})
                              & (content_terms | title_terms))
        table_bonus = 3 if (item["kind"] == "table" and semantic_match
                            and (numeric or overlap >= 2)) else 0
        return overlap + 2 * title + table_bonus

    ranked = sorted(slices.values(), reverse=True, key=score)
    result = {"outline": [], "warnings": warnings.copy()}
    remaining = 64 * 1024 - _size(result)
    for item in ranked:
        entry = {k: v for k, v in item.items() if k != "content"}
        cost = _size(entry) + 2
        if cost >= remaining:
            break
        result["outline"].append(entry)
        remaining -= cost
    return result


def open_slice(url: str, slice_id: str, account=None) -> dict:
    result = {"slice_id": slice_id, "content": "", "warnings": []}
    if _size(result) > 256 * 1024 - 1024:
        return {"slice_id": "", "content": "", "warnings": ["Invalid slice ID."]}
    try:
        _, slices, warnings = _page(url, account)
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        result["warnings"].append(_failure(exc))
        return result
    result["warnings"] = warnings.copy()
    if slice_id not in slices:
        result["warnings"].append("Unknown slice ID.")
        return result
    content = slices[slice_id]["content"]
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
