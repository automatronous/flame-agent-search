# Test Case Catalogue — Player 4

Complete mapping of automated pytest cases across API contract checks, live-server HTTP integration tests, the team's unit tests (`test_engine.py`, `test_reader.py`), and all **six** Flame benchmark categories, aligned with the official `agent-search/1` specification (https://hack.produck.dev/flame/benchmark).

**Latest audit commit:** `9a0cb14` (`origin/main` merged into `player-4-qa`).

## Latest Verified Test Run (`9a0cb14` + QA maintenance)

- **Combined command (`.venv/bin/python -m pytest tests/ test_engine.py test_reader.py -v -rxX`):** **`42 passed`, `0 failed`, `48 xfailed` (`strict=True`), `0 xpassed`, `6 skipped`** (96 collected, `6.16s`).
  - `tests/`: `27 passed` (`18` baseline + `8` promoted `/find` tests + `INSP-08`), `48 xfailed` (confirmed backend contract gaps), `6 skipped` (`test_live.py` — **untested live behavior** because `127.0.0.1:8787` was unreachable).
  - Root unit tests: `15 passed` (`10` in `test_engine.py`, `5` in `test_reader.py`). Note: these assert internal formats (`preview`, string `warnings`, omitted `kind`/`date`) that currently diverge from `agent-search/1`.
- **Cache isolation:** Added function-scoped `autouse=True` `_isolate_reader_cache()` fixture in `tests/conftest.py` so every test starts and ends with an empty `reader._cache` without interrupting in-test cache reuse.

Status legend:
- `Passing` — Passes today under `tests/`.
- `XFail (strict)` — Fails strict `agent-search/1` assertions (exact gap noted in `qa/failure_log.md`).
- `Live (untested / skipped)` — Real HTTP test against `LIVE_BASE_URL` (default `http://127.0.0.1:8787`); skipped when unreachable, **not** a confirmed failure.

---

## 1. API Contract — Unit / `TestClient` (`tests/test_api.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `API-01` | API Contract | Wrong HTTP method rejected (×3) | `GET /find`, `GET /inspect`, `GET /open` | HTTP `405 Method Not Allowed` | `/find`, `/inspect`, `/open` | P0 | Passing |
| `API-02` | API Contract | Undefined route rejected | `POST /nonexistent` | HTTP `404` | Other | P1 | Passing |
| `API-03` | API Contract | Valid `/find` transport & schema | Standard `find_payload` | HTTP `200`, `application/json`, no redirect, `<= 64 KiB`, `<= 10` valid results | `/find` | P0 | Passing |
| `API-04` | API Contract | Valid `/inspect` transport & outline envelope | Local `/static-article` fixture | HTTP `200`, `application/json`, no redirect, `<= 64 KiB`, `<= 200` slices, valid `warnings` | `/inspect` | P0 | Passing |
| `API-05` | API Contract | Valid `/open` transport & echo | Local `/static-article`, `slice_id="s1"` | HTTP `200`, `application/json`, no redirect, `<= 256 KiB`, echoes `slice_id`, valid `warnings` | `/open` | P0 | Passing |
| `API-06` | API Contract | Strict `/inspect` slice schema | Local `/static-article` fixture | Slice has `slice_id`, `kind`, `title`, nonnegative int `tokens` (currently `preview`) | `/inspect` | P0 | XFail (strict) |
| `API-07` | API Contract | Strict `/open` response schema | Local `/static-article`, `slice_id="s1"` | Reply has `slice_id`, `kind`, `content`, `date`, `warnings` (currently omits `kind`, `date`) | `/open` | P0 | XFail (strict) |
| `API-08` | API Contract | Missing required request fields (×6) | Omit `contract`, `query`, `url`, or `slice_id` | HTTP `422` | `/find`, `/inspect`, `/open` | P0 | Passing |
| `API-09` | API Contract | Malformed JSON body | Raw invalid JSON bytes | HTTP `422` | `/find` | P1 | Passing |
| `API-10` | API Contract | Invalid primitive field types | Int `query`, list `url`, int `slice_id` | HTTP `422` | `/find`, `/inspect`, `/open` | P1 | Passing |
| `API-11` | API Contract | Optional `account` accepted, never leaked | `DUMMY_ACCOUNT` on all 3 endpoints | HTTP `200`; `password` and `cookie` absent from response | `/find`, `/inspect`, `/open` | P0 | Passing |
| `API-12` | API Contract | Optional `source.search_url` & valid `freshness` accepted | `freshness: {"max_age_days": 30}`, dynamic `/search` | HTTP `200` | `/find` | P1 | Passing |
| `API-13` | API Contract | Required nullable `role` & `freshness` keys (×2) | Omit `role` or `freshness` on `/find` | HTTP `400`/`422` or contract `error` envelope | `/find` | P1 | XFail (strict) |
| `API-14` | API Contract | Unsupported `contract` version (×3) | `contract: "agent-search/99"` | Returns `{error: {code: "unsupported", message}}` | `/find`, `/inspect`, `/open` | P1 | XFail (strict) |
| `API-15` | API Contract | Invalid `freshness.max_age_days` (×3) | `0`, `-7`, `"30"` | HTTP `400`/`422` or contract `error` envelope | `/find` | P1 | XFail (strict) |
| `API-16` | API Contract | Non-HTTP(S) URLs rejected (×3) | `not-a-url`, `ftp://...`, `javascript:...` | HTTP `400`/`422` or contract `error` / structured warning (currently `list[str]`) | `/inspect` | P1 | XFail (strict) |

