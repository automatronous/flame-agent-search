# Player 3 Progress — Search for Agents

## Project overview

Quackathon × Hack the Flame 2.0, Produuck track: **Search for Agents**. The project is a local search service for AI agents running at `http://127.0.0.1:8787`. `POST /find` discovers and ranks pages, `POST /inspect` returns a query-ranked outline, and `POST /open` returns the content for a selected slice. Player 3 owns reliable fetching, page reading, extraction, and safety in `reader.py`.

## Team and integration

- Player 1 — API/orchestration, owns `server.py`. It calls `finder.find_results(query, role, freshness, source, account)`, `reader.inspect_url(url, query, account)`, and `reader.open_slice(url, slice_id, account)`.
- Player 2 — discovery/ranking/freshness, owns `finder.py`. It imports several reader helpers (`_fetch`, `_render`, `_sanitize`, `_origin`, `_terms`, `_clean`, `_unsafe`, `_REVIEW`, `_size`), so changes to those private helpers can affect discovery.
- Player 3 — reading/rendering/extraction, owns `reader.py` (this work).
- Player 4 — benchmark/testing/submission preparation; `test_engine.py`, `test_reader.py`, `run-benchmark.sh`, and submission work are not owned by Player 3.

## Repository audit

- `server.py`: FastAPI adapter with `Request`, `FindRequest`, `InspectRequest`, and `OpenRequest`; async `_reply` applies a 14-second timeout and stable fallback JSON. It does not need changes for the current reader contract.
- `reader.py`: currently implements HTTP(S)-only URL validation, account headers, bounded redirect handling with cross-origin credential removal, HTTP fetch, optional Playwright fallback, a bounded cache, sanitization, section/table slicing, query-based outline ranking, and bounded `/open` responses.
- `finder.py`: DDGS or custom `source.search_url` discovery and ranking. It shares reader helpers as noted above.
- `test_reader.py` and `test_engine.py`: unittest suites cover route contracts, cache behavior, sanitization, tables/spans, response limits, rendering fallback, finder ranking, credentials/redirects, and failures. They were inspected but not run during this initial audit.
- `requirements.txt`: `fastapi`, `uvicorn`, `pydantic`, `httpx`, `beautifulsoup4`, `duckduckgo-search`; Playwright is documented as optional and is not a listed dependency.
- `README.md` currently contains only the project title. `.venv/` exists. `run-benchmark.sh` is present.

## Git state

- Working branch: `samvesh` (created from the checked-out `main` commit because no local `samvesh` branch existed).
- Starting state was `main` at `d4ca55a`, matching `origin/main`, with only untracked `.gitignore`.
- `.gitignore` is a standard Python ignore file and was kept as useful user work.
- No commit, push, or merge has been made. Current application change is limited to `reader.py`.

## Existing `reader.py` behavior and gaps to verify

Implemented: `_fetch` validates origins and handles redirects; `_render` is a lazy Playwright fallback; `_page` detects short JS shells and caches parsed pages; `_sanitize` removes comments, scripts/styles/templates/noscript and directly hidden elements, and checks simple hidden CSS rules; `_parse` creates stable section and table slices; `_table` renders Markdown with basic rowspan/colspan support; `_unsafe` quarantines suspicious instruction-like strings and adds warnings; `inspect_url` ranks slices by query overlap and table relevance; `open_slice` returns the selected slice while enforcing response size limits.

Confirmed and fixed: visible `nav`, `footer`, `[role=navigation]`, and `[role=contentinfo]` content was only treated as a block boundary and was still included in extracted slices. `_sanitize` now removes these elements before slicing. A focused regression test confirms main content remains while navigation/footer text is omitted.

Confirmed and fixed in the next increment: `_hidden` did not recognize several visual concealment methods, so hidden text could enter page slices and be read by `/open`. It now recognizes `visibility:collapse`, `content-visibility:hidden`, zero-size text clipped by hidden/clip overflow, zero-area `clip:rect(...)`, `clip-path:inset(50%...)`, and strongly off-screen positioned elements. It keeps ordinary nearby positioned text and partially transparent text. This improves prompt-injection isolation and extraction precision without changing the outline/open response shape or shared helper signatures.

Remaining audit items: anchor destinations and page metadata/date signals are not exposed in the outline; extraction is by ranked slice rather than a narrower requested passage; some less common concealment techniques (such as transforms or complex `clip-path` expressions) are not interpreted; rendering and URL edge cases need targeted review. These need prioritization and targeted tests before implementation. The current tests cover meaningful portions of the implemented contract.

