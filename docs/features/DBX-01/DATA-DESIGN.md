# DBX-01 — Data Design

State & data management. Each concern is specified or marked `N/A — <reason>`.

## 1. Data model
Store: Unity Catalog managed Delta tables, created empty in `<catalog>.<schema>` (default `pharma.commercial`). 12 tables: 7 dims, 5 facts. Columns, order and types are the authoritative list in `docs/requirements/data.md#gold-delta-schema` (`types`), mirrored by `gold_types.py`.

| Rule | Value |
|---|---|
| Column order | `build.project()` output; facts end with `source_sheet` |
| BIGINT | `nrx_est, trx_est, eligible_units, submitted_claims, paid_claims, rejected_claims, formulary_tier, utilization_units` |
| DOUBLE | `rebate_per_unit_usd, rebate_amount_usd` |
| STRING | all others incl. `report_month`, `source_sheet` |
| Keys / constraints | none (nullable columns; grain keys are an ontology concern, not enforced in Delta) |
| Class | none are PII; `synthetic_hcp_id` is synthetic and not an NPI |

## 2. Migrations
Forward-only, additive: `CREATE ... IF NOT EXISTS`. No ALTER, no DROP, no backfill (no data). Zero-downtime N/A (new, empty objects). Backout: a human runs `DROP TABLE` per table.

## 3. Ownership & tenancy
Tables are owned by the profile principal that creates them. No grants issued (story scope); access is Unity Catalog grants, managed outside this story. Single tenant, no per-row scoping.

## 4. Data classification & retention
Synthetic data only; no PII. Tables hold 0 rows after this story. Retention/deletion: N/A until DBX-02 loads data.

## 5. Consistency & concurrency
Each statement is one atomic UC operation. `IF NOT EXISTS` makes every statement idempotent and safe to retry. Run order is fixed: catalog, schema, tables (fail-stop). Concurrent deploys are harmless (IF NOT EXISTS); only the created/existing counts can be off (D-07).

## 6. Caching
N/A — no cache.

## 7. Ephemeral / session state
N/A — CLI process holds settings and counters in memory for one run; no session.

## 8. Query-path & access-path performance
14 DDL statements plus 1 paginated `tables.list`; no per-table reads (no N+1). Budget: under 120 s on a RUNNING warehouse; cold start bounded separately (D-04).

## 9. Contract (API / interface)
Contract: gold-delta-schema → docs/requirements/data.md#gold-delta-schema

Consumed external API (consumer): Databricks SDK `warehouses.get/start`, `statement_execution.*`, `tables.list` (ADR-0003). Feature-internal CLI: `context-layer-deploy` flags/env/exit codes per D-03; documented in README (T-09).

## 10. Async & messaging
N/A — synchronous CLI; no queues. Warehouse start-up is a polled wait inside the run.