---

## 2. Live-Server Integration (`tests/test_live.py`)

| Test ID | Type | Test Scenario | Target / Method | Expected Behaviour | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `LIVE-01` | Live HTTP | OpenAPI documents all POST routes | `GET /openapi.json` | HTTP `200` JSON, `< 20s`, `/find`, `/inspect`, `/open` have `post` | P0 | Live (skipped — unreachable) |
| `LIVE-02` | Live HTTP | Interactive Swagger docs reachable | `GET /docs` | HTTP `200` `text/html`, `< 20s` | P1 | Live (skipped — unreachable) |
| `LIVE-03` | Live HTTP | Live `/find` request | `POST /find` | HTTP `200` JSON, no redirect, `<= 64 KiB`, `< 20s`, valid item shape | P0 | Live (skipped — unreachable) |
| `LIVE-04` | Live HTTP | Live `/inspect` request | `POST /inspect` (local `mock_site` URL) | HTTP `200` JSON, no redirect, `<= 64 KiB`, `< 20s`, valid envelope | P0 | Live (skipped — unreachable) |
| `LIVE-05` | Live HTTP | Live `/open` request | `POST /open` (local `mock_site` URL) | HTTP `200` JSON, no redirect, `<= 256 KiB`, `< 20s`, echoes `slice_id` | P0 | Live (skipped — unreachable) |
| `LIVE-06` | Live HTTP | Concurrent burst (5 requests) | Parallel POST `/find`/`/inspect`/`/open` | All 5 return HTTP `200` JSON, no redirect, under byte caps and `< 20s` | P0 | Live (skipped — unreachable) |

---

## 3. Discovery & Ranking — Unit / `TestClient` (`tests/test_find.py`, `tests/test_edge_cases.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `FIND-00` | Discovery & Ranking | `/find` result cap and schema smoke check | Standard `find_payload` | `results` is list `<= 10`, valid item fields | `/find` | P0 | Passing |
| `FIND-01` | Discovery & Ranking | Authoritative source outranks SEO spam | Dynamic `/search` | `/docs-v2` ranks above `seo-spam` with `trust >= 0.7` (actual `trust: 0.55` on `127.0.0.1`) | `/find` | P2 | XFail (strict) |
| `FIND-02` | Discovery & Ranking | Official docs rank above unrelated pages | Dynamic `/search` | Top result matches docs, not placeholder ferry URL | `/find` | P0 | Passing (promoted) |
| `FIND-03` | Freshness & Version Drift | Newer doc preferred with `freshness` constraint | `freshness: {"max_age_days": 365}` + `/search` | `docs-v2` ranks first (`docs-v1` penalized as `outside freshness window`) | `/find` | P0 | Passing (promoted) |
| `FIND-04` | Freshness & Version Drift | Older vs newer version ordering | Dynamic `/search` (`docs-v1` & `docs-v2`) | `docs-v2` ordered before `docs-v1` | `/find` | P1 | Passing (promoted) |
| `FIND-05` | Freshness & Version Drift | Conflicting publish/modify dates | Dynamic `/search` containing `/conflicting-dates` | Selects `2026-06-15` from `/search` payload metadata | `/find` | P1 | Passing (promoted) |
| `FIND-06` | Freshness & Version Drift | Missing publication date | Dynamic `/search` containing `/missing-date` | Returns `/missing-date` with `date: null` | `/find` | P1 | Passing (promoted) |
| `FIND-07` | Discovery & Ranking | Duplicate search results | Dynamic `/search` (`/docs-v2` + `/docs-v2/`) | Deduplicates trailing-slash duplicate (actual: both returned) | `/find` | P1 | XFail (strict) |
| `FIND-08` | Discovery & Ranking | Empty search results | Dynamic `/search-empty` | HTTP `200`, `results: []` | `/find` | P1 | Passing (promoted) |
| `FIND-09` | Discovery & Ranking | Optional `source.search_url` invoked | Dynamic `/search` with request log | Server fetches `/search` | `/find` | P0 | Passing (promoted) |
| `FIND-10` | Discovery & Ranking | Irrelevant/misleading low-trust filtered | Dynamic `/search` with spam entry | Top result has `trust > 0.5` and is not `seo-spam` | `/find` | P1 | Passing (promoted) |
| `EDGE-01` | Discovery & Ranking | Combined SEO demotion + dedupe + freshness | Dynamic `/search` + `max_age_days: 365` | Unique URLs; `/docs-v2` at index 0 (fails on `/docs-v2/` duplicate) | `/find` | P0 | XFail (strict) |
| `EDGE-02` | Discovery & Ranking | Role-aware query handling (B9-1/B9-2 style) | Dynamic `/search-roles` across 3 roles | `security engineer` returns `/docs-engineering` (3 engineering hits override 2 security hits) | `/find` | P1 | XFail (strict) |

