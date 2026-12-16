# CDM-03 — Implementation Plan

Status: VALIDATED

Story: `docs/stories/CDM-03.md` · Requirements: `docs/features/CDM-03/REQUIREMENTS.md` · Research: `docs/research/CDM-03.md` (GO-WITH-CONDITIONS)

Commands (from `docs/config/project-commands.yaml`): `uv run pytest`, `uv run mypy`, `uv run ruff check .`, `uv run ruff format --check .`. ADR-0001 says no package manager is declared; that is stale, `pyproject.toml` and uv now exist. No `docs/specs/python` rule changes the plan beyond generic Python 3.12 idioms (type hints, `pathlib`, `logging`, no import-time side effects).

## 1. Architecture Decisions

Technical decisions are recorded in `DECISIONS.md` (this feature's decision log). D-02 is promoted to ADR-0007 (`docs/adr/0007-business-page-file-contract.md`).

## 2. File and Module Plan

File plan (`F-NN` → path/action) is maintained in `tasks.json` `file_plan`.

## 3. Module Hierarchy

```
src/context_layer/commercial/pages.py   (new; reuses workbook.read_all, domain.read_definition, ontology.load, deploy.ConfigError)
├── plan step (pure)
│   ├── select_rows(sheet_rows) -> list[Row]
│   │   - input:  Integration Rules rows (dicts)
│   │   - output: exactly 12 rows R01-R12, sorted by id
│   │   - fails (ConfigError): missing header, blank/malformed ID, duplicate in-scope ID, != 12 in-scope rows, blank Area/rule/Rationale
│   ├── build_page(row, domain_name) -> dict       10 frozen keys, text verbatim
│   ├── render(page) -> str                        json.dumps(sort_keys, indent=2, ensure_ascii=False) + "\n"
│   └── decide(page_id, rendered, existing_bytes | None) -> Action
│       - output: write | unchanged | skip(reason); raises ConfigError on a malformed existing page
└── I/O step
    ├── write_pages(plan, out_dir) -> list[str]     temp file + os.replace per page; OSError -> WriteFailure(written ids)
    └── main(argv, *, out_dir, definition_path, config_dir, read_sheets) -> int
        - flag: --workbook (default data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx)
        - exit: 0 ok, 1 config/validation, 3 write failure
        - prints report: workbook path, sha256[:12], written, unchanged, skipped (id + reason), total
```

Entry registration: `pyproject.toml [project.scripts] context-layer-pages` (F-02). Output: `business-pages/commercial/R01.json` … `R12.json`.

## 4. State and Data Management

State & data design is maintained in `DATA-DESIGN.md`.

## 5. Task Breakdown

Task DAG + live status is maintained in `tasks.json` `tasks`. Execution order derives from `predecessors`; parallelism derives from the DAG.

## 6. Carry-Forward Risks and Conditions

### Risks addressed by tasks

| Risk id | Severity | Addressed by |
|---------|----------|--------------|
| R-02 | HIGH | T-01, T-04, T-07 |

No risk is accepted, so nothing is added to `pending_carry_forward[]`. MED and LOW risks inherit mitigations from the research doc; R-09 (uncommitted workbook) is handled by D-04 and T-10.

### Conditions for GO (research_verdict GO-WITH-CONDITIONS)

| Cond | Condition (verbatim) | Addressed by |
|------|----------------------|--------------|
| C-1 | Q2 resolved: 12 pages. Story AC 1/5/7 and data.md:73 already fix 12; no edit needed. | T-01, T-04 |
| C-2 | Plan freezes the `business-page` JSON schema (with `schema_version`), including `status`, `applies_to: []`, and the empty `certification` block. | T-07 (schema authored in `data.md` at plan time, ADR-0007), T-01, T-04 |
| C-3 | Plan adds: required-header check, strict `page_id` pattern, duplicate-id failure, atomic write, workbook sha256 in the run report. | T-01, T-03, T-04, T-05 |
| C-4 | Test: rerun bytes identical; no page written on bad input; non-draft and certified pages untouched. | T-04, T-05 |
| C-5 | Confirm the 5 pending CDM-02 manual validation items do not change `domains/commercial.json`. | T-04 (name read at runtime), T-10 (hash before and after) |
| C-6 | Measure one live run against the 10 s budget. | T-06, T-10 |

### Cross-Feature Dependency Notes

- CDM-02 `commercial-domain`: `domains/commercial.json` and `domain.read_definition` are consumed unchanged. Gate passed.
- CDM-04 consumes `docs/requirements/data.md#business-page`; its shape is frozen here (ADR-0007).
- The workbook is not committed by this story (D-04).

## 7. Test Strategy

Runner: existing `pytest` over stdlib `unittest` classes in `tests/commercial/` (no new runner, D-05). Unit tests inside the same files are tasks, not manifest TCs. Coverage target 80% on `pages.py` unless `pyproject.toml` sets another (it sets none).

| Layer | Test path | TCs covered | Notes |
|---|---|---|---|
| Integration | `tests/commercial/test_pages.py` | TC-01..09, 12, 14..21 | in-memory sheets from `pages_fakes.py`; tmp page dirs; real file bytes, no mocked filesystem |
| Integration | `tests/commercial/test_pages_cli.py` | TC-10, 11, 13, 22..26 | `main()` with injected `read_sheets`, `out_dir`; injected `os.replace` failure for exit 3; log capture for TC-26 |
| Contract | `tests/commercial/test_pages_contract.py` | TC-27, 28 | key set and types; `data.md#business-page` states schema and skip rules |
| Security | `tests/commercial/test_pages_security.py` | TC-29, 30 | traversal ids rejected before any path; no credential literal, patient column or cell value in logs |
| Performance | `tests/commercial/test_pages_perf.py` | TC-31 | real 17-sheet workbook into a tmp dir, wall time < 10 s; skip with reason if the workbook is absent. Not CI-gating |
| Manual | `docs/test-cases/CDM-03/manual.json` | TC-32 | T-10: eyeball one generated page against its sheet row |

All 32 TCs map: integration 26 (TC-01..26) + manual 1 (TC-32), performance 1, security 2, contract 2.

## Plan validation

- Date: 2026-12-16T16:00:00Z
- Verdict: PASS
- Wiring:                PASS  (F-01 registered by F-02 `[project.scripts]`; F-12 is generated data; tests are leaves)
- Docs:                  PASS  (T1 new CLI -> T-08 root README.md; T2/T3/T4 do not fire: no route, env var, service or port)
- Runner-setup:          PASS  (perf and contract TCs run under the already configured pytest; no new runner, D-05)
- Cross-section:         PASS  (DAG acyclic, edges resolve; 12 F-NN each used by a task; no unordered tasks share a file; every TC layer has a task)
- Config drift:          PASS  (no new dependency, service or port; T-09 adds the module import to `preflight:`)
- Decision-promotion:    PASS  (D-02 blast:data carries ADR-0007; D-01, D-03, D-04, D-05 are feature/mechanical)
- Rounds:                1

### Plan validation rounds

| Round | Verdict | Failing dimensions | Action |
|-------|---------|--------------------|--------|
| 1 | PASS | — | Continue |