## Updated benchmark-focused audit

Audited the current implementation against the team lead's updated requirements. No code or test changes were made during this audit.

| Area | Status | Evidence and existing coverage | Priority / next action |
| --- | --- | --- | --- |
| Account/session isolation | Partial, behavior appears isolated | `_page` compares a SHA-256 digest of serialized account data before reusing a cache entry; `_fetch` strips account data after a cross-origin redirect. `test_engine.py::test_credentials_and_redirects` checks distinct header values across accounts. Cache key uses the exact URL, and there is no direct cookie/account-ID isolation regression. | Verify account-ID/cookie separation with a focused test before altering this code. |
| HTTP fetch and JavaScript fallback | Partial | `_fetch` has a 10-second default and browser User-Agent. `_page` detects short root/hydration shells and calls optional Playwright; `_render` waits for `domcontentloaded` plus 800 ms, not network idle. Existing engine tests cover a mocked render result, not real shell/loading-marker variants. | Leave architecture intact; only address a demonstrated shell detection/fallback gap. |
| Boilerplate and hidden-content safety | Partial | Scripts, styles, comments, hidden attributes, common hidden CSS, nav/footer, and role equivalents are removed. Current markup does not remove semantic `header` or `aside`. `_hidden` covers selected clipping/position cases but not transforms or complex paths. `_unsafe` removes matching text before previews, but generic `override` and `system prompt` matches can discard legitimate technical text; warnings contain reason labels, not source text. | First propose focused tests for a transform-hidden directive and a benign technical sentence containing these terms. Keep changes tied to demonstrated cases. |
| Markdown tables | Partial | `_table` emits dedicated table slices and handles nested tables, spans, escaped pipes, and values. Existing `test_reader.py` and `test_engine.py` cover tables and spans. Rows with no explicit header are treated as the first Markdown header; irregular rows may have inconsistent cell counts. | Defer unless a benchmark-like fixture demonstrates malformed/lost table relationships. |
| Smart slicing and ranking | Partial | `_parse` visits h1-h4 and keeps tables separate. `inspect_url` ranks by query overlap, title overlap, and a numeric-query table boost. It does not enforce the suggested ~40-character minimum. Current tests verify ranking and stable IDs, not short-fragment behavior. | Defer in this increment; avoid changing ordering or slice behavior without a precise fixture. |
| Response-size limits | Complete for current contract | `_size` uses ASCII-escaped JSON size; inspect and open apply separate caps and open truncates content while retaining valid JSON. Existing tests cover both limits. | Preserve current behavior. |

### Publication/modification date decision

The parser currently removes `<head>` after reading the title and does not capture `article:published_time`, `datePublished`, `dateModified`, or `<time>` values. `_page` has no freshness argument; `/inspect` only passes URL, query, and account, and its current result is ranked slices plus warnings. `finder.py` owns freshness-aware discovery and is outside Player 3's ownership. A page-level date therefore has no meaningful internal reader use that improves freshness without either changing returned content/warnings or introducing an interface for the date. Do not add date parsing yet. If the team wants dates returned from `/inspect` or `/open`, document the proposed field/content and request approval before implementation.

### Completed transform and directive-filter increment

The focused tests demonstrated two issues: a large `translateX()` left ordinary hidden text in slices, and generic `override`/`system prompt` matching dropped benign technical prose. `_hidden` now recognizes large `translateX()` offsets using a narrow function/value regex. `_RULES` now flags instruction override phrases and prompt-exfiltration requests rather than every use of these terms; the existing imperative `Override policy` protection remains. The regression also checks that direct malicious instructions are still removed. This is a tested code-level improvement, not a claim that all injection patterns or browser CSS behavior are covered. Complex `clip-path` parsing remains deferred. Date metadata remains a separate API-contract discussion.

## Roadmap

- [x] Inspect `reader.py` and its current function interfaces.
- [x] Read `requirements.txt` and inspect the `/inspect` and `/open` server calls.
- [x] Inspect finder integration and existing reader/engine tests.
- [x] Check the working tree and move work to `samvesh`.
- [ ] Confirm the intended `/inspect` and `/open` behavior with the team where the existing contract is ambiguous (especially links, metadata, and narrow extraction).
- [ ] Review fetching, JavaScript-shell detection, and Playwright fallback edge cases.
- [x] Remove visible navigation/footer boilerplate while preserving main content; focused regression test passes.
- [x] Detect additional common clipped, zero-size, collapsed, and off-screen text patterns without removing ordinary visible controls.
- [ ] Review other visible boilerplate and less common hidden-content patterns against fixtures.
- [ ] Review section, link, metadata/date, and table extraction needs while preserving existing response shapes.
- [x] Make focused `reader.py` changes, run relevant reader/engine tests, and record actual results.
- [x] Check integration and update this handoff.

