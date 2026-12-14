# Feature: DBX-01 — Deploy UC catalog, schema and Delta tables from ontology

## Problem
The commercial gold layer exists only as local CSVs (`build.py`). Nothing creates its Databricks home, so DBX-02 has no tables to load and the Genie ontology work cannot start. The Data Engineer has no repeatable, idempotent way to stand up the structure.

## Outcome
One command creates (if absent) catalog `pharma`, schema `pharma.commercial` and 12 empty managed Delta tables (7 dims, 5 facts) on workspace profile `lifesciences`. A second run changes nothing and exits 0. The column and type contract is published in `gold-delta-schema` for DBX-02.

## Constraints
- Target platform: Databricks workspace profile `lifesciences`; catalog `pharma` and schema `pharma.commercial` exist; volume `pharma.commercial.docs` exists; the 12 tables do not.
- SQL warehouse `cef56055e0d1f730` (serverless PRO, auto-stop 10 min) is STOPPED; the first statement incurs a cold start.
- Python 3.12 (`requires-python >=3.12,<3.13`); no Databricks client is installed today.
- `build.project()` and `entities.json` are shared with the local build and QA gate; deploy must not modify them.
- No grants, no data, no drops or alters (story scope).
- Repo has zero commits; an initial commit is required before implementation.

## Solution sketch
A new `deploy` module in `src/context_layer/commercial/` mirrors the `build.py` CLI pattern (`argparse`, `main(argv) -> int`, `EXIT_*`). It resolves the target, derives the table list from `entities.json` via `ontology.load()`, takes column names and order from `build.project()` semantics, and takes column types from a committed explicit type map. It waits for the warehouse to be RUNNING, then sends `CREATE ... IF NOT EXISTS` statements through one pinned Databricks SQL client with per-statement timeout and bounded retries.

## Addressing Research Conditions
- C-1: PLAN adds the committed column/type map; a test asserts it equals `project()` output — The map is a committed explicit per-table column-to-type mapping in the deploy module (no workbook read at deploy time). Types: int-valued measures BIGINT (`nrx_est`, `trx_est`, `eligible_units`, `submitted_claims`, `paid_claims`, `rejected_claims`, `formulary_tier`, `utilization_units`); `rebate_per_unit_usd`, `rebate_amount_usd` DOUBLE; all others, including `report_month` and `source_sheet`, STRING. A unit test runs `project()` over the workbook and fails on any column or order divergence, any unmapped column, or any type inconsistent with observed values.
- C-2: PLAN publishes the type map into `docs/requirements/data.md` `gold-delta-schema` before DBX-02 planning — The implementation updates the `types` field of `gold-delta-schema` (currently "to be fixed by DBX-01") with the full map, and DBX-02 planning is gated on that edit landing.
- C-3: PLAN adds the Databricks SQL client to `pyproject.toml` and `uv.lock` — Add exactly one client (`databricks-sql-connector`) with a pinned version to `[project].dependencies`, regenerate `uv.lock`, and import it only inside the deploy module.
- C-4: PLAN separates warehouse start-up timeout from per-statement timeout — Deploy first polls the warehouse until RUNNING under its own start-up timeout (separate setting, own failure message), then applies the 60 s limit to each statement only. The start-up wait does not count against the per-statement limit or its retry attempts. Cold-start duration is recorded in the plan.
- C-5: Create an initial commit before implementation — An initial commit on a feature branch is made before `/arh-plan-implementation`, giving a diff and rollback baseline.

## Scope
- In: deploy entry point; target resolution (flag > env > default); table list from `entities.json`; DDL from `project()` column names/order plus committed type map; warehouse start-up wait; retry/timeout; non-zero exits; credential-free logging; unit tests with a fake executor; pinned client dependency; `gold-delta-schema` publication; README update.
- Out: loading data (DBX-02); grants; DECIMAL for rebates (deferred to DBX-02 QA); dropping or altering tables; creating the warehouse, catalog-level permissions or the `docs` volume; Genie space or ontology publication; reading the workbook at deploy time.

## Functional requirements

