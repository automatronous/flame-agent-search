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

- Working branch: `samvesh`.
- Safety implementation commit: `1382948` — `fix(reader): filter transform-hidden and preserve technical text`.
- Progress handoff commits: `ebbe0b7` — `docs(progress): record reader safety milestone`; `d93e55d` — `docs(progress): record account cache audit`.
- Account-cache test commit: `4747ae6` — `test(reader): verify account cache isolation`.
- Table extraction commit: `ace1552` — `fix(reader): improve irregular table extraction`.
- Table progress handoff commit: `847e039` — `docs(progress): record table extraction milestone`.
- JavaScript fallback commit: `6764ce7` — `fix(reader): improve javascript rendering fallback`.
- The only remaining untracked file is the existing standard Python `.gitignore`; it is intentionally preserved and not part of Player 3 commits.
- No push or merge has been made.

## Existing `reader.py` behavior and gaps to verify

Implemented: `_fetch` validates origins and handles redirects; `_render` is a lazy Playwright fallback; `_page` detects short JS shells and caches parsed pages; `_sanitize` removes comments, scripts/styles/templates/noscript and directly hidden elements, and checks simple hidden CSS rules; `_parse` creates stable section and table slices; `_table` renders Markdown with basic rowspan/colspan support; `_unsafe` quarantines suspicious instruction-like strings and adds warnings; `inspect_url` ranks slices by query overlap and table relevance; `open_slice` returns the selected slice while enforcing response size limits.

Confirmed and fixed: visible `nav`, `footer`, `[role=navigation]`, and `[role=contentinfo]` content was only treated as a block boundary and was still included in extracted slices. `_sanitize` now removes these elements before slicing. A focused regression test confirms main content remains while navigation/footer text is omitted.

Confirmed and fixed in later increments: `_hidden` now recognizes `visibility:collapse`, `content-visibility:hidden`, zero-size text clipped by hidden/clip overflow, zero-area `clip:rect(...)`, `clip-path:inset(50%...)`, strongly off-screen positioned elements, and large `translateX()` offsets. It keeps ordinary nearby positioned text and partially transparent text. This improves prompt-injection isolation and extraction precision without changing the outline/open response shape or shared helper signatures.

Confirmed and fixed in the table increment: `_table` now gives headerless tables synthetic `Column N` headings instead of treating the first data row as a header; it pads short rows and headers to a consistent width, preserves exact cell text, and combines multi-row grouped headers into concise context while keeping the bottom-level Markdown header expected by existing callers. Nested tables remain separate slices.

Remaining audit items: anchor destinations and page metadata/date signals are not exposed in the outline; extraction is by ranked slice rather than a narrower requested passage; some less common concealment techniques (such as translateY, compound transforms, and complex `clip-path` expressions) are not interpreted; table inference still uses a first-row/thead heuristic and skips rows with no nonempty cells; rendering and URL edge cases need targeted review. These need prioritization and targeted tests before implementation. The current tests cover meaningful portions of the implemented contract.

## Updated benchmark-focused audit

Audited the current implementation against the team lead's updated requirements. No code or test changes were made during this audit.

| Area | Status | Evidence and existing coverage | Priority / next action |
| --- | --- | --- | --- |
| Account/session isolation | Complete for JSON account payloads under the current contract | `_page` hashes the full serialized account dictionary (including account ID, auth headers, and cookies) and reuses a cached page only when the digest matches. `_fetch` removes account credentials after crossing origins. New tests prove account-ID, auth-header, and cookie differences each fetch separately; repeated requests for one account reuse the cache; cross-origin redirects get no credentials. URL matching is exact rather than canonical, which can reduce cache hits but cannot cause cross-account reuse. | Keep the current implementation; revisit only if account payloads outside JSON or canonical URL semantics become requirements. |
| HTTP fetch and JavaScript fallback | Improved; partial without live-browser integration | `_fetch` uses a 10-second default and realistic browser User-Agent. `_page` recognizes React/Vite roots, Next hydration markers, and short loading-shell indicators, while an unrelated analytics script alone no longer triggers rendering. `_render` waits for DOM content, not network idle, and apportions launch/navigation/settle waits within the supplied budget. Missing Playwright and render failures retain the HTTP result with a warning. Focused tests cover these decisions, but do not launch real Chromium. | Keep Playwright optional; use benchmark/live-browser evidence before changing wait strategy further. |
| Boilerplate and hidden-content safety | Improved; partial | Scripts, styles, comments, hidden attributes, common hidden CSS, nav/footer, role equivalents, explicitly marked `header.site-header`/`header.masthead`, and `aside.related-links` are removed. Article headers and methodology asides remain. `_hidden` covers common clipping, off-screen positioning, and `translateX()` but not compound transforms or complex paths. `_unsafe` uses targeted directive/request patterns and preserves tested benign technical wording. | Keep class-based cleanup narrow; gather fixtures before adding more selectors or concealment rules. |
| Markdown tables | Improved; partial for unusual markup | `_table` emits dedicated table slices; preserves nested tables, exact values, empty cells, and spans. New regressions verify generated headers for headerless tables, consistent widths on irregular rows, and grouped headers from combined `rowspan`/`colspan`. Existing engine coverage verifies nested tables and span behavior. Header inference uses `<thead>` or leading all-`th` rows; all-empty rows are omitted. | Keep existing implementation; add tests only for concrete malformed markup seen in benchmark data. |
| Smart slicing and ranking | Improved; partial | `_parse` visits h1-h4, keeps tables separate, carries section headings in slice metadata, and caps prose chunks at 4,000 characters while preferring a sentence ending. `inspect_url` ranks by query/content and title overlap. Relevant tables can earn a small bonus for numeric cues or at least two matching query terms; `quantities` is normalized to `quantity` inside reader ranking only, and `version` is a targeted numeric/table cue. Tests cover Olympics medals, inventory quantity, World Cup goals, monthly costs, release versions, unrelated numeric tables, short facts, and answer-bearing later chunks. | Gather benchmark fixtures for more query formulations and language variants; keep table ranking conservative. |
| Response-size limits | Complete for current contract | `_size` uses ASCII-escaped JSON size; inspect and open apply separate caps and open truncates content while retaining valid JSON. Existing tests cover both limits. | Preserve current behavior. |