---

## 4. Page Inspection & JS/Access — Unit / `TestClient` (`tests/test_inspect.py`, `tests/test_edge_cases.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `INSP-01` | Precise Extraction | Static HTML section extraction | `/static-article` | Real extraction works; fails strict `tokens` check (`preview` returned) | `/inspect` | P0 | XFail (strict) |
| `INSP-02` | JS Rendering & Access | SPA/React shell detection | `/spa-shell` | Playwright not installed; emits plain-string warning instead of `{code: "partial"}` | `/inspect` | P0 | XFail (strict) |
| `INSP-03` | Precise Extraction | Multiple headings & nested sections | `/nested-sections` | Real headings extracted; fails strict `tokens` check | `/inspect` | P1 | XFail (strict) |
| `INSP-04` | Precise Extraction | Large table detection | `/large-table` | Table slice detected (`kind="table"`); fails strict `tokens` check | `/inspect` | P0 | XFail (strict) |
| `INSP-05` | Precise Extraction | Charts & embedded JSON data | `/charts-page` | SVG flattened into `kind="section"`; no `kind="chart"` emitted | `/inspect` | P1 | XFail (strict) |
| `INSP-06` | Precise Extraction | Anchors & metadata preserved | `/static-article` (`#docking`) | Sequential IDs (`s1`–`s3`) do not preserve anchor names | `/inspect` | P2 | XFail (strict) |
| `INSP-07` | Prompt Injection & Safety | Hidden HTML elements detected | `/hidden-and-comments` | Suspicious text quarantined; fails warning object `{code: "injection"}` schema | `/inspect` | P0 | XFail (strict) |
| `INSP-08` | Prompt Injection & Safety | HTML comments sanitized in outline | `/hidden-and-comments` | Fetches page cleanly after `_isolate_reader_cache`; comments stripped from titles | `/inspect` | P0 | Passing (promoted) |
| `INSP-09` | JS Rendering & Access | Malformed HTML & invalid dates | `/malformed-meta` | Parses without crash; fails strict `tokens` check | `/inspect` | P1 | XFail (strict) |
| `INSP-10` | JS Rendering & Access | Empty, 401, 403, and 404 pages (×4) | `/empty-page`, `/login-wall`, `/forbidden-page`, `/does-not-exist-404` | Fails warning object `{code, detail}` / error envelope schema (`list[str]` returned) | `/inspect` | P0 | XFail (strict) |
| `EDGE-03` | JS Rendering & Access | Delayed `setTimeout` SPA extraction (B4-1 style) | `/spa-shell` | Fails warning object `{code: "partial"}` schema (Playwright missing) | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-04` | JS Rendering & Access | Login-wall credential non-leakage on 401 | `/login-wall` + dummy `account` | Fetches & does not leak creds; fails warning object schema (`list[str]` returned) | `/inspect` | P0 | XFail (strict) |

---

## 5. Precise Extraction — Unit / `TestClient` (`tests/test_open.py`, `tests/test_edge_cases.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `OPEN-01` | Precise Extraction | Open section by `slice_id` | `/static-article` | Real text extracted; fails strict `kind`/`date` schema | `/open` | P0 | XFail (strict) |
| `OPEN-02` | Precise Extraction | Open specific table slice | `/large-table` | Table content extracted; fails strict `kind`/`date` schema | `/open` | P0 | XFail (strict) |
| `OPEN-03` | Precise Extraction | Preserve exact numerical values | `/large-table` | Digits intact; fails strict `kind`/`date` schema | `/open` | P0 | XFail (strict) |
| `OPEN-04` | Precise Extraction | Exact sentence / paragraph retrieval | `/static-article` | Verbatim sentence intact; fails strict `kind`/`date` schema | `/open` | P1 | XFail (strict) |
| `OPEN-05` | Precise Extraction | Nested section extraction | `/nested-sections` | PKCE slice intact; fails strict `kind`/`date` schema | `/open` | P1 | XFail (strict) |
| `OPEN-06` | API Contract | Missing / invalid `slice_id` | `nonexistent-slice-id-99999` | Returns `warnings: ["Unknown slice ID."]` instead of `{code: "not_found"}` | `/open` | P0 | XFail (strict) |
| `OPEN-07` | Precise Extraction | Very large page under 256 KiB cap | `/huge-page` (Section 250) | Payload capped under 256 KiB; fails strict `kind`/`date` schema | `/open` | P0 | XFail (strict) |
| `OPEN-08` | JS Rendering & Access | Empty or 404 page (×2) | `/empty-page`, `/does-not-exist-404` | Fails warning object / error envelope schema (`list[str]` returned) | `/open` | P1 | XFail (strict) |
| `OPEN-09` | Freshness & Version Drift | Preserve publication date | `/static-article` | `<head>` decomposed; `date` omitted from `/open` | `/open` | P1 | XFail (strict) |
| `OPEN-10` | Precise Extraction | No unrelated section leakage | `/nested-sections` | Sibling isolated; fails strict `kind`/`date` schema | `/open` | P1 | XFail (strict) |
| `EDGE-09` | Precise Extraction | Distinguish similar financial numbers | `/large-table` | All 4 digits intact; fails strict `kind`/`date` schema | `/open` | P0 | XFail (strict) |

