# Benchmark Scores Log — Player 4

Track every `run-benchmark.sh` execution (`check`, `practice`, `final`) and record local pytest verification milestones separately.

> **Integrity rule:** Never fabricate scores, task counts, or run outcomes. Only record numbers actually printed by `run-benchmark.sh` or returned by the benchmark service. Do **not** commit private `RESUME` (`id.key`) handles, emails, or private result URLs.

## Quota Reminder (from official guide)

- Same team name and IP address share **50 non-void practice runs** and **1 non-void final run**.
- Rate limits: **3 submission attempts/minute**, **10/hour** per IP, **2,400 step requests/minute** per run.
- Finals window: Dec 26 at 12:30 UTC / 18:00 IST (Event ID: `flame`).

---

## Benchmark Run Score Table

| Date & Time (IST / UTC) | Mode (`check` / `practice` / `final`) | Total Score (if supplied) | Passed Tasks | Failed Tasks | Void Tasks (if reported) | Failure Categories | Changes Since Previous Run | Regression Observations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| _No official practice or final benchmark runs recorded yet._ | — | — | — | — | — | — | Baseline `server.py` skeleton only (`4e604f6`). | Local `MODE=check` smoke check passed previously; live server at `127.0.0.1:8787` was unreachable during Phase E QA run (`test_live.py` skipped cleanly). |

---

## Run Entry Template (copy for each new run)

```markdown
### Run YYYY-MM-DD HH:MM IST (`check` | `practice` | `final`)
- **Commit / branch**: `<git rev-parse --short HEAD>`
- **Command used**: `MODE=<mode> ... bash run-benchmark.sh` (omit email/handles)
- **Total score (if supplied)**: `<e.g. solved N of M, or N/A for check>`
- **Passed tasks**: `<count or task IDs>`
- **Failed tasks**: `<count or task IDs>`
- **Void tasks (if reported)**: `<count or reason, or N/A>`
- **Failure categories**: `<comma-separated breakdown>`
- **Changes since previous run**: `<brief summary>`
- **Regression observations**: `<newly broken or newly fixed tasks vs prior run>`
```