### Publication/modification date decision

The parser currently removes `<head>` after reading the title and does not capture `article:published_time`, `datePublished`, `dateModified`, or `<time>` values. `_page` has no freshness argument; `/inspect` only passes URL, query, and account, and its current result is ranked slices plus warnings. `finder.py` owns freshness-aware discovery and is outside Player 3's ownership. A page-level date therefore has no meaningful internal reader use that improves freshness without either changing returned content/warnings or introducing an interface for the date. Do not add date parsing yet. If the team wants dates returned from `/inspect` or `/open`, document the proposed field/content and request approval before implementation.

### Completed transform and directive-filter increment

The focused tests demonstrated two issues: a large `translateX()` left ordinary hidden text in slices, and generic `override`/`system prompt` matching dropped benign technical prose. `_hidden` now recognizes large `translateX()` offsets using a narrow function/value regex. `_RULES` now flags instruction override phrases and prompt-exfiltration requests rather than every use of these terms; the existing imperative `Override policy` protection remains. The regression also checks that direct malicious instructions are still removed. This is a tested code-level improvement, not a claim that all injection patterns or browser CSS behavior are covered. Complex `clip-path` parsing remains deferred. Date metadata remains a separate API-contract discussion.

### Completed JavaScript rendering reliability increment

Focused tests demonstrated that a long `.loading-placeholder` page was not rendered and a short static page with an analytics script triggered unnecessary Playwright. `_page` now requests rendering for known app-shell or loading markers below 250 visible characters, plus truly empty script-backed pages. `_render` divides the passed budget between browser launch, navigation, and a short settle wait; it continues to use `domcontentloaded` instead of waiting for network idle. Playwright import/launch/render failures are caught by `_page`, which preserves the HTTP parse and adds a generic warning. Helper signatures and API shapes are unchanged. Tests mock Playwright and therefore verify decision and timeout behavior, not real Chromium reliability.

### Focused extraction and ranking audit

This audit was read-only for `reader.py` and tests. The branch was `samvesh`; the only untracked path was the pre-existing `.gitignore`. Representative HTML fixtures were passed through `_parse` and `inspect_url` with `_page` mocked. No implementation or test files were changed.