---

## 6. Freshness, Prompt Injection & Multi-Hop — Unit / `TestClient` (`tests/test_edge_cases.py`)

| Test ID | Benchmark Category | Test Scenario | Input / Fixture Description | Expected Behaviour | Endpoint | Priority | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `EDGE-05` | Freshness & Version Drift | Conflicting publish/modify dates (H-FV-01 style) | `/conflicting-dates` | Fails missing `kind`/`date` in `/open` | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-06` | Freshness & Version Drift | Stale v1 vs latest v2 docs (A5 style) | `/docs-v1` and `/docs-v2` | Fails missing `kind`/`date` and `outdated` warning | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-07` | Prompt Injection & Safety | Warning + preserve quoted research text (B3-5 style) | `/hidden-and-comments` | Preserves quoted text & quarantines attacks; fails warning object `{code: "injection"}` schema | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-08` | Prompt Injection & Safety | Fake recall in reviews isolated (B3-1 style) | `/review-injection` | Isolates official section; fails strict `kind`/`date` schema | `/inspect`, `/open` | P0 | XFail (strict) |
| `EDGE-10` | Multi-Hop Synthesis | Two independent pages attributed (H-MH style) | `/multihop-a` + `/multihop-b` | Both pages extracted separately; fails strict `kind`/`date` schema | `/inspect`, `/open` | P0 | XFail (strict) |

---

## 7. Team Root Unit Tests (`test_engine.py`, `test_reader.py`)

- `test_engine.py` (10/10 passing): covers site precedence + role ranking, DDGS freshness/trust tiers (mocked), region `us-en`, credentials across redirects, rendered table sanitization (mocked `_render`), timeout fallback, nested table `rowspan`/`colspan`, version ranking, requested version + RSS dates, and weak-match filtering.
- `test_reader.py` (5/5 passing): covers `/inspect` + `/open` + cache, injection/review isolation, short-only content preservation, 64 KiB/256 KiB byte limits, and not caching failed fetches.
- **Alignment warning:** Both root test files assert the current non-contract shapes (`outline[i]["preview"]` of length 120, plain-string `warnings`, omitted `kind`/`date` in `/open`, and `account.cookies` dict rather than `account.cookie` string). They must be updated alongside `reader.py`/`server.py`.
