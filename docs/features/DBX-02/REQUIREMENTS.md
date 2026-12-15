# Feature: DBX-02 — Load workbook sample data into Delta tables (QA-gated, idempotent)

## Problem
DBX-01 creates 12 empty Delta tables. Nothing fills them from the workbook, so Genie has no data and the Data Engineer has no repeatable, QA-gated way to load or reload it.

## Outcome
One Python command, run only after `ontology.validate` and `qa.run_all` (Q01–Q08, rebates at cent precision) pass, fully refreshes the 12 gold tables in `pharma.commercial` from `build.project(entity)` plus 10 offline columns. A second run yields identical content and row counts. A per-table Delta-vs-projection row-count reconciliation is reported; any mismatch exits non-zero. A QA or ontology failure writes nothing.

## Constraints
- Depends on DBX-01 tables and the `gold-delta-schema` contract (`docs/requirements/data.md`): `<catalog>.<schema>.<gold_table>`, columns as `build.project()` output (facts add `source_sheet`).
- Offline columns (`offline-added-columns`, `data.md`) exist only in the workspace tables, not in the DBX-01 DDL: claims `synthetic_ndc`, `paid_rate`, `allowed_amount_usd`, `patient_oop_usd`; rebate and Rx facts `brand_name`; coverage `synthetic_ndc`, `pa_required`, `utilization_units`, `illustrative_rebate_usd`. Workspace types are authoritative (STRING); the contract BIGINT/DOUBLE applies to DBX-01 columns only.
- `build.project()`, `entities.json`, and DBX-01 `deploy.py` exit codes must not change in behaviour; `project()` output must not be altered by offline values.
- Warehouse `cef56055e0d1f730` is STOPPED; cold start is unmeasured (DBX-01 T-10 open).
- No credential literal in code, config, or logs; synthetic data only; keep the `qa.py` `PATIENT_COLUMNS` guard.

## Solution sketch
A new `load` module in `src/context_layer/commercial/` follows the `build.py`/`deploy.py` CLI pattern (`argparse`, `main(argv) -> int`, `EXIT_*`). It gates on `ontology.validate` and `qa.run_all`, derives the table list from `entities.json` (non-null `gold_table`), checks target columns with DESCRIBE and join-key uniqueness, then per table runs a full refresh (TRUNCATE then batched INSERT) over the DBX-01 `Warehouse` seam with its retry and timeout. Offline values are attached by join key after `project()` dedup, mapped by `ontology/commercial/offline_columns.json` (DBX-02-owned). It finishes with row-count reconciliation.

## Addressing Research Conditions
- C-1: Performance — run DBX-01 T-10 (cold start) before setting the start-up timeout; the 120 s budget covers statements only — Load reuses `deploy.ensure_running` with a start-up timeout set from the T-10 measurement (DBX-01 D-04), separate from the 60 s statement timeout. PLAN schedules T-10 before the timeout task; the Manual test records measured load time.
- C-2: Domain — pre-load uniqueness check on each join key; fail closed on duplicates; read-only check of the four sheets in PLAN — Before any write, `load.py` verifies each join key (Aggregate_ID, Settlement_ID, Record_ID, Coverage_Record_ID) maps to at most one workbook row; any duplicate exits 1 with nothing written (see DBX-02-FR-3). Unit test for a duplicate key; PLAN includes a read-only check of the four real sheets.
- C-3: Integration — DESCRIBE target columns before any write; missing → EXIT_CONFIG, nothing written — Before the first TRUNCATE, DESCRIBE each target table and require every `project()` and offline column. Any missing column exits 1 naming table and column, with nothing written. README documents the manual column add for a fresh catalog/schema override (see DBX-02-FR-4).
- C-4: Dependency — DBX-01 T-10 remains open; inherited — DBX-02 does not close T-10. Its warehouse start-up timeout and the Manual test depend on it; PLAN sequences T-10 first and records the measurement. Until measured, the DBX-01 provisional 300 s start-up default applies.

## Scope
- In: `load.py` entry point; QA/ontology gate; table list from ontology config; full refresh per table; batched INSERT; catalog/schema override (flag, env); `offline_columns.json` and its attach logic; DESCRIBE and join-key pre-checks; row-count reconciliation; retry/timeout reuse; unit tests with a fake `Warehouse`; README section; DBX-01 warehouse exit code 2 → 4 alignment as recorded in the story.
- Out: creating tables or columns (DBX-01; manual column add only documented); changing `build.project()` or `gold_types.py`; DECIMAL types; grants; Genie space and ontology publication (deferred to later DBX stories); jobs or notebooks; loading AllFacts (no gold table); E2E automation.

## Functional requirements

