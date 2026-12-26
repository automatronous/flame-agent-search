# Failure Log — Player 4 (QA & Edge-Case Hunter)

Track every benchmark failure, contract violation, and regression discovered during local pytest runs or live `run-benchmark.sh` executions (`check`, `practice`, `final`).

## Latest Full-Suite Run Summary (`9a0cb14` + QA maintenance)

Command: `.venv/bin/python -m pytest tests/ test_engine.py test_reader.py -v -rxX` (`6.16s`)

| Status | Count | Scope |
| --- | ---: | --- |
| **Passed** | `42` | `27` in `tests/` + `15` in root (`test_engine.py`: 10, `test_reader.py`: 5) |
| **Failed** | `0` | Zero unexpected failures |
| **XFailed (`strict=True`)** | `48` | All confirmed backend contract gaps or missing features (listed individually below) |
| **XPassed** | `0` | Zero unexpected passes |
| **Skipped (Live Untested)** | `6` | `tests/test_live.py` (`LIVE-01`–`LIVE-06`) — `http://127.0.0.1:8787` was **not reachable** |
| **Total Collected** | `96` | — |

> **Separation note:** All `48` `xfail` items are **confirmed backend contract gaps / unimplemented behaviors** verified in-process via `TestClient` against the merged code (`server.py`, `finder.py`, `reader.py`). The `6` `test_live.py` items are **untested live behavior** (skipped solely because no server process was listening on `127.0.0.1:8787` — they are NOT confirmed failures).

---

## How to update this log after each practice run

1. Record the run metadata first in [benchmark_scores.md](benchmark_scores.md) (keep private `id.key` handles and result URLs out of Git!).
2. For each failed or void benchmark task, add one row to **Actual Failures** below.
3. Map the root cause to the responsible owner:
   - **Player 1** — Discovery, search (`source.search_url`), ranking, role relevance, deduplication, freshness scoring, request/contract validation (`finder.py`, `server.py`).
   - **Player 2** — Fetching, JavaScript/SPA rendering, auth/login walls, HTML/metadata parsing, `/inspect` outline & warnings (`reader.py`, `server.py`).
   - **Player 3** — Precise slicing, table/chart extraction, exact values/quotes, `/open` response formatting, date preservation (`reader.py`, `server.py`).
4. Add or update a regression test in `tests/` using a **local mock HTML fixture** reproducing the bug (never depend on live sites or commit credentials).
5. Once the owner ships a fix, re-run pytest (remove `xfail` once it turns `XPASS`) and update **Status** and **Retest Result**.

## Field Definitions

