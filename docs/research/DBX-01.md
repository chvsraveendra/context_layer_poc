# Research: DBX-01 — Deploy UC catalog, schema and Delta tables from ontology

**Story**: docs/stories/DBX-01.md (Validated, P1) · **Assessed**: 2026-12-14

## Upstream dependency summary

- Upstream: none (story Dependencies).
- Downstream: DBX-02 consumes `gold-delta-schema` (docs/requirements/data.md). DBX-02 is validated and depends on DBX-01 by contract only (RTM row DBX-02).
- Index: `DBX-01` story=validated, rtm_source_sha=fe00a3ab7299, phase=story-validated.

## Exploration Log

- `databricks auth profiles` → `lifesciences` Valid=YES (host dbc-d8ff717d-de76); `db-agen (Default)` Valid=NO.
- `databricks warehouses list -p lifesciences` → 1 warehouse: `Serverless Starter Warehouse`, id `cef56055e0d1f730`, state STOPPED, serverless PRO, auto-stop 10 min.
- `databricks catalogs get pharma -p lifesciences` → exists, MANAGED_CATALOG, isolation ISOLATED.
- `databricks schemas list pharma` → `pharma.commercial` exists (story/handoff said "not created" for schema; only tables are absent).
- `databricks volumes list pharma commercial` → `pharma.commercial.docs` MANAGED exists.
- `pyproject.toml` → deps: `openpyxl>=3.1,<4` only. No `databricks-sql-connector`, no `databricks-sdk`. Entry point `context-layer-build` only. Requires-python `>=3.12,<3.13`.
- `uv.lock` and `.venv/Lib/site-packages` → no databricks package installed.
- `.venv/Scripts/python.exe --version` → **Python 3.12.16** (handoff said 3.15 only; corrected here).
- `src/context_layer/commercial/build.py:48-74` → `project(entity, sheets) -> Table`. Needs workbook sheet data. Dims: lowercase source columns, no provenance. Facts: plus `source_sheet`. Dedup on full row content.
- `ontology/commercial/entities.json` → 13 entities; 12 with non-null `gold_table` (7 dims, 5 facts); `AllFacts` kind=meta, gold_table null.
- `ontology.py:30-37` → `Entity` dataclass has `gold_table`, `kind`, `sources`, `measures`. Loader `ontology.load(config_dir)` at :63.
- Ran `build.project()` over every gold entity against `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx` (scratch script, not kept). Observed value types:
  - All `Report_Month` and text columns: `str`.
  - Int-valued: `nrx_est`, `trx_est`, `eligible_units`, `submitted_claims`, `paid_claims`, `rejected_claims`, `formulary_tier`, `utilization_units`.
  - Mixed int/float: `rebate_per_unit_usd` (79 float, 1 int), `rebate_amount_usd` (72 float, 8 int).
  - Row counts: product 5, territory 4, plan 4, formulary 4, pbm_contract 12, hcp 28, reporting_period 5, rx_fact 100, rebate_fact 80, claims_fact 100, coverage_fact 100, utilization_fact 100.
- `docs/requirements/RTM.md` row DBX-01 and Decisions block (line 20) → DBX-02 split rationale; contract frozen at `gold-delta-schema`.
- `docs/specs/specs.json` → databricks specs exist (project-structure, architecture, conventions, api-surface); all five `databricks/*.md` have 0 TODO markers. `verified-facts.md` is empty (no brownfield scan); no verified facts exist.
- `git status` / `git log` → branch `main` has **no commits**; all top-level paths untracked.
- `tests/commercial/` → test_build.py, test_ontology.py, test_qa.py (existing style reference).

Open:
- Does the story's type rule (date → DATE) ever apply? No: no date-typed columns in the workbook.
- Is the workbook present on the machine that runs deploy? Resolved: not needed at run time (committed map).

## Pattern map

### Existing code to extend
- `src/context_layer/commercial/build.py:48` `project()` — reuse unchanged for column names and order (AC 5). Do not modify.
- `src/context_layer/commercial/ontology.py:63` `load()` — reuse for table list derivation (AC 4).
- `pyproject.toml [project.scripts]` — add one entry alongside `context-layer-build` for the deploy entry point (name left to plan).
- `pyproject.toml [project].dependencies` — add the Databricks SQL client (new dependency; justified because stdlib and the installed set have no Databricks client).

### Existing patterns to follow
- CLI pattern: `argparse` + `main(argv) -> int` + `EXIT_*` constants (`build.py:25-27,131-142`). Mirror it.
- Config-dir default and `--config` override (`build.py:24,134`).
- Frozen dataclass for tables (`build.py:33-36`).
- Tests: pytest under `tests/commercial/`, fake executor injected (story Test mapping).

### New files to create (best guess)
- `src/context_layer/commercial/deploy.py` — target resolution, table list, DDL generation, retry/timeout, `main()`.
- `tests/commercial/test_deploy.py` — unit tests with fake executor.
- Lockfile update: `uv.lock`.

### Shared code at risk
- `build.project()` — shared with the local CSV build (`build.build`). Any change there ripples to the CSV output. Do not modify.
- `ontology/commercial/entities.json` — shared with the local build and the QA gate. Adding entities changes both.

## Risk register

