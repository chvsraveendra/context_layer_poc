# DBX-01 — Implementation Plan

Status: PLANNED · Story: `docs/stories/DBX-01.md` · Research: GO-WITH-CONDITIONS · Design: n/a

## 1. Architecture Decisions

Technical decisions are recorded in `DECISIONS.md` (this feature's decision log). Promoted: D-01 → ADR-0003 (databricks-sdk), D-02 → ADR-0004 (committed type map). D-01 deviates from REQUIREMENTS C-3's example client (`databricks-sql-connector`); flagged for plan review.

## 2. File and Module Plan

File plan (`F-NN` → path/action) is maintained in `tasks.json` `file_plan`.

## 3. Module Hierarchy

```
src/context_layer/commercial/
├── gold_types.py   (data only)
│   - input:  none
│   - output: GOLD_TYPES: dict[table, dict[column, "BIGINT"|"DOUBLE"|"STRING"]] (ordered)
│   - public: GOLD_TYPES
└── deploy.py
    - input:  argv, env, ontology/commercial/entities.json (via ontology.load), gold_types
    - output: exit code 0 ok | 1 config | 2 warehouse start-up | 3 statement failure; stderr log lines
    - public: main(argv) -> int, EXIT_*, Warehouse (Protocol: ensure_running, execute, list_tables),
              Settings, resolve_settings(argv, env), table_names(ontology), create_table_sql(...),
              run_deploy(settings, warehouse, sleep, rng) -> Summary, TransientError, PermanentError
    - private: SdkWarehouse adapter (lazy `import databricks.sdk`; sole import site)
```

Trigger map: console script `context-layer-deploy` (`pyproject.toml [project.scripts]`) and `python -m context_layer.commercial.deploy` → `main`. Flow: resolve settings → validate identifiers → build table list + DDL (no SQL yet) → `ensure_running` (start-up timeout) → `CREATE CATALOG` → `CREATE SCHEMA` → `list_tables` → 12 × `CREATE TABLE IF NOT EXISTS` → summary.

## 4. State and Data Management

State & data design is maintained in `DATA-DESIGN.md`.

## 5. Task Breakdown

Task DAG + live status is maintained in `tasks.json` `tasks`. Execution order derives from `predecessors`; parallelism derives from the DAG.

## 6. Carry-Forward Risks and Conditions

Risks from `docs/research/DBX-01.md` § Risk register.

### Risks addressed by tasks

| Risk id | Severity | Addressed by |
|---------|----------|--------------|
| R-03 (client missing) | HIGH | T-02, T-07, T-08 |
| R-04 (cold start) | MED | T-06, T-07, T-10 |
| R-05 (implicit profile / log leak) | MED | T-05, T-06, T-09 |
| R-02 (types frozen on first CREATE) | MED | T-03 |
| R-01 (map drift) | LOW | T-03 |
| R-06 (contract unpublished) | LOW | T-04 |
| R-07 (zero commits) | LOW | T-01 |

### Risks accepted (carry-forward)

None.

### Conditions for GO (research_verdict GO-WITH-CONDITIONS)

| Cond | Condition (verbatim) | Addressed by |
|------|----------------------|--------------|
| C-1 | PLAN adds the committed column/type map; a test asserts it equals `project()` output. | T-03 |
| C-2 | PLAN publishes the type map into `docs/requirements/data.md` `gold-delta-schema` before DBX-02 planning. | T-04 (published at plan time; test keeps text and map in sync) |
| C-3 | PLAN adds the Databricks SQL client to `pyproject.toml` and `uv.lock` (Risk 3). | T-02 (`databricks-sdk`, per D-01 / ADR-0003) |
| C-4 | PLAN separates warehouse start-up timeout from per-statement timeout (Performance). | T-06, T-07; cold start measured in T-10 (provisional 300 s default, D-04) |
| C-5 | Create an initial commit before implementation (Risk 7). | T-01 |

### Cross-Feature Dependency Notes

DBX-02 consumes `gold-delta-schema` (`docs/requirements/data.md#gold-delta-schema`), already filled. Cold-start measurement is deferred to T-10 because measuring during planning would start a billable warehouse.

## 7. Test Strategy

| Layer | Test path | TCs covered | Notes |
|-------|-----------|-------------|-------|
| Unit | `tests/commercial/test_gold_types.py`, `test_deploy.py` | — (tasks.json) | settings, DDL, retry/backoff (injected sleep/rng), SDK adapter mapping on stubs |
| Integration (automated, fake Warehouse, real ontology/workbook) | `tests/commercial/test_gold_types.py` | TC-03, TC-04 | pinned to `project()` over the workbook |
| Integration (automated, fake Warehouse) | `tests/commercial/test_deploy.py` | TC-01, TC-02, TC-05, TC-06, TC-07, TC-08 | no DB mocked: Warehouse protocol is the seam; no real network |
| Security | `tests/commercial/test_deploy.py` | TC-09, TC-10 | no credential in logs on failure paths; CREATE-only statements |
| Contract | `tests/commercial/test_gold_schema_contract.py` | TC-11 | published types equal map; runner is pytest (already installed), no new runner |
| Manual | `docs/features/DBX-01/MANUAL-TESTS.md` | TC-12..TC-21 | deferred to T-10: needs live `lifesciences` warehouse; TC-20 is a manual timing check, no perf runner |

Automated: 11 TCs (8 integration, 2 security, 1 contract). Manual: 10. E2E: none (requires a live warehouse). Coverage: project's own config sets no threshold; target 80% on `deploy.py`/`gold_types.py` via fake-Warehouse tests.

## Plan validation

- Date: 2026-12-14
- Verdict: PASS
- Wiring:                PASS  (deploy.py consumed by `[project.scripts]` in F-03; gold_types.py imported by deploy.py; tests are leaves)
- Docs:                  PASS  (T1 CLI entry + T3 new env vars → T-09 root README; no HTTP route, no service/port. `.env.example` absent in repo; env vars documented in README)
- Runner-setup:          PASS  (no e2e/perf TCs automated; contract TC uses installed pytest)
- Cross-section:         PASS  (DAG acyclic; every F-NN used: F-03/F-04 T-02, F-01/F-05 T-03, F-06 T-04, F-02/F-07 T-05..07, F-08 T-08, F-09 T-09, F-10 T-10; F-02/F-07 writers T-05→T-06→T-07 chained; T-02 vs T-03 file-disjoint)
- Config drift:          PASS  (C1 new dep → T-08 preflight; no new service or port)
- Decision-promotion:    PASS  (D-01 blast:system → ADR-0003; D-02 blast:data → ADR-0004; D-03..D-09 feature/mechanical)
- Rounds:                1

### Plan validation rounds

| Round | Verdict | Failing dimensions | Action |
|-------|---------|--------------------|--------|
| 1     | PASS    | —                  | Continue |