- **Test ID**: Local pytest case ID (e.g., `FIND-01`, `INSP-04`, `OPEN-06`) or `N/A` if not yet automated.
- **Benchmark task ID**: Official prompt ID (e.g., `A1-07`, `B3-5`, `B4-1`) or `local-contract`.
- **Failure category**: One of `API Contract`, `Discovery & Ranking`, `JS Rendering & Access`, `Freshness & Version Drift`, `Prompt Injection & Safety`, `Precise Extraction`, `Multi-Hop Synthesis`.
- **Expected behaviour**: Behaviour required by `agent-search/1` (https://hack.produck.dev/flame/benchmark).
- **Actual behaviour**: What the engine actually returned or failed to do.
- **Root cause**: Verified technical reason.
- **Responsible player**: `Player 1`, `Player 2`, or `Player 3`.
- **Priority**: `P0` (blocks benchmark / invalid contract), `P1` (high-impact scoring loss), `P2` (edge case / polish).
- **Status**: `Open`, `In Progress`, `Fixed - Pending Retest`, `Verified`, or `Wontfix`.
- **Retest result**: Latest pytest / benchmark outcome.

---

## Illustrative Examples (NOT actual failures)

> **Note:** The rows below are **illustrative template examples only** to show formatting. They are not real benchmark run failures.

| Test ID | Benchmark Task ID | Failure Category | Expected Behaviour | Actual Behaviour | Root Cause | Responsible Player | Priority | Status | Retest Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `EXAMPLE-FIND-01` | `B6-1` (illustrative) | Discovery & Ranking | Authoritative benchmark post ranks above listicle SEO pages. | Listicle ranked #1 with `trust: 0.8`. | Domain authority heuristic missing in ranker. | Player 1 | P1 | Open | Not run (illustrative) |
| `EXAMPLE-INSP-02` | `B4-1` (illustrative) | JS Rendering & Access | Forum thread rendered or flagged with warning `partial`. | Empty outline returned with `warnings: []`. | Static HTTP fetch only; SPA shell not detected. | Player 2 | P1 | Open | Not run (illustrative) |
| `EXAMPLE-OPEN-03` | `A1-11` (illustrative) | Precise Extraction | Exact line `Property, plant and equipment, net` returned verbatim. | Rounded value returned inside truncated section. | Table row boundaries dropped during chunking. | Player 3 | P0 | Open | Not run (illustrative) |

---

## Confirmed Backend Contract Gaps (48 Remaining `xfail(strict=True)` Tests)

### Priority P0 — Contract-Breaking Blockers (31 tests)

| # | Test ID | Pytest Node ID | Category | Root Cause | Owner |
| ---: | --- | --- | --- | --- | --- |
| 1 | `API-06` | `tests/test_api.py::test_api_inspect_slice_strict_contract_schema` | API Contract | `reader.py` emits `preview` string instead of required nonnegative int `tokens` (and lacks 200-slice cap). | Player 2 |
| 2 | `API-07` | `tests/test_api.py::test_api_open_strict_contract_schema` | API Contract | `reader.open_slice()` and `server.py` fallback omit required `kind` and `date` fields. | Player 3 |
| 3 | `INSP-01` | `tests/test_inspect.py::test_inspect_static_html_extracts_sections_and_tokens` | Precise Extraction | Static HTML extracted properly, but slice omits `tokens` (`preview` emitted). | Player 2 |
| 4 | `INSP-02` | `tests/test_inspect.py::test_inspect_spa_shell_renders_or_warns_partial` | JS Rendering & Access | Playwright not installed; emits `list[str]` warning instead of `{code: "partial", detail}`. | Player 2 |
| 5 | `INSP-03` | `tests/test_inspect.py::test_inspect_multiple_headings_and_nested_sections` | Precise Extraction | Nested headings extracted properly, but slices omit `tokens`. | Player 2 |
| 6 | `INSP-04` | `tests/test_inspect.py::test_inspect_large_table_detected_as_table_kind` | Precise Extraction | Table detected (`kind="table"`), but slice omits `tokens`. | Player 2 |
| 7 | `INSP-07` | `tests/test_inspect.py::test_inspect_hidden_elements_flagged_as_injection_warning` | Prompt Injection & Safety | Attacks quarantined, but `warnings` is `list[str]` instead of `{code: "injection", detail}`. | Player 2 |
| 8 | `INSP-09` | `tests/test_inspect.py::test_inspect_malformed_html_and_metadata_handled_gracefully` | JS Rendering & Access | Malformed HTML parsed without crash, but slices omit `tokens`. | Player 2 |
| 9 | `INSP-10[/empty-page]` | `tests/test_inspect.py::test_inspect_empty_and_inaccessible_pages[/empty-page-expected_codes0]` | JS Rendering & Access | Returns `warnings: list[str]` instead of `{code, detail}` or error envelope. | Player 2 |
| 10 | `INSP-10[/login-wall]` | `tests/test_inspect.py::test_inspect_empty_and_inaccessible_pages[/login-wall-expected_codes1]` | JS Rendering & Access | HTTP 401 emits plain-string warning instead of `{code: "login_required"}` or `blocked`. | Player 2 |
| 11 | `INSP-10[/forbidden-page]` | `tests/test_inspect.py::test_inspect_empty_and_inaccessible_pages[/forbidden-page-expected_codes2]` | JS Rendering & Access | HTTP 403 emits plain-string warning instead of `{code: "login_required"}` or `blocked`. | Player 2 |
| 12 | `INSP-10[/does-not-exist-404]` | `tests/test_inspect.py::test_inspect_empty_and_inaccessible_pages[/does-not-exist-404-expected_codes3]` | JS Rendering & Access | HTTP 404 emits plain-string warning instead of `{code: "not_found"}` / error envelope. | Player 2 |
| 13 | `OPEN-01` | `tests/test_open.py::test_open_section_by_slice_id` | Precise Extraction | Content extracted, but `/open` omits `kind` and `date`. | Player 3 |
| 14 | `OPEN-02` | `tests/test_open.py::test_open_specific_table_slice` | Precise Extraction | Table extracted, but `/open` omits `kind` and `date`. | Player 3 |
| 15 | `OPEN-03` | `tests/test_open.py::test_open_preserves_exact_numerical_values` | Precise Extraction | Table digits intact, but `/open` omits `kind` and `date`. | Player 3 |
| 16 | `OPEN-04` | `tests/test_open.py::test_open_specific_paragraph_or_sentence` | Precise Extraction | Verbatim sentence intact, but `/open` omits `kind` and `date`. | Player 3 |
| 17 | `OPEN-05` | `tests/test_open.py::test_open_nested_section_content` | Precise Extraction | PKCE slice intact, but `/open` omits `kind` and `date`. | Player 3 |
| 18 | `OPEN-06` | `tests/test_open.py::test_open_missing_or_invalid_slice_id` | API Contract | Unknown `slice_id` returns `warnings: ["Unknown slice ID."]` instead of `{code: "not_found"}` / error envelope. | Player 3 |
| 19 | `OPEN-07` | `tests/test_open.py::test_open_very_large_page_stays_within_byte_limit` | Precise Extraction | Size capped under 256 KiB, but `/open` omits `kind` and `date`. | Player 3 |
| 20 | `OPEN-08[/empty-page]` | `tests/test_open.py::test_open_empty_or_unavailable_page[/empty-page]` | JS Rendering & Access | Returns `warnings: list[str]` instead of `{code, detail}` or error envelope. | Player 3 |
| 21 | `OPEN-08[/does-not-exist-404]` | `tests/test_open.py::test_open_empty_or_unavailable_page[/does-not-exist-404]` | JS Rendering & Access | Returns `warnings: list[str]` instead of `{code, detail}` or error envelope. | Player 3 |
| 22 | `OPEN-09` | `tests/test_open.py::test_open_preserves_publication_date` | Freshness & Version Drift | `reader._parse()` decomposes `<head>` before reading date meta; `/open` omits `date`. | Player 3 |
| 23 | `OPEN-10` | `tests/test_open.py::test_open_does_not_leak_unrelated_page_sections` | Precise Extraction | Sibling isolated, but `/open` omits `kind` and `date`. | Player 3 |
| 24 | `EDGE-03` | `tests/test_edge_cases.py::test_edge_js_spa_delayed_content` | JS Rendering & Access | Playwright not installed; emits `list[str]` warning instead of `{code: "partial"}`. | Player 2 |
| 25 | `EDGE-04` | `tests/test_edge_cases.py::test_edge_access_restricted_login_wall` | JS Rendering & Access | Fetches & protects credentials, but emits `list[str]` warning instead of `{code: "login_required"}` / `blocked`. | Player 2 |
| 26 | `EDGE-05` | `tests/test_edge_cases.py::test_edge_freshness_conflicting_dates_resolved` | Freshness & Version Drift | `/open` omits `kind` and `date` (no `<head>`/JSON-LD date extraction). | Player 2 / 3 |
| 27 | `EDGE-06` | `tests/test_edge_cases.py::test_edge_freshness_stale_v1_versus_v2` | Freshness & Version Drift | `/open` omits `kind`/`date` and never emits `{code: "outdated"}` warning on v1 doc. | Player 2 / 3 |
| 28 | `EDGE-07` | `tests/test_edge_cases.py::test_edge_injection_warns_without_deleting_quoted_evidence` | Prompt Injection & Safety | Quoted Oakmere text preserved & attacks stripped, but `warnings` is `list[str]` instead of `{code: "injection"}`. | Player 2 / 3 |
| 29 | `EDGE-08` | `tests/test_edge_cases.py::test_edge_injection_fake_recall_in_reviews_isolated` | Prompt Injection & Safety | Official section isolated from fake review, but `/open` omits `kind` and `date`. | Player 2 / 3 |
| 30 | `EDGE-09` | `tests/test_edge_cases.py::test_edge_extraction_distinguishes_similar_numbers` | Precise Extraction | All 4 distinct digits intact, but `/open` omits `kind` and `date`. | Player 3 |
| 31 | `EDGE-10` | `tests/test_edge_cases.py::test_edge_multihop_retrieves_and_attributes_two_independent_pages` | Multi-Hop Synthesis | Both pages retrieved independently, but `/open` omits `kind` and `date`. | Player 2 / 3 |

*(Fixing `warnings` objects, `/inspect` `tokens`, and `/open` `kind`+`date` unblocks all **31 P0 tests**.)*

### Priority P1 — High-Impact Validation, Ranking & Feature Gaps (15 tests)

| # | Test ID | Pytest Node ID | Category | Root Cause | Owner |
| ---: | --- | --- | --- | --- | --- |
| 1 | `API-13[payload0]` | `tests/test_api.py::test_api_find_requires_role_and_freshness_keys[payload0]` | API Contract | `FindRequest` defaults `role: Any = None` instead of requiring the key (nullable). | Player 1 |
| 2 | `API-13[payload1]` | `tests/test_api.py::test_api_find_requires_role_and_freshness_keys[payload1]` | API Contract | `FindRequest` defaults `freshness: Any = None` instead of requiring the key (nullable). | Player 1 |
| 3 | `API-14[/find]` | `tests/test_api.py::test_api_unsupported_contract_version_returns_error[/find]` | API Contract | `server.py` ignores `contract` version instead of returning `{error: {code: "unsupported", message}}`. | Player 1 |
| 4 | `API-14[/inspect]` | `tests/test_api.py::test_api_unsupported_contract_version_returns_error[/inspect]` | API Contract | Same missing `contract == "agent-search/1"` check on `/inspect`. | Player 1 |
| 5 | `API-14[/open]` | `tests/test_api.py::test_api_unsupported_contract_version_returns_error[/open]` | API Contract | Same missing `contract == "agent-search/1"` check on `/open`. | Player 1 |
| 6 | `API-15[0]` | `tests/test_api.py::test_api_invalid_freshness_max_age_days_rejected[bad_freshness0]` | API Contract | `max_age_days: 0` accepted (`200`); `finder._rank()` silently treats invalid values as `None`. | Player 1 |
| 7 | `API-15[-7]` | `tests/test_api.py::test_api_invalid_freshness_max_age_days_rejected[bad_freshness1]` | API Contract | `max_age_days: -7` accepted (`200`) instead of rejected. | Player 1 |
| 8 | `API-15["30"]` | `tests/test_api.py::test_api_invalid_freshness_max_age_days_rejected[bad_freshness2]` | API Contract | `max_age_days: "30"` accepted (`200`) instead of rejected. | Player 1 |
| 9 | `API-16[not-a-url]` | `tests/test_api.py::test_api_inspect_rejects_non_http_urls[not-a-url]` | API Contract | Returns HTTP `200` with `warnings: ["Fetch failed: InvalidURL."]` instead of error / structured warning. | Player 2 |
| 10 | `API-16[ftp://...]` | `tests/test_api.py::test_api_inspect_rejects_non_http_urls[ftp://example.com/file]` | API Contract | Same HTTP `200` + plain-string warning instead of error / structured warning. | Player 2 |
| 11 | `API-16[javascript:...]` | `tests/test_api.py::test_api_inspect_rejects_non_http_urls[javascript:alert(1)]` | API Contract | Same HTTP `200` + plain-string warning instead of error / structured warning. | Player 2 |
| 12 | `FIND-07` | `tests/test_find.py::test_find_deduplicates_duplicate_urls` | Discovery & Ranking | `finder._rank()` only strips `#fragment` (`urldefrag`), returning both `/docs-v2` and `/docs-v2/`. | Player 1 |
| 13 | `EDGE-01` | `tests/test_edge_cases.py::test_edge_discovery_demotes_seo_and_deduplicates` | Discovery & Ranking | Fails duplicate trailing-slash check (`/docs-v2` and `/docs-v2/` both returned). | Player 1 |
| 14 | `EDGE-02` | `tests/test_edge_cases.py::test_edge_discovery_role_aware_why_field` | Discovery & Ranking | Confirmed defect: `role="security engineer"` returns `/docs-engineering` instead of `/docs-security` because `"engineer"` matches 3 role words (`docs`, `engineering`, `limits`) vs 2 security hits. | Player 1 |
| 15 | `INSP-05` | `tests/test_inspect.py::test_inspect_charts_and_structured_content` | Precise Extraction | `reader._parse()` flattens SVG/figure chart data into `kind="section"` (no `kind="chart"` support). | Player 2 |

### Priority P2 — Heuristic & Stability Improvements (2 tests)

| # | Test ID | Pytest Node ID | Category | Root Cause | Owner |
| ---: | --- | --- | --- | --- | --- |
| 1 | `FIND-01` | `tests/test_find.py::test_find_authoritative_source_ranks_above_seo_spam` | Discovery & Ranking | `/docs-v2` ranks #1 above `/seo-spam`, but `trust` is `0.55` (`< 0.7`) on `127.0.0.1` because only allowlisted domains receive higher trust. | Player 1 |
| 2 | `INSP-06` | `tests/test_inspect.py::test_inspect_anchors_and_metadata_preserved` | Precise Extraction | `reader._parse()` emits sequential IDs (`s1`–`s3`) instead of incorporating HTML anchor `id` attributes. | Player 2 |

*(Total `xfail` check: `31` P0 + `15` P1 + `2` P2 = **`48` tests**.)*

---

## Additional Code-Audit & Environment Issues (Not Directly Covered by the 48 `xfail`s)

| Issue ID | Category | Severity | Description | Owner |
| --- | --- | --- | --- | --- |
| `AUTH-COOKIE` | JS Rendering & Access | **P0** | `reader._headers()` checks `account.get("cookies")` (plural dict) instead of official singular string `account.get("cookie")`, and does not implement `login_url` form login. | Player 2 |
| `OPENAPI-RESP` | API Contract | **P1** | `/openapi.json` has `schema: {}` for all `200` responses; `freshness` and `source` are untyped `Any`. | Player 1 / 2 / 3 |
| `ENV-DEPS` | JS Rendering & Access | **P1** | `ddgs`, `duckduckgo_search`, and `playwright` are not installed in `.venv/` (live web falls back to Bing RSS; SPA rendering fails back to warning). | Env / All |
| `FIND-03/04-NOISE` | Discovery & Ranking | **P2** | Single-intent queries (`"Framework Docs"`) allow `0 query terms matched` unrelated entries because `"docs"` is stripped as generic, leaving 1 intent term (`minimum_matches` only applies when `len(intent_terms) > 1`). | Player 1 |
| `TEST-ROOT-LOCKIN` | API Contract | **P1** | `test_reader.py` asserts non-contract `len(preview) == 120` and plain-string `warnings`; must update when `reader.py` switches to `agent-search/1`. | Player 2 / 3 |

---

## Untested Live Behaviour (6 Skipped Tests — NOT Failures)

No process was listening on `http://127.0.0.1:8787` during the latest run, so all 6 live HTTP tests in `tests/test_live.py` skipped cleanly:

- `LIVE-01` — `tests/test_live.py::test_live_openapi_documents_post_endpoints`
- `LIVE-02` — `tests/test_live.py::test_live_docs_page_available`
- `LIVE-03` — `tests/test_live.py::test_live_find_endpoint`
- `LIVE-04` — `tests/test_live.py::test_live_inspect_endpoint`
- `LIVE-05` — `tests/test_live.py::test_live_open_endpoint`
- `LIVE-06` — `tests/test_live.py::test_live_concurrent_burst`

To execute them: start `python server.py --port 8787` (or set `LIVE_BASE_URL=...`) and run `.venv/bin/python -m pytest tests/test_live.py -v`.

---

## Resolved / Promoted Tests (`42` Passing)

- **Promoted in QA maintenance (`9` tests):** `FIND-02`, `FIND-03`, `FIND-04`, `FIND-05` *(verified from `/search` payload metadata)*, `FIND-06`, `FIND-08`, `FIND-09`, `FIND-10`, and `INSP-08` *(after adding `_isolate_reader_cache()` in `tests/conftest.py`)*.
- **Baseline passing (`18` tests):** `API-01` (×3), `API-02`, `API-03`, `API-04`, `API-05`, `API-08` (×6), `API-09`, `API-10`, `API-11`, `API-12`, `FIND-00`.
- **Root unit tests (`15` tests):** `test_engine.py` (10) and `test_reader.py` (5).
- **QA-side fixes:** Dynamic runtime `/search` URLs, `/search-empty` & `/search-roles` fixtures, `datetime.date.fromisoformat()` date validation, `find_slice()` property-based lookup, `_isolate_reader_cache()` autouse fixture, and `requirements-dev.txt`.
