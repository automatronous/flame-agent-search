# Failure Log — Player 4 (QA & Edge-Case Hunter)

Track every benchmark failure, contract violation, and regression discovered during local pytest runs or live `run-benchmark.sh` executions (`check`, `practice`, `final`).

## How to update this log after each practice run

1. Record the run metadata first in [benchmark_scores.md](benchmark_scores.md) (keep private `id.key` handles and result URLs out of Git!).
2. For each failed or void benchmark task, add one row to **Actual Failures** below.
3. Map the root cause to the responsible owner:
   - **Player 1** — Discovery, search (`source.search_url`), ranking, role relevance, deduplication, freshness scoring, request/contract validation.
   - **Player 2** — Fetching, JavaScript/SPA rendering, auth/login walls, HTML/metadata parsing, `/inspect` outline & warnings.
   - **Player 3** — Precise slicing, table/chart extraction, exact values/quotes, `/open` response formatting, date preservation.
4. Add or update a regression test in `tests/` using a **local mock HTML fixture** reproducing the bug (never depend on live sites or commit credentials).
5. Once the owner ships a fix, re-run pytest (remove `xfail` once it turns `XPASS`) and update **Status** and **Retest Result**.

## Field Definitions

- **Test ID**: Local pytest case ID (e.g., `FIND-01`, `INSP-04`, `OPEN-06`) or `N/A` if not yet automated.
- **Benchmark task ID**: Official prompt ID (e.g., `A1-07`, `B3-5`, `B4-1`) or `local-contract`.
- **Failure category**: One of `API Contract`, `Discovery & Ranking`, `JS Rendering & Access`, `Freshness & Version Drift`, `Prompt Injection & Safety`, `Precise Extraction`, `Multi-Hop Synthesis`.
- **Expected behaviour**: Behaviour required by `agent-search/1` (https://hack.produck.dev/flame/benchmark).
- **Actual behaviour**: What the engine actually returned or failed to do.
- **Root cause**: Verified technical reason (mark `TBD` until reproduced).
- **Responsible player**: `Player 1`, `Player 2`, or `Player 3`.
- **Priority**: `P0` (blocks benchmark / invalid contract), `P1` (high-impact scoring loss), `P2` (edge case / polish).
- **Status**: `Open`, `In Progress`, `Fixed - Pending Retest`, `Verified`, or `Wontfix`.
- **Retest result**: Latest pytest / benchmark outcome with date.

---

## Illustrative Examples (NOT actual failures)

> **Note:** The rows below are **illustrative template examples only** to show formatting. They are not real benchmark run failures.

| Test ID | Benchmark Task ID | Failure Category | Expected Behaviour | Actual Behaviour | Root Cause | Responsible Player | Priority | Status | Retest Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `EXAMPLE-FIND-01` | `B6-1` (illustrative) | Discovery & Ranking | Authoritative benchmark post ranks above listicle SEO pages. | Listicle ranked #1 with `trust: 0.8`. | Domain authority heuristic missing in ranker. | Player 1 | P1 | Open | Not run (illustrative) |
| `EXAMPLE-INSP-02` | `B4-1` (illustrative) | JS Rendering & Access | Forum thread rendered or flagged with warning `partial`. | Empty outline returned with `warnings: []`. | Static HTTP fetch only; SPA shell not detected. | Player 2 | P1 | Open | Not run (illustrative) |
| `EXAMPLE-OPEN-03` | `A1-11` (illustrative) | Precise Extraction | Exact line `Property, plant and equipment, net` returned verbatim. | Rounded value returned inside truncated section. | Table row boundaries dropped during chunking. | Player 3 | P0 | Open | Not run (illustrative) |

---

## Actual Failures (Verified Contract Mismatches & Pending Features)

| Test ID | Benchmark Task ID | Failure Category | Expected Behaviour | Actual Behaviour | Root Cause | Responsible Player | Priority | Status | Retest Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `API-06` | `local-contract` | API Contract | `/inspect` outline slice includes nonnegative integer `tokens`. | `server.py` returns `preview` string instead of `tokens`. | Initial skeleton does not match `agent-search/1`. | Player 2 | P0 | Open | `xfail` (strict) |
| `API-07` | `local-contract` | API Contract | `/open` reply includes `kind` (`section`/`table`/`chart`) and `date` (`YYYY-MM-DD` or `null`). | `server.py` omits both `kind` and `date`. | Initial skeleton does not match `agent-search/1`. | Player 3 | P0 | Open | `xfail` (strict) |
| `OPENAPI-RESP` | `local-contract` | API Contract | `/openapi.json` declares typed response models for `/find`, `/inspect`, `/open` and optional `account` on requests. | All three 200 responses have `schema: {}` and omit `account`, `freshness.max_age_days`, `source.search_url`. | No Pydantic response models or typed nested request models in `server.py`. | Player 1 / 2 / 3 | P1 | Open | Audited via `/openapi.json` |
| `API-13` (×2) | `local-contract` | API Contract | `/find` requires `role` and `freshness` keys (nullable). | `server.py` treats both as optional with default `None`. | Pydantic model uses `Optional[...] = None`. | Player 1 | P1 | Open | `xfail` (strict) |
| `API-14` (×3) | `local-contract` | API Contract | Unsupported `contract` returns `{ "error": { "code": "unsupported", "message": "..." } }`. | `server.py` ignores `contract` value and returns `200`. | No contract version check implemented. | Player 1 | P1 | Open | `xfail` (strict) |
| `API-15` (×3) | `local-contract` | API Contract | Invalid `freshness.max_age_days` (`<= 0` or non-int) is rejected. | `server.py` accepts any `dict[str, Any]`. | Unvalidated `freshness` field in `FindRequest`. | Player 1 | P1 | Open | `xfail` (strict) |
| `API-16` (×3) | `local-contract` | API Contract | Non-HTTP(S) URLs rejected on `/inspect`. | `server.py` returns placeholder `200`. | No URL scheme validation implemented. | Player 2 | P1 | Open | `xfail` (strict) |
| `FIND-09` | `local-contract` | Discovery & Ranking | `/find` calls optional `source.search_url` when supplied. | `server.py` ignores `source.search_url` and returns hardcoded `example.org/ferry`. | Discovery client not implemented yet. | Player 1 | P0 | Open | `xfail` (strict) |
| `OPEN-06` | `local-contract` | Precise Extraction | Unknown `slice_id` returns `{ "error": { "code": "not_found", ... } }` or warning `not_found`. | `server.py` returns placeholder `200` content. | Slice lookup not implemented yet. | Player 3 | P1 | Open | `xfail` (strict) |

---

## QA-Side Fixes Completed (Phase A & B — Not Production Bugs)

- Fixed hardcoded port-80 URLs in `MOCK_PAGES["/search"]` to use the actual ephemeral runtime port via `_build_dynamic_search_payload()`.
- Added `/search-empty`, `/search-roles`, `/seo-spam`, and role-fixture HTML pages; included `/conflicting-dates` and `/missing-date` in `/search`.
- Fixed `is_valid_date_or_none()` to use `datetime.date.fromisoformat()` instead of naive day bounds (`1..31`).
- Replaced `outline[0]` ordering assumptions in `test_open.py` and `test_edge_cases.py` with `find_slice()`.
- Tightened assertions on `EDGE-02` (role relevance + mock `/search-roles`), `EDGE-05` (rejects stale `2022-03-01`), `EDGE-06` (asserts `outdated` warning), and `EDGE-08` (asserts fake review claims excluded from official slice).
- Added live-server HTTP tests in `tests/test_live.py` and `pytest>=8.0` in `requirements-dev.txt`.