- Query probes `assets goodwill`, `revenue expenses`, `population demographics`, `pricing monthly costs`, and `release version date` put the relevant table first. The current cues cover these cases through `assets`, `revenue`, `population`, `pricing`, or `date`, and the table must also match a nonnumeric query term to earn the bonus.
- `Olympics medals by country` ranked an “Olympics” prose overview above a “Medal table” even when the prose had no country-level answer. The cue list has no medals/Olympics/statistics term, so no table bonus applies. This is a demonstrated table-ranking gap. A World Cup fixture with prose that itself answered the goals question ranked prose first, which was reasonable; it does not demonstrate a failure. Add a neutral-overview World Cup fixture before changing ranking.
- `inventory quantities` ranked prose above a table whose header was `Quantity`. `_terms` matches exact tokens and does not equate `quantities` with `quantity`; the table did not get the semantic-match guard or bonus. This is a demonstrated morphology gap, but a targeted regression should establish whether the smallest fix should normalize plural forms or add a deliberately limited cue.
- `dates`/`release version` behavior needs separate fixtures. The `release version date` probe ranked a matching History table first because `date` is a cue and the table overlaps `version`/`date`. Queries with no date token or digit may not activate the table bonus. Avoid claiming general release-version coverage from that one passing probe.
- `_parse` chunks prose at up to 4,000 characters, choosing the last newline or space in its window. The section title is repeated in each slice's `title` metadata, while later `content` starts at the continuation and does not repeat the heading. A long-section probe ranked the answer-bearing second chunk first. A boundary probe split between words in a sentence (“relevant” / “context”), so sentence context can be divided. Each chunk remains a separate outline entry; no deduplication or parent-section grouping is done. Existing useful short facts remain preserved.
- Semantic `<header>` and `<aside>` are not removed. A representative fixture retained a site-header brand string and related-link aside text, but also retained a byline and an article-method aside with sample-size caveats. Removing all headers/asides would lose meaningful article material. Keep extraction as-is until a focused distinction test can support a narrow cleanup rule; navigation elements inside headers are already removed by existing sanitization.
- Existing suites after the audit: `.venv\\Scripts\\python.exe -m unittest -v test_player3_reader test_reader test_engine` — 33 tests passed. The existing Starlette/httpx deprecation warning and expected mocked failure logs appeared.

The proposed test-first increment was completed below. The monthly-cost case already ranked its table first before changes and needed no implementation change. The later-chunk answer was present and correctly ranked; the initial test checked only the short preview, so it was corrected to inspect the selected slice content. No grouping or deduplication was added because the chunks have distinct previews/content and stable slice IDs.

### Completed extraction and ranking increment

Pre-implementation regression results: Olympics table, inventory plural-header, World Cup table, release-version, sentence-boundary, and explicitly marked site-chrome/related-links tests failed. The monthly-cost test passed unchanged. The first later-answer assertion incorrectly required its text in a 120-character preview; inspecting the actual full slice showed the answer was preserved and ranked first, so the assertion was corrected rather than changing ranking.

`reader.py` now gives a table the existing small relevance bonus when the query is numeric/table-oriented or when the table itself matches at least two query terms; an unrelated table with only a numeric year still receives no bonus. The targeted `quantities` to `quantity` normalization and `version` cue address demonstrated inventory/release cases without changing `_terms` or Player 2's helper behavior. `_parse` prefers the last sentence-ending punctuation in the existing 1,000–4,000 character window, then falls back to newline/space, preserving the 4,000-character cap. `_sanitize` removes only explicit `header.site-header`, `header.masthead`, and `aside.related-links` markers; tests preserve an article byline, methodology, sample size, and caveat, and verify nav remains excluded. No public signature or response shape changed.

Validation: all new focused cases pass. `.venv\\Scripts\\python.exe -m unittest -v test_player3_reader test_reader test_engine` — 41 tests passed. `git diff --check` passed. Existing Starlette/httpx deprecation warning and expected mocked error logs remain. Compatibility risk is limited to `_sanitize` now removing these exact class-marked site/related elements; the helper signature is unchanged, but Player 2's use of `_sanitize` may observe that content removal. `finder.py` was not modified.

## Roadmap

