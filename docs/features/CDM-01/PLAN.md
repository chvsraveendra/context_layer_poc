# CDM-01 — Implementation Plan

Status: PLANNED · Story: `docs/stories/CDM-01.md` · Research: GO-WITH-CONDITIONS · Design: n/a

## 1. Architecture Decisions

Technical decisions are recorded in `DECISIONS.md` (this feature's decision log). No decision meets the ADR promotion rule (all `blast:feature|service`, `rev:mechanical`); ADR-0005 (TRUNCATE + INSERT only in `load.py`) is honored, not changed. D-03 records the spike measurements and the 120 s apply budget; D-09 flags the stale ADR-0001 package-manager text as a promotion item for the owner.

## 2. File and Module Plan

File plan (`F-NN` → path/action) is maintained in `tasks.json` `file_plan`.

## 3. Module Hierarchy

```
ontology/commercial/column_comments.json   (config, new: dataset_tables, 9 drafts)

src/context_layer/commercial/
└── comments.py   (new; imports deploy/load/qa/workbook/ontology, edits none of them)
    - input:  argv, env, workbook (Data Dictionary sheet), config dir, LoadWarehouse
    - output: exit 0 | 1 config (unmapped, unmatched, missing, too long) | 3 statement/privilege/read-back | 4 start-up
              + stdout report; per-table log lines (counts only)
    - public: main(argv, env, connect, sleep, rng, clock) -> int
              DRAFT_PREFIX, MAX_COMMENT_CHARS=64_000, APPLY_BUDGET_S=120, EXIT_* (= deploy values)
              ColumnComment, CommentPlan, build_plan(onto, sheets, config) -> CommentPlan
              alter_sql(catalog, schema, comment) -> str, render_report(...)
    - private: columns query, preflight probes, apply loop, read-back gate
    - reused:  deploy.{with_retry, validate_identifier, resolve_settings, ConfigError, EXIT_*, _default_connect, _describe},
               load.{LoadWarehouse, sql_literal, _workbook_arg, _quote, _quote_literal, _query}, qa.PATIENT_COLUMNS,
               gold_types.GOLD_TYPES, ontology.load (offline_columns), workbook.read_all
```

Trigger map: console script `context-layer-comments` (`pyproject.toml [project.scripts]`) and `python -m context_layer.commercial.comments` → `main`. Flow (D-08): split `--preflight-only` and `--workbook` → `deploy.resolve_settings` → read workbook, config, ontology → `build_plan` (exit 1, no connection) → `connect` + `ensure_running` (4) → one `information_schema.columns` query: missing columns (1), current comments → 12 per-table no-op probes (3) → 74 `ALTER ... COMMENT` with retry (3) → read-back query and gate (3) → report. `--preflight-only` stops after the probes with exit 0.

## 4. State and Data Management

State & data design is maintained in `DATA-DESIGN.md`.

## 5. Task Breakdown

Task DAG + live status is maintained in `tasks.json` `tasks`. Execution order derives from `predecessors`; parallelism derives from the DAG.

## 6. Carry-Forward Risks and Conditions

Risks from `docs/research/CDM-01.md` § Risk register. MED and LOW risks inherit their mitigation from the research doc.

### Risks addressed by tasks

| Risk id | Severity | Addressed by |
|---------|----------|--------------|
| R-01 (privilege unverified) | HIGH | T-03 (probes), T-04 (TC-16/17), T-06 (README grant), T-09 (live gate) |
| R-02 (74 ALTERs vs 120 s) | HIGH | T-03 (statement shape, budget warning), T-08 (TC-21), T-10 (measured run); D-02, D-03 |
| P-1 (plan-introduced: 12 probes raise the projection to ~107 s, margin ~13 s) | MED | T-08, T-10; upgrade path in D-03 |
| P-2 (plan-introduced: probe on a NULL comment may store `''`) | LOW | T-09 records the observed state; D-04 |

### Risks accepted (carry-forward)

| Risk id | Severity | Rationale |
|---------|----------|-----------|
| R1-privilege-check-unverified | HIGH | Untested no-MODIFY path and unverified table ownership (SPIKE.md TC-26 PARTIAL). Not accepted as-is: T-09 runs `--preflight-only` live with both identities before the first real apply (T-10), and the item is resolved only with that evidence. Filed in `state.json` `pending_carry_forward` so the merge gate sees it until then. |

### Conditions for GO (research_verdict == GO-WITH-CONDITIONS)

| Cond | Condition (verbatim) | Addressed by |
|------|----------------------|--------------|
| C-1 | Integration: pre-flight privilege check before any ALTER; fail closed, nothing written. Document required grant in README. | T-03, T-04, T-06, T-09 |
| C-2 | Performance: spike one ALTER round-trip and warehouse start-up; set budget from measurement; batch per table if multi-clause ALTER is supported. | Spike done (`SPIKE.md`; D-02, D-03: multi-clause unsupported, 74 statements, 120 s), T-03, T-08, T-10 |
| C-3 | Domain: resolve the `source_sheet` marker. | T-01 (draft text), T-02, T-04 (TC-04) |
| C-4 | Domain: read back comments after apply. | T-03, T-04 (TC-18, TC-19) |
| C-5 | Domain: document rerun-after-rebuild. | T-06, T-07 (TC-25) |
| C-6 | Security: import `qa.PATIENT_COLUMNS`; unit test a patient-named dictionary row. | T-02, T-04 (TC-15), T-07 |
| C-7 | Draft prefix: drafts flagged, dictionary comments never prefixed. | T-02, T-03, T-04 (TC-04, TC-05) |
| C-8 | Reuse of deploy/load seam; keep ALTERs out of `load.py` (ADR-0005). | T-02, T-03, T-07 (TC-24) |

### Cross-Feature Dependency Notes

- Consumes `gold-delta-schema` (DBX-01) and `offline-added-columns` (DBX-02), both live. CDM-01 produces no registered contract.
- ADR-0001 states "no `pyproject.toml`", which is stale. Promotion item for the owner (D-09): a superseding ADR should record uv, pytest, ruff, mypy and hatchling. Not edited here.
- Pre-apply gate: T-10 depends on T-09. The first real apply must not run before the live privilege check passes.
- Deviation noted for TC-24: `backoff_delay` and `Warehouse` are not imported by `comments.py` (unused imports fail ruff F401); the test asserts they are not redefined there, and identity for every name it does import.

## 7. Test Strategy

Tests are `unittest.TestCase` classes run by `uv run pytest` (project convention, `docs/config/project-commands.yaml`). No project coverage threshold is configured in `pyproject.toml`; none is added.

| Layer | Test path | TCs covered | Notes |
|---|---|---|---|
| Unit | `tests/commercial/test_comments_plan.py`, `tests/commercial/test_comments_apply.py` | — (tasks.json) | pure plan, probes, apply, retry, gate; fake in `tests/commercial/comments_fakes.py` |
| Integration | `tests/commercial/test_comments.py` | TC-01..TC-20 | `main()` against the recording fake (stores comments, serves `information_schema`, grants or denies MODIFY); fixture workbook and config dirs under a temp dir; no live workspace |
| Performance | `tests/commercial/test_comments_perf.py` | TC-21 | virtual clock, spike latencies; asserts elapsed <= 120 s, 74 ALTER + 12 probes; not a live measurement; runner is the existing pytest config, no new runner |
| Security | `tests/commercial/test_comments_security.py` | TC-22, TC-23 | sentinel token absent from stdout/stderr/logs; injection payload stays one literal |
| Contract | `tests/commercial/test_comments_contract.py` | TC-24, TC-25 | seam reuse, no ALTER in `load.py`, README phrases and exit codes; pytest, no separate contract runner |
| Manual | `docs/test-cases/CDM-01/manual.json` | TC-26 (T-09), TC-27 (done, `SPIKE.md`), TC-28 (T-10) | live `lifesciences`; TC-26 uses `--preflight-only`; TC-28 is the only e2e TC and is manual, so no e2e runner exists to set up |

All 28 TCs are accounted for: 25 automatable (TC-01..25), 3 manual (TC-26..28). The author-time check for each automated TC is that it runs under `uv run pytest` with the fake; nothing is deferred.

## Plan validation

- Date: 2026-12-15
- Verdict: PASS
- Wiring:                PASS  (comments.py → F-07 pyproject script; column_comments.json read by comments.py; tests and README are leaves)
- Docs:                  PASS  (T1 new CLI → T-06 README; T2/T3/T4 do not fire: no HTTP route, no new env var (deploy vars reused), no service or port)
- Runner-setup:          PASS  (perf and contract TCs run under the existing pytest config in pyproject.toml; TC-28 e2e is manual, T-09/T-10 are its tracked tasks; no external runner declared)
- Cross-section:         PASS  (DAG acyclic, 10 tasks, 13 F-NN all used, no unordered tasks share a file; every test layer has a task)
- Config drift:          PASS  (C1 no new dependency; preflight smoke added in T-05; C2/C3 not triggered)
- Decision-promotion:    PASS  (D-01..D-09 are feature/service blast, mechanical reversibility; no ADR required)
- Rounds:                1

### Plan validation rounds

| Round | Verdict | Failing dimensions | Action |
|-------|---------|--------------------|--------|
| 1     | PASS    | —                  | Continue to /arh-implement |
