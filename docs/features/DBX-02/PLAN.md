# DBX-02 — Implementation Plan

Status: PLANNED · Story: `docs/stories/DBX-02.md` · Research: GO-WITH-CONDITIONS · Design: n/a

## 1. Architecture Decisions

Technical decisions are recorded in `DECISIONS.md` (this feature's decision log). Promoted: D-02 → ADR-0005 (full refresh, TRUNCATE then INSERT), D-03 → ADR-0006 (offline columns outside the committed type map). D-07 re-checks the 120 s budget; D-08 cuts the load to 26 statements (one `information_schema` check, 24 TRUNCATE/INSERT, one `UNION ALL` count) after the T-13 measurement of 145 s; re-measured at 81 s.

## 2. File and Module Plan

File plan (`F-NN` → path/action) is maintained in `tasks.json` `file_plan`.

## 3. Module Hierarchy

```
ontology/commercial/offline_columns.json   (config, DBX-02-owned: 10 entries)

src/context_layer/commercial/
├── ontology.py   (modified)
│   - input:  config dir; entities.json, relations.json, offline_columns.json (named reads)
│   - output: Ontology(entities, relations, offline_columns=())
│   - public: OfflineColumn, Ontology.offline_columns, load(config_dir)
├── deploy.py     (modified; DBX-01 code reused, not duplicated)
│   - added:  SdkWarehouse.query(sql, timeout_s) -> list[list[str | None]]
│   - reused: Warehouse, SdkWarehouse, _default_connect, resolve_settings, _pick,
│             validate_identifier, with_retry, ConfigError, Transient/Permanent/StartupError
└── load.py       (new)
    - input:  argv, env, workbook, ontology config, LoadWarehouse
    - output: exit 0 | 1 config/duplicate key/missing column | 2 QA | 3 statement or reconciliation | 4 warehouse start-up
    - public: main(argv, env, connect, sleep, rng) -> int, EXIT_*, BATCH_SIZE, LoadWarehouse (Protocol: Warehouse + query),
              TablePlan, plan_tables(onto, sheets), duplicate_keys(sheets, offline), unmapped_columns(...),
              sql_literal(value, type), insert_statements(catalog, schema, plan)
    - private: validate/QA gate, offline mapping validation, DESCRIBE pre-check, refresh and reconcile loop
```

Trigger map: console script `context-layer-load` (`pyproject.toml [project.scripts]`) and `python -m context_layer.commercial.load` → `main`. Flow: parse `--workbook`, then `deploy.resolve_settings` → read workbook and ontology → `ontology.validate` → `qa.run_all` → offline mapping checks and join-key uniqueness → table plans (`build.project` + offline attach) → `connect` and `ensure_running` (start-up timeout) → one `information_schema.columns` check for all 12 → per table `TRUNCATE`, `INSERT` batches → one `UNION ALL` `COUNT` reconciliation → summary.

## 4. State and Data Management

State & data design is maintained in `DATA-DESIGN.md`.

## 5. Task Breakdown

Task DAG + live status is maintained in `tasks.json` `tasks`. Execution order derives from `predecessors`; parallelism derives from the DAG.

## 6. Carry-Forward Risks and Conditions

Risks from `docs/research/DBX-02.md` § Risk register. No HIGH or CRITICAL risks.

### Risks addressed by tasks

| Risk id | Severity | Addressed by |
|---------|----------|--------------|
| R1 (cold start unmeasured, 120 s budget) | MED | T-01, T-06, T-07, T-13 (see D-07) |
| R2 (join-key uniqueness) | MED | T-04, T-05, T-08 |
| R3 (offline columns absent on fresh target) | MED | T-06, T-12, T-13 |
| R4 (dedup before attach) | LOW | T-02, T-04, T-07 |
| R5 (exit 2 → 4 consumers) | LOW | T-03, T-10, T-12 |
| P1 (plan-introduced: 48 statements, about 96 s floor against 120 s) | MED | T-07 (counting test), T-13 (measure); fallback in D-07 |

### Risks accepted (carry-forward)

None. No `pending_carry_forward` entry is written by this plan.

### Conditions for GO (research_verdict GO-WITH-CONDITIONS)

| Cond | Condition (verbatim) | Addressed by |
|------|----------------------|--------------|
| C-1 | Performance: run DBX-01 T-10 (cold start) before setting the start-up timeout. The 120 s budget covers statements only. | T-01 (measurement, edge into T-06), T-06 (separate start-up timeout, TC-34), T-13 (measured load time) |
| C-2 | Domain: pre-load uniqueness check on each join key; fail closed on duplicates. Read-only check of the four sheets in PLAN. | T-04 (`duplicate_keys` and TC-26 read-only check; clean at plan time), T-05 (exit 1 before connect), T-08 (TC-22..25) |
| C-3 | Integration: DESCRIBE target columns before any write; missing → EXIT_CONFIG, nothing written. | T-06 (TC-27, TC-28), T-12 (README manual column add), T-13 (TC-49) |
| C-4 | Dependency: DBX-01 T-10 remains open; inherited. | T-01 (runs or records T-10 status), T-12 (README states provisional 300 s while open), T-13 |

Plan-time evidence for C-2 (read-only, 2026-12-14): real workbook, no duplicate and no empty join keys. Aggregate_ID 100 rows, Settlement_ID 80, Record_ID 100, Coverage_Record_ID 100. Gold rows: 542 across 12 tables (dimensions 4 to 28, facts 80 to 100).

### Cross-Feature Dependency Notes

- DBX-01 T-10 is pending. DBX-02 does not close it. T-01 runs the same measurement and records it; if the workspace is unavailable the owner closes T-01 as "provisional 300 s" and the 300 s default stays in force (C-4).
- DBX-01 D-03 (start-up exit 2) is already superseded in code (`deploy.EXIT_WAREHOUSE = 4`) and README. The only residual is the stale `deploy.py` module docstring, fixed in T-03.
- Statement count: research said 14; a 12-table full refresh with pre-checks and reconciliation is 48 (D-07). Story assumption of ~380 rows is 542 on the real workbook; all tables fit one INSERT.

## 7. Test Strategy

| Layer | Test path | TCs covered | Notes |
|-------|-----------|-------------|-------|
| Unit | `tests/commercial/test_load.py`, `test_deploy.py` | — (tasks.json) | literals, batching, plan building, `SdkWarehouse.query` on stub SDK objects |
| Integration (fake Warehouse, real ontology and workbook) | `tests/commercial/test_load.py`, `tests/commercial/load_fakes.py` | TC-01..13, 20, 21, 27..30, 32, 33, 34 (T-05, T-06, T-07) | Warehouse protocol is the seam; no real network; gates, exit codes, refresh, retry, reconciliation, settings, timeouts |
| Integration (offline columns) | `tests/commercial/test_load_offline.py` | TC-14..19, 22..26 | temp workbook copies; TC-26 is the C-2 read-only real-sheet check, no Warehouse |
| Integration (regression) | `tests/commercial/test_deploy.py` (existing) | TC-31 | existing exit-4 tests unchanged, plus `deploy.EXIT_WAREHOUSE == 4` in TC-41 |
| Performance (counting fake, pytest) | `tests/commercial/test_load.py` | TC-35 | statement count and no per-row fan-out; real 120 s budget is manual TC-48; no perf runner |
| Security | `tests/commercial/test_load_security.py` | TC-36..40 | sentinel scan, static literal scan, statement kinds, escaping, patient guard |
| Contract | `tests/commercial/test_load_contract.py` | TC-41..44 | runner is pytest (installed, configured in `pyproject.toml`); no new runner |
| Manual | `docs/features/DBX-02/MANUAL-TESTS.md` | TC-45, TC-46 (T-01); TC-47, TC-48, TC-49 (T-13) | deferred: needs live warehouse and a human; E2E automation is out of scope |

Automated: 44 TCs (34 integration, 1 performance, 5 security, 4 contract). Manual: 5. E2E automated: none (needs a live warehouse). All 49 TCs from `docs/test-cases/DBX-02/index.json` are mapped. Coverage: the project's config sets no threshold; target 80% on `load.py`. Author-time smoke for deferred manual runs: T-13 uses commands that exist after T-11 (`context-layer-load --help` in preflight).

## Plan validation

- Date: 2026-12-15
- Verdict: PASS
- Wiring:                PASS  (load.py consumed by `[project.scripts]` in F-05; offline_columns.json read by ontology.py `load()` F-02; deploy.py `query` consumed by load.py; tests and MANUAL-TESTS.md are leaves)
- Docs:                  PASS  (T1 new CLI → T-12 root README; no HTTP route; T3 none, DBX-01 env vars reused, `--workbook` documented in README; no service or port)
- Runner-setup:          PASS  (TC-35 and TC-41..44 run under pytest, already installed and configured; TC-45..49 manual; no e2e, k6 or contract runner needed)
- Cross-section:         PASS  (DAG acyclic, all edges resolve; every F-01..F-14 is used by a task; chain T-04→T-05→T-06→T-07 serialises F-04/F-08; F-12 T-06→T-07; F-09 T-04→T-08; F-11 T-02→T-10; F-14 T-01→T-13; T-08/T-09/T-10/T-11 mutually file-disjoint)
- Config drift:          PASS  (no new dependency, service or port; new script entry → T-11 preflight smoke)
- Decision-promotion:    PASS  (D-02 blast:data → ADR-0005; D-03 blast:data → ADR-0006; D-01, D-04..D-07 feature/service and mechanical)
- Rounds:                1

### Plan validation rounds

| Round | Verdict | Failing dimensions | Action |
|-------|---------|--------------------|--------|
| 1     | PASS    | —                  | Continue |
