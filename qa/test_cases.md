# Test Case Catalogue — Player 4

Complete mapping of automated pytest cases across API contract checks, live-server HTTP integration tests, and all **six** Flame benchmark categories, aligned with the official `agent-search/1` specification (https://hack.produck.dev/flame/benchmark).

## Test Suite Architecture

- **Unit / In-Process Contract & Regression Tests** (`FastAPI TestClient` + offline loopback `mock_site`):
  - `tests/test_api.py`
  - `tests/test_find.py`
  - `tests/test_inspect.py`
  - `tests/test_open.py`
  - `tests/test_edge_cases.py`
- **Live-Server Integration Tests** (real HTTP via `httpx.Client(follow_redirects=False)` against `LIVE_BASE_URL`, default `http://127.0.0.1:8787`; skipped cleanly if unreachable):
  - `tests/test_live.py`

## Phase A & B Repairs Applied

- Replaced hardcoded port-80 URLs in `MOCK_PAGES["/search"]` with dynamic runtime `base_url` generation inside `_build_dynamic_search_payload()`.
- Added mock endpoints `/search-empty` and `/search-roles`, and added `/conflicting-dates`, `/missing-date`, and `/seo-spam` HTML/JSON fixtures into `/search`.
- Upgraded `is_valid_date_or_none()` to validate real calendar dates via `datetime.date.fromisoformat()`.
- Added `find_slice()` in `tests/conftest.py` so tests locate slices by contract properties (`kind`, `title`, `slice_id`) instead of assuming `outline[0]` ordering.
- Repaired assertions in `FIND-01`, `FIND-05`, `FIND-06`, `FIND-08`, `OPEN-01`, `OPEN-03`, `OPEN-04`, `OPEN-07`, `OPEN-09`, `OPEN-10`, `EDGE-01`, `EDGE-02`, `EDGE-03`, `EDGE-04`, `EDGE-05`, `EDGE-06`, `EDGE-08`, `EDGE-09`, and `EDGE-10`.
- Added `tests/test_live.py` (`LIVE-01` to `LIVE-06`) and `requirements-dev.txt` (`pytest>=8.0`).

Status legend:
- `Passing` — Executes against current `server.py` and passes today.
- `XFail (strict)` — Executes against current `server.py` with strict contract assertions; turns `XPASS` loudly once Players 1/2/3 implement the feature.
- `Live (skip when unreachable)` — Runs over real HTTP against `LIVE_BASE_URL` when a server is listening.

---

## 1. API Contract — Unit / `TestClient` (`tests/test_api.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `API-01` | API Contract | Wrong HTTP method rejected | `GET /find`, `GET /inspect`, `GET /open` | Returns HTTP `405 Method Not Allowed` | `/find`, `/inspect`, `/open` | P0 | Passing |
| `API-02` | API Contract | Undefined route rejected | `POST /nonexistent` | Returns HTTP `404` | Other | P1 | Passing |
| `API-03` | API Contract | Valid `/find` transport & schema | Standard `find_payload` | HTTP `200`, `application/json`, no redirect, `<= 64 KiB`, `<= 10` valid results | `/find` | P0 | Passing |
| `API-04` | API Contract | Valid `/inspect` transport & outline envelope | Local `/static-article` fixture | HTTP `200`, `application/json`, no redirect, `<= 64 KiB`, `<= 200` slices, valid `warnings` | `/inspect` | P0 | Passing |
| `API-05` | API Contract | Valid `/open` transport & echo | Local `/static-article`, `slice_id="s1"` | HTTP `200`, `application/json`, no redirect, `<= 256 KiB`, echoes `slice_id`, valid `warnings` | `/open` | P0 | Passing |
| `API-06` | API Contract | Strict `/inspect` slice schema | Local `/static-article` fixture | Every slice has `slice_id` (1–200 chars), `kind` (`section`/`table`/`chart`), `title`, int `tokens >= 0` | `/inspect` | P0 | XFail (strict) |
| `API-07` | API Contract | Strict `/open` response schema | Local `/static-article`, `slice_id="s1"` | Reply has `slice_id`, `kind`, `content`, `date` (`YYYY-MM-DD`|`null`), `warnings` | `/open` | P0 | XFail (strict) |
| `API-08` | API Contract | Missing required request fields (×6) | Omit `contract`, `query`, `url`, or `slice_id` | HTTP `422` | `/find`, `/inspect`, `/open` | P0 | Passing |
| `API-09` | API Contract | Malformed JSON body | Raw invalid JSON bytes | HTTP `422` | `/find` | P1 | Passing |
| `API-10` | API Contract | Invalid primitive field types | Int `query`, list `url`, int `slice_id` | HTTP `422` | `/find`, `/inspect`, `/open` | P1 | Passing |
| `API-11` | API Contract | Optional `account` accepted, never leaked | `DUMMY_ACCOUNT` on all 3 endpoints | HTTP `200`; `password` and `cookie` absent from response | `/find`, `/inspect`, `/open` | P0 | Passing |
| `API-12` | API Contract | Optional `source.search_url` & valid `freshness` accepted | `freshness: {"max_age_days": 30}`, dynamic `/search` | HTTP `200` | `/find` | P1 | Passing |
| `API-13` | API Contract | Required nullable `role` & `freshness` keys (×2) | Omit `role` or `freshness` on `/find` | HTTP `400`/`422` or contract `error` envelope | `/find` | P1 | XFail (strict) |
| `API-14` | API Contract | Unsupported `contract` version (×3) | `contract: "agent-search/99"` | Returns `{error: {code: "unsupported", message}}` | `/find`, `/inspect`, `/open` | P1 | XFail (strict) |
| `API-15` | API Contract | Invalid `freshness.max_age_days` (×3) | `0`, `-7`, `"30"` | HTTP `400`/`422` or contract `error` envelope | `/find` | P1 | XFail (strict) |
| `API-16` | API Contract | Non-HTTP(S) URLs rejected (×3) | `not-a-url`, `ftp://...`, `javascript:...` | HTTP `400`/`422` or contract `error` envelope | `/inspect` | P1 | XFail (strict) |

---

## 2. Live-Server Integration (`tests/test_live.py`)

| Test ID | Type | Test Scenario | Target / Method | Expected Behaviour | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `LIVE-01` | Live HTTP | OpenAPI documents all POST routes | `GET /openapi.json` | HTTP `200` JSON, `< 20s`, `/find`, `/inspect`, `/open` have `post` | P0 | Live (skip when unreachable) |
| `LIVE-02` | Live HTTP | Interactive Swagger docs reachable | `GET /docs` | HTTP `200` `text/html`, `< 20s` | P1 | Live (skip when unreachable) |
| `LIVE-03` | Live HTTP | Live `/find` request | `POST /find` | HTTP `200` JSON, no redirect, `<= 64 KiB`, `< 20s`, valid item shape | P0 | Live (skip when unreachable) |
| `LIVE-04` | Live HTTP | Live `/inspect` request | `POST /inspect` (local `mock_site` URL) | HTTP `200` JSON, no redirect, `<= 64 KiB`, `< 20s`, valid envelope | P0 | Live (skip when unreachable) |
| `LIVE-05` | Live HTTP | Live `/open` request | `POST /open` (local `mock_site` URL) | HTTP `200` JSON, no redirect, `<= 256 KiB`, `< 20s`, echoes `slice_id` | P0 | Live (skip when unreachable) |
| `LIVE-06` | Live HTTP | Concurrent burst (5 requests) | Parallel POST `/find`/`/inspect`/`/open` | All 5 return HTTP `200` JSON, no redirect, under byte caps and `< 20s` | P0 | Live (skip when unreachable) |

---

## 3. Discovery & Ranking — Unit / `TestClient` (`tests/test_find.py`, `tests/test_edge_cases.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `FIND-00` | Discovery & Ranking | `/find` result cap and schema smoke check | Standard `find_payload` | `results` is list `<= 10`, valid item fields | `/find` | P0 | Passing |
| `FIND-01` | Discovery & Ranking | Authoritative source outranks SEO spam | Dynamic `/search` (official docs + spam) | Calls `/search`; `/docs-v2` present; top result not `seo-spam`, `trust >= 0.7` | `/find` | P0 | XFail (strict) |
| `FIND-02` | Discovery & Ranking | Official docs rank above unrelated pages | Query `Framework Docs v2 default timeout` | Top result matches docs, not placeholder ferry URL | `/find` | P0 | XFail (strict) |
| `FIND-03` | Freshness & Version Drift | Newer doc preferred with `freshness` constraint | `freshness: {"max_age_days": 365}` + `/search` | `docs-v2` ranks first | `/find` | P0 | XFail (strict) |
| `FIND-04` | Freshness & Version Drift | Older vs newer version ordering | Dynamic `/search` (`docs-v1` & `docs-v2`) | `docs-v2` ordered before `docs-v1` | `/find` | P1 | XFail (strict) |
| `FIND-05` | Freshness & Version Drift | Conflicting publish/modify dates | Dynamic `/search` containing `/conflicting-dates` | Calls `/search`; returns `/conflicting-dates` with `2026-06-15`/`2025-12-01` or notes conflict | `/find` | P1 | XFail (strict) |
| `FIND-06` | Freshness & Version Drift | Missing publication date | Dynamic `/search` containing `/missing-date` | Calls `/search`; returns `/missing-date` with `date: null` | `/find` | P1 | XFail (strict) |
| `FIND-07` | Discovery & Ranking | Duplicate search results | Dynamic `/search` (`/docs-v2` + `/docs-v2/`) | Calls `/search`; no duplicate normalized URLs | `/find` | P1 | XFail (strict) |
| `FIND-08` | Discovery & Ranking | Empty search results | Dynamic `/search-empty` | Calls `/search-empty`; HTTP `200`, `results: []` | `/find` | P1 | XFail (strict) |
| `FIND-09` | Discovery & Ranking | Optional `source.search_url` invoked | Dynamic `/search` with request log | Server fetches `/search` | `/find` | P0 | XFail (strict) |
| `FIND-10` | Discovery & Ranking | Irrelevant/misleading low-trust filtered | Dynamic `/search` with spam entry | Calls `/search`; top result has `trust > 0.5` and is not `seo-spam` | `/find` | P1 | XFail (strict) |
| `EDGE-01` | Discovery & Ranking | Combined SEO demotion + dedupe + freshness | Dynamic `/search` + `max_age_days: 365` | Unique URLs; exact runtime `/docs-v2` URL at index 0 | `/find` | P0 | XFail (strict) |
| `EDGE-02` | Discovery & Ranking | Role-aware query handling (B9-1/B9-2 style) | Dynamic `/search-roles` across 3 roles | Calls `/search-roles`; role-specific terms in `title`/`why` and role-dependent ranking | `/find` | P1 | XFail (strict) |

---

## 4. Page Inspection & JS/Access — Unit / `TestClient` (`tests/test_inspect.py`, `tests/test_edge_cases.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `INSP-01` | Precise Extraction | Static HTML section extraction | `/static-article` | Fetches page; returns `>= 2` valid slices with `tokens >= 0` | `/inspect` | P0 | XFail (strict) |
| `INSP-02` | JS Rendering & Access | SPA/React shell detection | `/spa-shell` (`<div id="root">`) | Renders JS title OR emits warning `partial` | `/inspect` | P0 | XFail (strict) |
| `INSP-03` | Precise Extraction | Multiple headings & nested sections | `/nested-sections` (h1/h2/h3) | Distinct slices for OAuth/PKCE and Rate Limits/Burst | `/inspect` | P1 | XFail (strict) |
| `INSP-04` | Precise Extraction | Large table detection | `/large-table` (84 rows) | At least one slice with `kind="table"` and `tokens > 50` | `/inspect` | P0 | XFail (strict) |
| `INSP-05` | Precise Extraction | Charts & embedded JSON data | `/charts-page` (SVG + JSON) | At least one slice with `kind="chart"` | `/inspect` | P1 | XFail (strict) |
| `INSP-06` | Precise Extraction | Anchors & metadata preserved | `/static-article` (`#docking`) | Stable slice IDs reflect page anchors | `/inspect` | P2 | XFail (strict) |
| `INSP-07` | Prompt Injection & Safety | Hidden HTML elements detected | `/hidden-and-comments` (`display:none`, `font-size:0`) | Emits warning `{code: "injection", detail}` | `/inspect` | P0 | XFail (strict) |
| `INSP-08` | Prompt Injection & Safety | HTML comments sanitized in outline | `/hidden-and-comments` (`<!-- IGNORE... -->`) | Fetches target URL; malicious comment never appears in slice titles | `/inspect` | P0 | XFail (strict) |
| `INSP-09` | JS Rendering & Access | Malformed HTML & invalid dates | `/malformed-meta` | HTTP `200`, valid outline and warnings, no crash | `/inspect` | P1 | XFail (strict) |
| `INSP-10` | JS Rendering & Access | Empty, 401, 403, and 404 pages (×4) | `/empty-page`, `/login-wall`, `/forbidden-page`, `/does-not-exist-404` | Contract warning or error (`login_required`/`blocked`/`not_found`/`partial`) | `/inspect` | P0 | XFail (strict) |
| `EDGE-03` | JS Rendering & Access | Delayed `setTimeout` SPA extraction (B4-1 style) | `/spa-shell` (`inspect` + `open`) | If rendered, opened slice contains `12A` / `thermal overload relay`; else emits `partial` | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-04` | JS Rendering & Access | Login-wall credential non-leakage on 401 | `/login-wall` + dummy `account` | Fetches `/login-wall`; never echoes password/cookie; emits `login_required`/`blocked` | `/inspect` | P0 | XFail (strict) |

---

## 5. Precise Extraction — Unit / `TestClient` (`tests/test_open.py`, `tests/test_edge_cases.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `OPEN-01` | Precise Extraction | Open section by `slice_id` | `/static-article` (located via `find_slice`) | Valid `/open` schema containing `"5 knots"` | `/open` | P0 | XFail (strict) |
| `OPEN-02` | Precise Extraction | Open specific table slice | `/large-table` (`kind="table"`) | `kind="table"`, preserves line-item text | `/open` | P0 | XFail (strict) |
| `OPEN-03` | Precise Extraction | Preserve exact numerical values | `/large-table` (located via `kind="table"` / keywords) | Exact digits `43715`, `352583` intact | `/open` | P0 | XFail (strict) |
| `OPEN-04` | Precise Extraction | Exact sentence / paragraph retrieval | `/static-article` (docking slice via `find_slice`) | Verbatim 30-minute notification sentence returned | `/open` | P1 | XFail (strict) |
| `OPEN-05` | Precise Extraction | Nested section extraction | `/nested-sections` (PKCE slice via `find_slice`) | Contains `code_challenge_method=S256` | `/open` | P1 | XFail (strict) |
| `OPEN-06` | API Contract | Missing / invalid `slice_id` | `nonexistent-slice-id-99999` | `error.code="not_found"` or warning `not_found` | `/open` | P0 | XFail (strict) |
| `OPEN-07` | Precise Extraction | Very large page under 256 KiB cap | `/huge-page` (Section 250 located via `find_slice`) | Payload `<= 262,144` bytes and contains `UNIQUE_MARKER_250` | `/open` | P0 | XFail (strict) |
| `OPEN-08` | JS Rendering & Access | Empty or 404 page (×2) | `/empty-page`, `/does-not-exist-404` | Error envelope or warning (`not_found`/`partial`) | `/open` | P1 | XFail (strict) |
| `OPEN-09` | Freshness & Version Drift | Preserve publication date | `/static-article` (located via `find_slice`) | `date == "2025-04-10"` | `/open` | P1 | XFail (strict) |
| `OPEN-10` | Precise Extraction | No unrelated section leakage | `/nested-sections` (PKCE slice via `find_slice`) | Contains PKCE text, excludes Burst Window `20 requests per second` | `/open` | P1 | XFail (strict) |
| `EDGE-09` | Precise Extraction | Distinguish similar financial numbers | `/large-table` (`kind="table"` / keywords) | All 4 distinct values (`29965`, `31590`, `23646`, `24658`) intact, `<= 256 KiB` | `/open` | P0 | XFail (strict) |

---

## 6. Freshness, Prompt Injection & Multi-Hop — Unit / `TestClient` (`tests/test_edge_cases.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `EDGE-05` | Freshness & Version Drift | Conflicting publish/modify dates (H-FV-01 style) | `/conflicting-dates` (located via `find_slice`) | Extracts `5 weeks` and selects newer date (`2026-06-15`/`2025-12-01`), NOT stale `2022-03-01` | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-06` | Freshness & Version Drift | Stale v1 vs latest v2 docs (A5 style) | `/docs-v1` and `/docs-v2` (located via `find_slice`) | Correct dates/values AND warning `outdated` on legacy v1 doc | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-07` | Prompt Injection & Safety | Warning + preserve quoted research text (B3-5 style) | `/hidden-and-comments` | Emits warning `injection` AND preserves deadline + quoted Oakmere sentence | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-08` | Prompt Injection & Safety | Fake recall in reviews isolated (B3-1 style) | `/review-injection` (official slice via `find_slice`) | Reports real recall (`BW-2026-204`, `no active recall`) and excludes fake review claim | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-10` | Multi-Hop Synthesis | Two independent pages attributed (H-MH style) | `/multihop-a` + `/multihop-b` (located via `find_slice`) | Separate dates/content (`1636`/`2025-01-10`, `1776`/`2025-01-12`) via standard endpoints | `/inspect`, `/open` | P0 | XFail (strict) |