| # | Dimension | Severity | Description | Mitigation |
|---|---|---|---|---|
| 1 | Dependency | LOW | DDL column map is a committed snapshot; it can drift from `project()` output if the workbook or `project()` changes. Deploy does not read `data/*.xlsx` at run time (resolved). | Committed explicit column/type map in code; unit test asserts it equals `project()` output on the workbook; a column missing from the map fails the test. |
| 2 | Domain | MED | `CREATE TABLE IF NOT EXISTS` freezes types on first run. A later workbook type change would mismatch DBX-02 loads unless the map changes. | Explicit per-column type map in code (resolved: `report_month` STRING; rebate measures DOUBLE). Test fails on any unmapped column or type divergence from `project()` output. |
| 3 | Integration | HIGH | No Databricks SQL client in `pyproject.toml`, `uv.lock`, or `.venv`. Deploy cannot send SQL. | Add one pinned client (`databricks-sql-connector`, or `databricks-sdk` statement API) to `[project].dependencies`; regenerate `uv.lock`; import only in the deploy module. |
| 4 | Performance | MED | Warehouse is STOPPED (serverless, 10-min auto-stop). First statement triggers start-up, which may exceed the 60 s per-statement timeout and consume the 120 s budget across 3 retries. | Start or wait for RUNNING with a separate start-up timeout before the first statement; apply the 60 s limit only to statements. Record the timing in the plan. |
| 5 | Security | MED | Profile `db-agen (Default)` is invalid. An implicit fallback to default auth could target the wrong workspace. Logs could echo the workspace host. | Require an explicit profile (flag or `DATABRICKS_CONFIG_PROFILE`); fail if unset (AC 8). Log profile name only, never host or token (AC 10). |
| 6 | Compatibility | LOW | DBX-02 consumes the type contract. Map is now fixed, but `docs/requirements/data.md` `gold-delta-schema` still reads "to be fixed by DBX-01". | Publish the committed type map into `gold-delta-schema` before DBX-02 planning (condition). |
| 7 | Reliability | LOW | Repo has zero commits. No baseline to diff against or to roll back to. | Create an initial commit on a feature branch before `/arh-plan-implementation`. |

## Clarifications



## Decision log (assumptions logged, not markers)

- 2026-12-14 Warehouse: use `cef56055e0d1f730` (only warehouse on `lifesciences`), passed by env var name, not hardcoded — assumption, single available warehouse.
- 2026-12-14 Databricks client: add one pinned SQL client to pyproject — assumption, no existing package covers this.
- 2026-12-14 Venv interpreter: Python 3.12.16 present — observed; handoff note of "3.15 only" is incorrect.
- 2026-12-14 Deploy column/type source: committed schema snapshot in code (explicit column and type map, tested against `build.project()` output). Deploy does not read `data/*.xlsx` at run time — user resolution of former clarification 1.
- 2026-12-14 `report_month` type: STRING, as observed in the source — user resolution of former clarification 2. The date→DATE rule has no column to apply to and is not used.
- 2026-12-14 Rebate measures `rebate_per_unit_usd`, `rebate_amount_usd`: DOUBLE — assumption, observed int/float mix promotes to float; DECIMAL remains deferred to DBX-02 QA.

## Score

| Dimension | Weight | Score (0–100) | Weighted | Basis |
|---|---|---|---|---|
| Integration | 25 | 80 | 20.0 | Workspace, warehouse, catalog, schema, volume, and profile auth verified live. Client dependency missing (fixable). |
| Compatibility | 20 | 60 | 12.0 | Type map undecided; DBX-02 contract incomplete. Markers 1–2 open. |
| Domain | 20 | 60 | 12.0 | Hidden invariants surfaced: text dates, data-inferred types, entity-to-columns coupling to workbook. |
| Performance | 15 | 70 | 10.5 | Budget logged (120 s, 60 s, 3 attempts). Cold start not yet measured. |
| Dependency | 20 | 80 | 16.0 | No upstream stories. DBX-02 depends on DBX-01 by contract only. |
| **Total** | 100 | | **70.5** | |

**Total: 71/100 → GO-WITH-CONDITIONS** (70.5 rounded half-up)

Re-score after clarification resolution: not required by clarification-marker; scores unchanged. Risks 1 and 2 downgraded (see register). Verdict unchanged.

## Conditions for GO

- PLAN adds the committed column/type map; a test asserts it equals `project()` output.
- PLAN publishes the type map into `docs/requirements/data.md` `gold-delta-schema` before DBX-02 planning.
- PLAN adds the Databricks SQL client to `pyproject.toml` and `uv.lock` (Risk 3).
- PLAN separates warehouse start-up timeout from per-statement timeout (Performance).
- Create an initial commit before implementation (Risk 7).

## Synthesis

GO-WITH-CONDITIONS, 71/100. Live checks confirm the `lifesciences` profile, the `cef56055e0d1f730` warehouse, and the `pharma.commercial` schema and `docs` volume all exist, so the environment is ready. Clarifications resolved: deploy uses a committed column/type map (no run-time workbook read), and `report_month` is STRING as observed. The main residual risk is drift between that map and workbook output; a unit test pins the map to `build.project()`. Next step: add the SQL client dependency and the map, then `/arh-plan-requirements DBX-01`.

Open clarifs: **0**.