## Dependencies and questions for other players

- Player 1: confirm whether `/inspect` outline items may gain link/metadata fields, or must remain the current `slice_id/kind/title/preview` shape.
- Player 2: reader helpers used by `finder.py` are de facto integration points; coordinate before changing their signatures or behavior.
- Player 4: agree on any expected benchmark cases for links, metadata, page boilerplate, and exact extraction before claiming those requirements are complete.

## Produuck plugin check

The installed `produck@produck` plugin is enabled. Its listed skills support drawing the hackathon theme and finding or saving reusable Produuck workflows. Those capabilities do not currently help implement or test the local Python reader, so no plugin skill was used. The plugin remains optional to the search engine.

## Testing history

- Initial audit: inspected `test_reader.py` and `test_engine.py`; did not execute tests. No test result is claimed.
- Baseline before implementation: `.venv\\Scripts\\python.exe -m unittest -v test_reader` — 4 tests passed; `test_engine` — 7 tests passed.
- Test-first regression: added `test_player3_reader.py::Player3ReaderTest.test_navigation_and_footer_are_excluded_from_page_slices`. It failed before the fix because `Products` and `Cookie settings` were present in slices.
- After implementation: `.venv\\Scripts\\python.exe -m unittest -v test_player3_reader test_reader test_engine` — 12 tests passed. TestClient emitted an existing Starlette deprecation warning about using `httpx`; the suite also logged expected mocked `RuntimeError` and timeout cases.
- Hidden-content baseline: the same combined command passed 12 tests before new hidden-content tests were added.
- Test-first hidden-content regressions: added tests for clipped/zero-size/collapsed text and far off-screen stylesheet content, with controls for ordinary positioned and partially transparent text. Both new tests failed before the fix because the hidden strings were returned.
- After hidden-content fix: `.venv\\Scripts\\python.exe -m unittest -v test_player3_reader test_reader test_engine` — 14 tests passed. Existing TestClient deprecation warning and expected mocked error logs remain.
- `git diff --check` — passed with no whitespace errors.
- Updated benchmark audit: read-only review of current `reader.py`, the reader calls in `server.py`, and relevant existing tests; no tests run and no code changed in this audit session.
- Test-first transform/directive increment: new transform-hidden and benign technical-content tests both failed before implementation. The first test was changed from directive text to ordinary hidden pricing text after discovering the prompt filter masked the CSS gap.
- Validation after implementation: `.venv\\Scripts\\python.exe -m unittest -v test_player3_reader` — 5 passed; `... -m unittest -v test_reader` — 4 passed; `... -m unittest -v test_engine` — 7 passed. `git diff --check` passed. Existing Starlette/httpx deprecation warning and mocked error logs remain.
- Local commit: `fix(reader): filter transform-hidden and preserve technical text` — `1382948` (short hash).

## Current work and next steps

Three safety increments are complete: navigation/footer removal; stronger clipped, zero-size, collapsed, and off-screen detection; and large `translateX()` detection with narrower prompt-injection rules that preserve benign technical text. Focused and existing reader/engine suites pass. Reader public APIs and `finder.py` helper integrations are unchanged. Date metadata still has no internal use under the current reader interface; do not expose it without discussing the API contract.

## Session handoff

- Accomplished: audited current reader against updated requirements; added test-first transform-hidden and false-positive coverage; fixed both demonstrated safety gaps.
- Files changed: `reader.py`, `test_player3_reader.py`, and `PLAYER3_PROGRESS.md`; `.gitignore` remains unmodified and unstaged.
- Tests run: both new targeted tests failed before the fix; after the fix, Player 3 tests 5/5, reader tests 4/4, and engine tests 7/7 passed; `git diff --check` passed.
- Unfinished: other benchmark gaps are listed above, including cache edge tests, header/aside cleanup, table irregularities, meaningful short-fragment handling, and any date API decision.
- Blockers/permissions: no pending permission requests. Commit `1382948` is local on `samvesh`; no push or merge was done.
- Exact next steps: (1) audit and add account/session cache isolation tests, (2) assess header/aside boilerplate and prompt-filter edge cases, (3) review table irregularity and slicing gaps, (4) revisit metadata only if a non-breaking internal use or approved API contract is identified.