FRs trace 1:1 to story ACs; see `docs/stories/DBX-02.md` for canonical wording.
New impl constraints introduced below (when any):

**DBX-02-FR-1** — Exit codes  *(extends AC #2, #5, #8 with: code assignment)*

0 success; 1 config/ontology error, missing target column, duplicate join key; 2 build `EXIT_QA` (any Q01–Q08 failure); 3 statement failure after retries (`EXIT_STATEMENT`); 4 warehouse start-up failure (`EXIT_WAREHOUSE`). Reconciliation mismatch exits 3. Load and `build.py` never share a code with a different meaning; a test asserts the set. DBX-01 warehouse start-up moves from 2 to 4 (supersedes DBX-01 D-03).

**DBX-02-FR-2** — Full refresh and batching  *(extends AC #1, #3 with: statement shape)*

Per table: TRUNCATE (or INSERT OVERWRITE), then INSERT in batches of 500 rows per statement; values are rendered as escaped literals. Table order follows ontology config; dimensions before facts. Row count after load equals `len(project(entity).rows)`: dedup on `project()` columns happens first, offline values are attached by key afterwards.

**DBX-02-FR-3** — Offline attach and join keys  *(extends AC #9 with: mapping and key rules)*

`ontology/commercial/offline_columns.json` lists per entry: sheet, workbook source column, target table, target column, type STRING, join key. Join key equals the gold key: claims `Aggregate_ID`, rebate `Settlement_ID`, Rx `Record_ID`, coverage `Coverage_Record_ID`. Caremark `Synthetic_NDC` maps to `commercial_coverage_fact.synthetic_ndc`. `ontology.load()` reads the file by an explicit named read. A key matching more than one workbook row fails closed before any write (exit 1). A workbook column with no target is logged by name, never dropped silently; a gold row with no workbook match gets NULL for its offline columns.

**DBX-02-FR-4** — Target column pre-check  *(extends AC #1 with: DESCRIBE before write)*

DESCRIBE each target table before the first write. Required columns: all `project()` columns plus the offline targets for that table. Any missing: exit 1, name table and column, nothing written.

**DBX-02-FR-5** — Settings and logging  *(extends AC #4, #7 with: reuse)*

Reuse `deploy.resolve_settings`, `_pick`, `validate_identifier` (flag > env > default `pharma.commercial`; profile and warehouse id from flag/env, never hardcoded). Logs name the profile only, never host or token.

## Non-functional requirements

- Performance: full load of ~380 sample rows completes in under 120 s against a RUNNING warehouse; cold-start wait excluded and bounded by the separate start-up timeout.
- Reliability: at most 3 attempts per statement, exponential backoff with jitter; 60 s per-statement timeout; 500 rows per INSERT. Per `.claude/rules/performance-baseline.md`: applies to all SQL I/O in `load.py`.
- Security: Per `.claude/rules/security-baseline.md`: applies to the load entry point and its logs. Feature-specific: auth by env var or profile name only; secret-scan hooks apply; synthetic data only.
- Accessibility: N/A — CLI entry point, no UI.
- Observability: one log line per table (table name, rows loaded, reconciliation result) and a final summary; unmapped workbook columns logged by name; start-up wait duration logged once.

## Visual spec

N/A — backend data feature, design mode none

## Rollout plan
- **Strategy**: bang-bang
- **Feature flag**: none
- **Backout plan**: the load only writes data into existing tables; a human runs `TRUNCATE TABLE` on the 12 tables to empty them. The load never drops or alters.
- **Success signal**: Manual run twice against the real warehouse: identical row counts per table, reconciliation clean, exit 0 both times; measured load time recorded.

## Documentation requirements
- **README updates**: `README.md` — load command, flags and env vars (catalog/schema, profile, warehouse id), exit codes (0/1/2/3/4), manual add of the 10 offline columns on a fresh target, `offline_columns.json` purpose.
- **Runbook**: none — single idempotent command; backout stated above.
- **API reference**: none — CLI only.
- **Inline code comments**: module docstring for `load.py`; comment in `offline_columns.json` consumer stating workspace STRING types are authoritative.
- **Examples / how-to**: none beyond the README section.

## Open questions
None.

Decisions logged in `docs/stories/DBX-02.md` § Decision log.

## Approvals
- Product Gate: APPROVE — 2026-12-14, by the project owner (user), via the Product Gate prompt in /arh-plan-requirements. Unresolved clarification markers: 0 · Research verdict GO-WITH-CONDITIONS (conditions C-1 to C-4 addressed above). Flagged decisions (duplicate key exit 1; reconciliation mismatch exit 3; statement count re-checked in PLAN) accepted as drafted.
