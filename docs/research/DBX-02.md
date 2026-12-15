# Research: DBX-02 — Load workbook sample data into Delta tables (QA-gated, idempotent)

**Story**: docs/stories/DBX-02.md (Validated, P1) · **Assessed**: 2026-12-14 · **Run**: 3 (supersedes run 2, SPIKE 65/100)

## Upstream dependency summary

- DBX-01 index: research=complete, research_verdict=GO-WITH-CONDITIONS, phase=plan-implementation. T-10 (warehouse cold start) open.
- Contracts: `gold-delta-schema`, `offline-added-columns` (docs/requirements/data.md).
- Gate: DBX-02 story=validated; DBX-01 GO-WITH-CONDITIONS. Passed (not re-run).
- Downstream: none.

## Changes since run 2

- Exit-code collision resolved. Verified: build.py `EXIT_OK=0, EXIT_CONFIG=1, EXIT_QA=2`; deploy.py `EXIT_OK=0, EXIT_CONFIG=1, EXIT_WAREHOUSE=4, EXIT_STATEMENT=3`. No overlap. DBX-01 D-03, DBX-01 PLAN.md, README exit table agree.
- Join keys per sheet recorded in data.md#offline-added-columns (Optum→Aggregate_ID, ESI→Settlement_ID, IQVIA→Record_ID, Caremark→Coverage_Record_ID). Each is a gold key column in the contract.
- Offline-column mapping home: `ontology/commercial/offline_columns.json`. Still not created (Glob: only entities, relations, qa_checks, rules exist).
- Offline types: workspace STRING, authoritative.
- Offline columns: 10 (claims 4, rebate 1, Rx 1, coverage 4).
- Open clarifications: 0 (run-2 marker resolved; story markers: 0).
- Still open, risk not blocker: warehouse cold start unmeasured (DBX-01 T-10; warehouse STOPPED). 120 s budget kept as a risk.

## Exploration Log

- `docs/stories/DBX-02.md` → AC 1–9; Clarifications (a)(b)(c) resolved; Decision log complete.
- `docs/requirements/data.md` `gold-delta-schema` → 12 tables, column order and types pinned to `build.project()`; `loading_note`: report_month is STRING, rebate measures DOUBLE.
- `data.md` `offline-added-columns` → join_keys, columns, source_mapping; `unmapped_in_workspace: none`.
- `src/context_layer/commercial/build.py:25-27` exit constants; `:97-104` ontology error → EXIT_CONFIG, QA failure → EXIT_QA; nothing written on failure.
- `src/context_layer/commercial/deploy.py:41-44` exit constants; `:308` warehouse start-up → EXIT_WAREHOUSE; `:320,:334` statement failure → EXIT_STATEMENT.
- `src/context_layer/commercial/ontology.py:63` `load()` reads named files only; a new `offline_columns.json` needs an explicit read.
- `src/context_layer/commercial/build.py:48` `project(entity, sheets)`; dedups on full row content.
- `tests/commercial/test_gold_schema_contract.py:56-76` pins table list, column/type order, type-rule text, and "every other column is STRING". Offline columns are not in that contract; the load test must cover them.
- `README.md:79-84` exit-code table matches code.
- Not verified: workbook join-key uniqueness per sheet (declared, not checked); warehouse cold start (T-10).

## Pattern map

### Existing code to extend
- `build.py` `project()` — reuse as-is for dimension and fact rows (AC 1). Do not modify.
- `ontology.py` `load()` — add `offline_columns.json` as a named read; derive table list from `entities.json` `gold_table` (AC 6).
- `deploy.py` `Warehouse` seam, `ensure_running`, `with_retry`, `_execute`, `_log_statement`, `main` — reuse for load (AC 7, 8).
- `deploy.py` `resolve_settings`, `_pick`, `validate_identifier` — reuse for catalog/schema/warehouse flags and env (AC 4, 7).

### Existing patterns to follow
- argparse + `main(argv) -> int` + `EXIT_*` constants (`build.py`, `deploy.py`).
- Fake `Warehouse` in tests (`tests/commercial/test_deploy.py`).
- Column order and types from `gold_types.py`, pinned by `test_gold_schema_contract.py`.

