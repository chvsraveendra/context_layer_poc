# CDM-02 — Implementation Plan

Status: PLANNED · Story: `docs/stories/CDM-02.md` · Research: GO-WITH-CONDITIONS · Design: n/a

## 1. Architecture Decisions

Technical decisions are recorded in `DECISIONS.md` (this feature's decision log). No entry meets the ADR promotion rule (all `blast:feature|service`, `rev:mechanical`); tags are metadata and reversible by `UNSET TAGS`.

## 2. File and Module Plan

File plan (`F-NN` → path/action) is maintained in `tasks.json` `file_plan`.

## 3. Module Hierarchy

```
domains/commercial.json   (new: name, description, owner, member_tables)

src/context_layer/commercial/
└── domain.py   (new; imports deploy/load/ontology, edits none)
    - input:  argv, env, definition file, ontology config, LoadWarehouse
    - output: exit 0 | 1 config (definition, member mismatch) | 3 denied/conflict/missing table/statement/read-back | 4 start-up
              + stdout report; one log line per object; summary "tagged N of 13"
    - public: main(argv, env, connect, sleep, rng, clock) -> int
              DEFINITION_PATH, TAG_KEY, TOTAL_BUDGET_S=60, EXIT_* (= deploy values)
              Definition, read_definition(path, onto) -> Definition
              tag_sql(catalog, schema, kind, table, value) -> str
    - private: conflict reads, privilege check (spike method), apply loop, read-back gate
    - reused:  deploy.{with_retry, validate_identifier, resolve_settings, table_names, ConfigError, EXIT_*, _default_connect, _describe},
               load.{LoadWarehouse, _query, _quote, _quote_literal}, ontology.load
```

Trigger map: console script `context-layer-domain` (`pyproject.toml [project.scripts]`) and `python -m context_layer.commercial.domain` → `main`. Flow (D-03..D-06): `resolve_settings` + `--definition` → read definition, load ontology, match members (exit 1, no connection) → `connect` + `ensure_running` (4) → `list_tables` (missing table: 3) → two tag-view reads for conflicts (3) → 13 privilege checks (3) → `SET TAGS` schema then 12 tables with retry (3) → two read-back queries and gate (3) → report, budget warning at over 60 s.

## 4. State and Data Management

State & data design is maintained in `DATA-DESIGN.md`.

## 5. Task Breakdown

Task DAG + live status is maintained in `tasks.json` `tasks`. Execution order derives from `predecessors`; parallelism derives from the DAG.

## 6. Carry-Forward Risks and Conditions

Risks from `docs/research/CDM-02.md` § Risk register (numbered by row). MED and LOW risks inherit their mitigation from the research doc.

### Risks addressed by tasks

| Risk id | Severity | Addressed by |
|---------|----------|--------------|
| R-01 (APPLY TAG denial unverified) | HIGH | T-04 (pre-flight), T-10 (live denial), D-03 |
| R-02 (about 28 statements vs 60 s) | HIGH | T-05 (budget warning), T-07 (TC-28..30), T-11 (measured run), T-12; D-04 |

### Risks accepted (carry-forward)

None. No risk is accepted without a task; no `pending_carry_forward` entry is written. Manual TC-36..40 are covered by T-01, T-10, T-11, T-13, T-14.

### Conditions for GO (research_verdict GO-WITH-CONDITIONS)

| Cond | Condition (verbatim) | Addressed by |
|------|----------------------|--------------|
| C-1 | Live spike before the first apply: confirm `ALTER ... SET TAGS` syntax, tag key/value rules, idempotent re-set, persistence across OPTIMIZE and overwrite, and no `DESCRIBE HISTORY` data commit. | T-01 (first task; T-03 and T-04 depend on it) |
| C-2 | Live denial test with an identity lacking APPLY TAG / USE SCHEMA. The command must exit 3 and write nothing. | T-04 (fake-warehouse unit tests), T-10 (live), before first apply T-11 |
| C-3 | Measure the live tagging run (about 28 statements). If over 60 s, PLAN must pick: drop per-object probe after the first object, or make the budget warn-only. | T-11 (measure), T-12 (narrow if over); default and fallback in D-04 |
| C-4 | Pre-flight conflict check for pre-existing `domain` tags with a different value (AC 4). | T-04 (unit), T-13 (live) |
| C-5 | PLAN writes the final definition path into `docs/requirements/data.md` `commercial-domain`. | Written at plan time; T-02 re-verifies after the spike, T-08 asserts it (TC-32) |
| C-6 | PLAN confirms the owner value. | T-02 (`Oleg Zabolotsky`, confirmed by the project owner; asserted non-empty in T-03) |

### Cross-Feature Dependency Notes

- Reads gold table names from DBX-01 (`gold-delta-schema`) via `deploy.table_names`; no change to `deploy.py`, `load.py`, `ontology/commercial/*.json` or `gold_types.py` (TC-33).
- CDM-03 reads `commercial-domain` in `data.md`; the shape was filled at plan time.
- Live tasks T-01, T-10, T-11, T-13, T-14 are manual and each needs the user's go-ahead before any write to the shared workspace. T-01 writes scratch objects only (D-02); T-10 writes nothing; T-11, T-13, T-14 write tags to gold objects and run only after T-04 and T-10. The T-13 pre-tag with another value is reverted to `Commercial` in the same task.
- No task writes a tag to a gold object before the pre-flight (T-04) exists.

## 7. Test Strategy

Runner: existing pytest over stdlib `unittest` under `tests/commercial/` (`uv run pytest tests/commercial`); no e2e, performance or contract runner to install (performance and contract TCs are in-process tests on a fake warehouse and fake clock). The only e2e TC (TC-40) is manual. Unit tests live inside the implementing tasks and are not manifest TCs. Coverage: 35 automatable and 5 manual TCs, all mapped.

| Layer | Test path | TCs covered | Notes |
|-------|-----------|-------------|-------|
| Unit | `tests/commercial/test_domain_plan.py`, `domain_fakes.py` | — (tasks.json) | definition validation, SQL builders, report text |
| Integration (definition) | `tests/commercial/test_domain_plan.py` | TC-14, TC-15, TC-16, TC-17 | ontology-derived members, mismatch, unknown field, value rules |
| Integration (pre-flight) | `tests/commercial/test_domain_preflight.py` | TC-07, TC-08, TC-09, TC-10, TC-11 | fake denies APPLY TAG or USE SCHEMA, seeds conflicts; zero tag statements |
| Integration (main) | `tests/commercial/test_domain.py` | TC-01..06, TC-12, TC-13, TC-18..23 | statement order and form, read-back gate and 1+1 queries, idempotent rerun, overrides, retry, exit 3/4, credentials, metadata-only allow-list, log lines |
| Security | `tests/commercial/test_domain_security.py` | TC-24, TC-25, TC-26, TC-27 | injection via name, override, member; no credential or host in output |
| Performance | `tests/commercial/test_domain_perf.py` | TC-28, TC-29, TC-30 | fake clock under 60 s, statement count about 28, boundary and warning-only |
| Contract | `tests/commercial/test_domain_contract.py` | TC-31..35 | definition fields and git-tracked, data.md path equals constant, protected files untouched, `main`/script entry, README content |
| Manual live | `docs/features/CDM-02/SPIKE.md` evidence | TC-36 (T-01), TC-37 (T-10), TC-38 (T-11), TC-39 (T-13), TC-40 (T-14) | user go-ahead before any workspace write |

Counts: integration 23, security 4, performance 3, contract 5 = 35 automatable; manual 5 (integration 2, security 1, performance 1, e2e 1). Execution of manual TCs is deferred to live runs because they need a real workspace; no test layer is deferred for the automatable set. Contract TC-33 compares changed paths against `main` (`git diff --name-only`) and skips when git or `main` is absent.

## Plan validation

- Date: 2026-12-15
- Verdict: PASS
- Wiring:                PASS  (domain.py registered in `pyproject.toml` F-08 and preflight import F-09; `domains/commercial.json` consumed by `DEFINITION_PATH` in domain.py; tests and docs are leaves)
- Docs:                  PASS  (T1/T2/T4 not fired: no new top-level root, route or service; T3 not fired: no new env var; README section is T-09 per PRD)
- Runner-setup:          PASS  (no e2e/performance/contract runner needed: all automatable TCs run under existing pytest; TC-40 e2e is manual)
- Cross-section:         PASS  (DAG acyclic; every F-NN covered; every task file resolves; unordered pairs have disjoint files)
- Config drift:          PASS  (no new dependency or service; new console script gets a preflight import line in T-06)
- Decision-promotion:    PASS  (D-01..D-06 are `blast:feature|service`, `rev:mechanical`; no ADR required)
- Rounds:                1

### Plan validation rounds

| Round | Verdict | Failing dimensions | Action |
|-------|---------|--------------------|--------|
| 1     | PASS    | —                  | Continue |