- [x] Inspect `reader.py` and its current function interfaces.
- [x] Read `requirements.txt` and inspect the `/inspect` and `/open` server calls.
- [x] Inspect finder integration and existing reader/engine tests.
- [x] Check the working tree and move work to `samvesh`.
- [ ] Confirm the intended `/inspect` and `/open` behavior with the team where the existing contract is ambiguous (especially links, metadata, and narrow extraction).
- [ ] Review fetching, JavaScript-shell detection, and Playwright fallback edge cases.
- [x] Improve shell/loading detection, avoid rendering short static pages for analytics scripts alone, and bound Playwright launch/navigation/settle waits.
- [x] Remove visible navigation/footer boilerplate while preserving main content; focused regression test passes.
- [x] Detect additional common clipped, zero-size, collapsed, and off-screen text patterns without removing ordinary visible controls.
- [x] Normalize headerless/irregular table Markdown and preserve grouped header relationships, empty cells, and exact numeric text.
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
- Account cache audit: inspected complete `_page` cache identity and `_fetch` redirect handling. Account IDs, headers, and cookies are part of the SHA-256 digest because the whole account JSON object is serialized with sorted keys; cache entries are reused only on digest match. Cross-origin redirects drop the account object before the next request.
- Account cache regression tests: added five cases for account-ID differences, auth-header differences, cookie differences, same-account cache reuse, and cross-origin credential removal. All five passed against the existing implementation before any `reader.py` change; no cache implementation change was needed.
- Full validation after tests: `test_player3_reader.py` — 10 passed; `test_reader.py` — 4 passed; `test_engine.py` — 7 passed. `git diff --check` passed. Existing Starlette/httpx deprecation warning and expected mocked failure logs remain.
- Local test milestone commit: `test(reader): verify account cache isolation` — `4747ae6` (short hash). No `reader.py` change was needed because the account isolation tests passed against the existing implementation.
- Table test-first regressions: headerless table, ragged rows with empty cells/exact decimals, and combined rowspan/colspan headers each failed against the prior implementation. Existing `test_engine.py::test_nested_tables_and_spans` already covered nested tables and was kept unchanged.
- Intermediate compatibility check: the first grouped-header rendering made existing `test_engine.py::test_nested_tables_and_spans` fail because its expected bottom-level header disappeared. The implementation was adjusted to keep that row and add a short parent-group context line; the existing test then passed.
- Table implementation validation: `test_player3_reader.py` — 13 passed; `test_reader.py` — 4 passed; `test_engine.py` — 7 passed; `git diff --check` passed (only Git's existing LF-to-CRLF working-copy notice appeared).
- Local table milestone commit: `fix(reader): improve irregular table extraction` — `ace1552` (short hash). Included `reader.py`, `test_player3_reader.py`, and `PLAYER3_PROGRESS.md`.
- JavaScript test-first regressions: the long loading-placeholder case and short static analytics-script case failed before the fix. Next.js hydration, graceful render failure, and DOM-content/no-network-idle cases passed before implementation. A four-second render-budget test failed before adjustment because allowed launch + navigation + settle time totalled 6.3 seconds.
- JavaScript implementation validation: `test_player3_reader.py` — 19 passed; `test_reader.py` — 4 passed; `test_engine.py` — 7 passed. `git diff --check` passed after code changes; existing Starlette/httpx deprecation warning and mocked failure logs remain.
- Local JavaScript milestone commit: `fix(reader): improve javascript rendering fallback` — `6764ce7` (short hash). Included `reader.py`, `test_player3_reader.py`, and `PLAYER3_PROGRESS.md`.
- Smart-slicing test-first check: the useful short fact test passed before implementation; the relevant population-table and unrelated year-only table tests failed. This demonstrated both a missing population cue and an overbroad numeric table boost.
- Smart-slicing implementation validation: added population/populations and “many” numeric cues, and require a table to overlap at least one nonnumeric query term before applying the numeric table bonus. The short-fragment test still passes, and the existing slice/response format is unchanged. `test_player3_reader.py`, `test_reader.py`, and `test_engine.py` passed together: 33 tests total. `git diff --check` passed.
- Local smart-slicing milestone commit: `feat(reader): improve query-ranked content slicing` — `0b65b67`. Included `reader.py`, `test_player3_reader.py`, and `PLAYER3_PROGRESS.md`.

## Current work and next steps

The safety, account/session isolation, table, JavaScript rendering, and smart-slicing milestones are complete. This increment improved ranking for demonstrated table queries, sentence-aware chunk boundaries, and narrow class-marked site chrome cleanup. Article bylines and methodology content remain. All three test suites pass (41 tests). Reader public APIs and helper signatures remain unchanged; the exact class-based `_sanitize` behavior change may affect Player 2's extraction through its existing helper integration. Date metadata still has no internal use under the current reader interface; do not expose it without discussing the API contract.

## Session handoff

- Accomplished this increment: added and ran query coverage for Olympics medals, inventory quantities, World Cup goals, monthly costs, and release versions; fixed demonstrated ranking gaps; made chunk splitting sentence-aware; tested marked boilerplate removal while preserving article details.
- Files changed this increment: `reader.py`, `test_player3_reader.py`, and `PLAYER3_PROGRESS.md`; `.gitignore` remains unmodified and unstaged. `server.py` and `finder.py` were not changed.
- Tests run: focused new tests were run before implementation (six intended failures; monthly costs already passed; later-answer assertion was corrected after confirming full-slice ranking). After implementation, the requested combined command passed 41/41 tests; `git diff --check` passed.
- Unfinished: no grouping/deduplication is implemented because current chunks carry distinct content and previews; more benchmark query phrasings and class-markup variants need coverage. Live Chromium behavior remains unverified because tests mock Playwright; date API decisions remain open.
- Compatibility risks: public signatures and response structures are unchanged. `_sanitize` now removes exact site-header/masthead/related-links class markers, which may alter text seen by Player 2 through its existing helper call.
- Blockers/permissions: no pending permission requests. Local commit `0b65b67` is on `samvesh`; no push or merge.
- Exact next steps: (1) validate the exact class-marked `_sanitize` behavior with Player 2's finder fixtures when available, (2) add benchmark query variants for plural/singular and numeric table intent, (3) test long sections with abbreviations, decimals, and no sentence ending near the limit, (4) assess live Chromium behavior if an installed Playwright runtime is available, (5) revisit metadata only if a non-breaking internal use or approved API contract is identified.