### New files to create
- `ontology/commercial/offline_columns.json` — sheet, source column, target table, target column, type STRING, join key.
- `src/context_layer/commercial/load.py` — gating, full refresh, batching, offline attach, reconciliation.
- `tests/commercial/test_load.py` — unit tests with fake `Warehouse`.

### Shared code at risk
- `build.project()` — shared with CSV build; offline values must not alter its output.
- `deploy.py` / `build.py` `EXIT_*` — no overlap now; keep it that way (test asserts the set).
- `gold_types.py` / `data.md` — types frozen on first `CREATE TABLE IF NOT EXISTS`; offline columns are not in that DDL.

## Risk register

| # | Dimension | Severity | Description | Mitigation |
|---|---|---|---|---|
| 1 | Performance | MED | Warehouse cold start unmeasured (DBX-01 T-10 open). 120 s budget must absorb 14 statements plus retries. Start-up (300 s provisional default) sits outside the budget. | Run T-10 before PLAN sets timeouts. Set start-up timeout from the measurement (DBX-01 D-04). Report measured load time in the Manual test. |
| 2 | Domain | MED | Join-key uniqueness per workbook sheet is declared but not checked. A duplicate key gives one gold row two offline values. | `load.py` fails closed (no writes, exit 3 or config) when any key matches more than one workbook row. Unit test for duplicate key. Read-only check of the four sheets in PLAN. |
| 3 | Integration | MED | Offline columns exist only in the workspace table, not in the DBX-01 DDL. A catalog or schema override to a fresh target lacks them. | `load.py` DESCRIBEs target columns before any write. Missing column → EXIT_CONFIG (1), nothing written. Document the manual column add in README. |
| 4 | Domain | LOW | `project()` dedups on full row content. Attaching offline values before dedup changes counts. | Dedup on `project()` columns first, attach offline by key after. Test: row count equals `len(project(entity).rows)` per table. |
| 5 | Compatibility | LOW | Scripts that read DBX-01 exit 2 as "warehouse" must now read 4. No consumers in repo. | Recorded in DBX-01 D-03 and README. Covered by the exit-code set test. |

## Clarifications

N/A — none open. Run-2 marker (exit-code scheme) resolved: 2 = build EXIT_QA, 4 = DBX-01 warehouse start-up.

## Decision log (assumptions)

- 2026-12-14 Offline columns use the same `Warehouse` seam and retry as DBX-01 — assumption, no new client.
- 2026-12-14 Missing target column → EXIT_CONFIG (1) before any write — assumption, follows the "nothing written on failure" rule.

## Score

| Dimension | Weight | Score (0–100) | Weighted | Basis |
|---|---|---|---|---|
| Integration | 25 | 80 | 20.0 | Warehouse seam verified; offline home and types settled. Load code not written. Risk 3 open. |
| Compatibility | 20 | 90 | 18.0 | Exit codes consistent across code, DBX-01 D-03, PLAN, README. Test not yet written. |
| Domain | 20 | 70 | 14.0 | Join keys declared; uniqueness unchecked (R2); dedup order (R4). |
| Performance | 15 | 60 | 9.0 | Budget logged; cold start unmeasured (R1). |
| Dependency | 20 | 75 | 15.0 | DBX-01 GO-WITH-CONDITIONS; tables live; T-10 open upstream. |
| **Total** | 100 | | **76.0** | |

**Total: 76/100 → GO-WITH-CONDITIONS**

## Conditions for GO

PLAN.md must address:

- **Performance**: run DBX-01 T-10 (cold start) before setting the start-up timeout. The 120 s budget covers statements only.
- **Domain**: pre-load uniqueness check on each join key; fail closed on duplicates. Read-only check of the four sheets in PLAN.
- **Integration**: DESCRIBE target columns before any write; missing → EXIT_CONFIG, nothing written.
- **Dependency**: DBX-01 T-10 remains open; inherited.

## Synthesis

GO-WITH-CONDITIONS, 76/100. All run-2 blockers are gone: exit 2 is build QA and exit 4 is warehouse start-up (checked in build.py, deploy.py, DBX-01 D-03, README); join keys are declared per sheet in data.md; offline mapping lives in `ontology/commercial/offline_columns.json`. The biggest remaining risk is that join-key uniqueness is unchecked (R2), so one gold row could receive two offline values. The next step is `/arh-plan-requirements DBX-02`, with the four conditions above written into PLAN.md. T-10 can run in parallel.

Open clarifs: **0**.