FRs trace 1:1 to story ACs; see `docs/stories/DBX-01.md` for canonical wording.
New impl constraints introduced below (when any):

**DBX-01-FR-1** — Committed type map  *(extends AC #5 with: column types come from a committed map, not workbook inference)*

Column names and order come from `build.project()` (reused unchanged). Types come from an explicit committed map keyed by table and column. This supersedes the story Decision log's "inferred from workbook value types" rule; the resulting types are the same except `rebate_*` are DOUBLE and no DATE column exists. A column absent from the map is a hard error in tests and at DDL generation.

**DBX-01-FR-2** — Explicit profile and warehouse settings  *(extends AC #8 with: no implicit default-profile fallback)*

Profile comes from a flag or `DATABRICKS_CONFIG_PROFILE`; warehouse id comes from an env var or flag, never hardcoded. If either is unset, exit non-zero naming the missing variable, before any SQL or warehouse call. Logs name the profile only, never host or token. Target profile for this project: `lifesciences`.

**DBX-01-FR-3** — Warehouse start-up phase  *(extends AC #9 with: start-up wait is separate from statement timeout)*

Before the first statement, the warehouse is started if STOPPED and polled until RUNNING under a dedicated start-up timeout. Exceeding it exits non-zero with a start-up-specific message, distinct from a statement failure. The start-up timeout value is fixed in the plan from measured cold-start time.

**DBX-01-FR-4** — Retry classification  *(extends AC #9 with: only transient errors retry)*

Timeouts and transient connection/server errors are retried (3 attempts, exponential backoff with jitter). Syntax, permission and not-found errors fail on the first attempt. The failing statement's target object is named in the error message; credential values never are.

**DBX-01-FR-5** — Statement order  *(extends AC #1, #3 with: ordering)*

Statements run catalog, schema, then tables, so a failed catalog or schema statement stops the run before any table DDL is sent.

## Non-functional requirements

- Performance: full deploy (1 catalog, 1 schema, 12 tables) completes in under 120 s against a RUNNING warehouse; the cold-start wait is excluded from this budget and bounded by the separate start-up timeout.
- Reliability: per-statement timeout 60 s; max 3 attempts; exponential backoff with jitter. Per `.claude/rules/performance-baseline.md`: applies to all SQL I/O in the deploy module.
- Security: Per `.claude/rules/security-baseline.md`: applies to the deploy entry point, its logs and the new dependency. Feature-specific: auth by env var or profile name only; no grants issued.
- Accessibility: N/A — CLI entry point, no UI.
- Observability: one log line per statement (target object, outcome, duration ms) and a final summary of tables created / already existing / failed; start-up wait duration logged once.

## Visual spec

Not applicable — integrations.design = none; no design provider produces a spec for this project.

## Rollout plan
- **Strategy**: bang-bang
- **Feature flag**: none
- **Backout plan**: deploy is additive and creates empty tables only; to revert, a human runs `DROP TABLE` on the 12 tables in `pharma.commercial` (deploy itself never drops). No application deploy is involved.
- **Success signal**: manual run twice against `lifesciences` shows 12 tables with 0 rows after run 1, and run 2 exits 0 with all 12 reported as already existing.

## Documentation requirements
- **README updates**: `README.md` — deploy command, required env vars/profile (`DATABRICKS_CONFIG_PROFILE`, warehouse id variable), override flags and env vars, exit codes.
- **Runbook**: none — single idempotent command; backout is stated above.
- **API reference**: none — CLI only.
- **Inline code comments**: module docstring for `deploy.py`; comment on the type map stating it is pinned to `project()` by test and when to regenerate it.
- **Examples / how-to**: none beyond the README section.

## Open questions
None.

Decisions logged in `docs/stories/DBX-01.md` § Decision log.

## Approvals
- Product Gate: APPROVE — 2026-12-14, by the project owner (user), via the Product Gate prompt in /arh-plan-requirements. Unresolved clarification markers: 0 · Research verdict GO-WITH-CONDITIONS (conditions C-1 to C-5 addressed above).
