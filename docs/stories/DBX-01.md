# Story: DBX-01 — Deploy UC catalog, schema and Delta tables from ontology

**Epic**: DBX
**Status**: Validated
**Priority**: P1
**Owner**: —
**Updated**: 2026-12-14

## User story

As a Data Engineer, I want a Python entry point that creates the Unity Catalog catalog, schema and empty managed Delta tables from the commercial ontology so that the gold layer exists in Databricks (with zero data) and can be loaded later by DBX-02.

## Acceptance criteria

1. Given no CLI flag or env var, when deploy runs against a SQL warehouse, then `CREATE CATALOG IF NOT EXISTS pharma` and `CREATE SCHEMA IF NOT EXISTS pharma.commercial` are executed.
2. Given a CLI flag (`--catalog`, `--schema`) or env var (`CONTEXT_LAYER_CATALOG`, `CONTEXT_LAYER_SCHEMA`), when deploy runs, then the target is `<catalog>.<schema>` from the override, with flag taking precedence over env var and env var over the default.
3. Given `ontology/commercial/entities.json`, when deploy runs, then exactly one `CREATE TABLE IF NOT EXISTS <catalog>.<schema>.<gold_table> ... USING DELTA` is issued per entity with a non-null `gold_table` (12: 7 dims, 5 facts), and none for `AllFacts`.
4. Given the ontology config, when the table list is built, then it is derived from `entities.json` at run time, not hardcoded; adding an entity with a `gold_table` yields one more table without code change.
5. Given an entity, when its DDL is generated, then column names and order equal `build.project(entity)` output (lowercase dim columns, fact measures, facts additionally `source_sheet`), obtained by reusing `project()` rather than reimplementing it.
6. Given a successful deploy, when the tables are queried, then each of the 12 tables exists as a managed Delta table with 0 rows.
7. Given deploy has already run, when it runs again, then it exits 0 with no error, no table is dropped or altered, and existing rows are untouched.
8. Given missing Databricks auth/warehouse settings, when deploy runs, then it exits non-zero with a message naming the missing env var or profile, and no SQL is sent.
9. Given a statement failure or timeout, when deploy runs, then transient errors are retried with exponential backoff and jitter up to the attempt limit, then the run exits non-zero naming the failing statement.
10. Given any run, when output and logs are inspected, then no credential value appears (auth is referenced by env var or profile name only).

## Non-functional requirements

- Performance: full deploy (1 catalog, 1 schema, 12 tables) completes in under 120 s against a running warehouse — assumption (see Decision log).
- Reliability: per-statement timeout 60 s; max 3 attempts with exponential backoff and jitter — assumption (see Decision log).
- Security: no literal credentials in code, config, or logs; auth via env/profile name only (per RTM contract decisions); no grants issued.
- Accessibility: N/A — CLI entry point, no UI.
- Observability: one log line per statement (target object, outcome, duration ms) and a final summary of tables created/already-existing/failed.

## Dependencies

- Upstream: none.
- Downstream: DBX-02 (consumes contract `gold-delta-schema`, produced here; see `docs/requirements/data.md` `### gold-delta-schema`). Contract fixed here: location `<catalog>.<schema>.<gold_table>` (default `pharma.commercial`); 12 managed Delta tables; columns per `build.project()`; column types per the Decision log mapping.

## Test mapping

- E2E: NA — requires a live warehouse.
- Unit: new deploy module in `src/context_layer/commercial/` (table-list derivation, DDL generation, target resolution, retry/timeout, no-credential logging) with a fake SQL executor; reuses `build.project()`.
- Manual: run deploy twice against a real SQL warehouse and confirm 12 empty tables, then rerun with no change.

## Clarifications

## Decision log

- 2026-12-14 Catalog/schema: `pharma.commercial`, overridable by CLI flag or env var (per user-resolved decision / RTM Decisions block)
- 2026-12-14 Deploy mechanism: Python entry point sending Databricks SQL to a SQL warehouse; not a job or notebook (per user-resolved decision)
- 2026-12-14 Idempotence: `CREATE ... IF NOT EXISTS`, no data; full-refresh is DBX-02's concern (per user-resolved decision)
- 2026-12-14 Table set: 12 entities with gold_table from `ontology/commercial/entities.json`; AllFacts excluded (per RTM Decisions block)
- 2026-12-14 Column shapes: reuse `build.project()` (per RTM Decisions block / contract)
- 2026-12-14 Retry and timeout existence: bounded retries with backoff, explicit timeouts (per RTM Decisions block and performance-baseline)
- 2026-12-14 Flag/env names: `--catalog`, `--schema`, `CONTEXT_LAYER_CATALOG`, `CONTEXT_LAYER_SCHEMA` — assumption, source named the override mechanism but not the names
- 2026-12-14 Override precedence: flag > env var > default — assumption, standard CLI convention
- 2026-12-14 Column type mapping: int -> BIGINT, float -> DOUBLE, date -> DATE, everything else -> STRING, inferred from workbook value types — assumption, contract left types to DBX-01; DECIMAL for rebates deferred to DBX-02 QA (cent precision) review
- 2026-12-14 Retry/timeout values: 3 attempts, 60 s per-statement timeout — assumption, source gave no numbers
- 2026-12-14 Deploy duration budget: under 120 s — assumption, source gave no budget; 14 DDL statements at 60 s ceiling each is a loose bound for a warm warehouse
- 2026-12-14 Failure exit: non-zero exit on missing auth or exhausted retries — assumption, mirrors build's non-zero exit-code convention
- 2026-12-14 Env/CLI settings for warehouse and auth: names left to implementation, by name only (per RTM Decisions block)
