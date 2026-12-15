# Story: DBX-02 — Load workbook sample data into Delta tables (QA-gated, idempotent)

**Epic**: DBX
**Status**: Validated
**Priority**: P1
**Owner**: —
**Updated**: 2026-12-14

## User story

As a Data Engineer, I want a Python entry point that loads the workbook's gold data into the deployed Delta tables only after QA passes, so that the tables hold verified data and reruns give the same result.

## Acceptance criteria

1. Given the DBX-01 tables exist and `ontology.validate` and `qa.run_all` (Q01–Q08, rebates at cent precision) pass, when the load runs, then each of the 12 gold tables (7 dims, 5 facts; none for AllFacts) is populated from `build.project(entity)` output.
2. Given `ontology.validate` or any of Q01–Q08 fails, when the load runs, then no table is written and the process exits with the same non-zero exit code as the build command for that failure.
3. Given a successful load, when the load is run a second time, then each table is fully refreshed and its content and row count equal the first run (no duplicates).
4. Given no overrides, when the load runs, then it targets `pharma.commercial`; given a CLI flag or env var for catalog/schema, then the override target is used instead.
5. Given a completed load, when it finishes, then it reports a per-table row-count reconciliation of Delta rows against the gold projection, and exits non-zero if any table differs.
6. Given a table list, when the load runs, then the tables are derived from ontology config (entities with non-null `gold_table`), not a hardcoded list.
7. Given the load runs, when it connects, then it sends Databricks SQL to a SQL warehouse using credentials resolved by env var or profile name; no credential literal appears in code, config, or logs.
8. Given a transient SQL warehouse error, when a statement fails, then it is retried up to the bounded attempt limit with exponential backoff and jitter, then fails with a non-zero exit.
9. Given the offline-added columns in `docs/requirements/data.md#offline-added-columns`, when the load runs, then each listed workbook column is written to its target column in the table that holds it; a workbook column with no target is reported in the log, not dropped silently.

## Non-functional requirements

- Performance: full load of ~380 sample rows (per RTM Decisions) completes in under 120 s — assumption (source gave no budget; per Decision log).
- Reliability: at most 3 attempts per statement, exponential backoff with jitter; 60 s timeout per statement — assumption (source required bounds, gave no values; per Decision log). Inserts batched at 500 rows per statement — assumption (per Decision log).
- Security: auth by env var or profile name only, never literals (per RTM Decisions); secret scan hooks apply.
- Accessibility: N/A — CLI entry point, no UI.
- Observability: per-table log line with table name, rows loaded, and reconciliation result (per RTM Decisions: row-count reconciliation).

## Dependencies

- Upstream: DBX-01 via contract `gold-delta-schema` (`docs/requirements/data.md`) — location `<catalog>.<schema>.<gold_table>`, 12 managed Delta tables, columns same names/order as `build.project(entity)` output (facts add `source_sheet`). Buildable against a stubbed schema. Also `offline-added-columns` (`docs/requirements/data.md`): columns present in the workspace tables but not produced by DBX-01 (claims synthetic_ndc, paid_rate, allowed_amount_usd, patient_oop_usd; brand_name on rebate and Rx facts; coverage synthetic_ndc, pa_required, utilization_units, illustrative_rebate_usd).
- Downstream: none.

## Test mapping

- E2E: NA — needs a live SQL warehouse; covered by Manual.
- Unit: load entry point with mocked SQL connector (gating, exit codes, full-refresh statements, batching, retry, target override, reconciliation); table-list derivation from ontology config.
- Manual: run against a real SQL warehouse twice and confirm identical row counts.

## Clarifications

- (a) Resolved (best decision, user-delegated): offline-column mapping lives in `ontology/commercial/offline_columns.json`, owned by DBX-02. Not in `build.project()` or `gold_types.py`.
- (b) Resolved (user confirmed): Caremark `Synthetic_NDC` maps to `commercial_coverage_fact.synthetic_ndc`.
- (c) Resolved (user): workspace types are authoritative for offline columns (STRING as observed). Contract BIGINT/DOUBLE applies to DBX-01 columns only.

## Decision log

- 2026-12-14 Catalog/schema: `pharma.commercial`, overridable by CLI flag or env var (per user-resolved decision, RTM Decisions)
- 2026-12-14 Load mechanism: Python entry point sending Databricks SQL to a SQL warehouse; not a job or notebook (per user-resolved decision, RTM Decisions)
- 2026-12-14 Reload: full refresh per table (TRUNCATE/INSERT OVERWRITE) (per user-resolved decision, RTM Decisions)
- 2026-12-14 Gating: `ontology.validate` + `qa.run_all` Q01–Q08, rebates at cent precision; QA failure loads nothing, same exit codes as build (per RTM Decisions)
- 2026-12-14 Table set: 12 entities with gold_table, derived from ontology config (per RTM Decisions)
- 2026-12-14 Load time budget: 120 s — assumption, small dataset (~380 rows); no source budget
- 2026-12-14 Retry limit: 3 attempts — assumption, source required bounded retries without a value
- 2026-12-14 Statement timeout: 60 s — assumption, source required explicit timeouts without a value
- 2026-12-14 Insert batch size: 500 rows per statement — assumption, source said "batched INSERT" without size
- 2026-12-14 Reconciliation mismatch: non-zero exit — assumption, source required reconciliation but not its failure behaviour
- 2026-12-14 Offline-column mapping home: `ontology/commercial/offline_columns.json`, DBX-02-owned (best decision, user-delegated; clarification a)
- 2026-12-14 Offline-column types: workspace authoritative, STRING as observed (user; clarification c)
- 2026-12-14 Caremark `Synthetic_NDC` → `commercial_coverage_fact.synthetic_ndc` (user confirmed; clarification b)
- 2026-12-14 Join key per sheet = gold key: claims `Aggregate_ID`, rebate `Settlement_ID`, Rx `Record_ID`, coverage `Coverage_Record_ID` (user chose recommendation; recorded in data.md#offline-added-columns)
- 2026-12-14 Exit code 2 stays build `EXIT_QA` (AC 2). DBX-01 warehouse start-up moves 2 → 4 (DBX-01 D-03 superseded; user chose recommendation)
