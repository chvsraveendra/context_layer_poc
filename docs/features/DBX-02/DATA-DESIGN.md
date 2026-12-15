# DBX-02 — Data Design

State & data management. Each concern is specified or marked `N/A — <reason>`.

## 1. Data model

```mermaid
flowchart LR
  WB[workbook sheets] -->|build.project + dedup| G[gold rows x12]
  WB -->|offline_columns.json, join by gold key| O[10 offline STRING values]
  G --> L[load.py plan per table]
  O --> L
  L -->|TRUNCATE, INSERT x batches| D[(pharma.commercial 12 Delta tables)]
  D -->|COUNT per table| R[reconciliation]
```

### offline_columns.json (config file, DBX-02-owned)

`{"version": 1, "columns": [ {sheet, source_column, table, column, type, join_key}, ... ]}`; 10 entries, type always `STRING`.

| Sheet | Join key (workbook) | Gold key column | Source column -> target (table.column) |
|---|---|---|---|
| Optum Claims Sample | Aggregate_ID | aggregate_id | Synthetic_NDC, Paid_Rate, Allowed_Amount_USD, Patient_OOP_USD -> `commercial_claims_fact` synthetic_ndc, paid_rate, allowed_amount_usd, patient_oop_usd |
| ESI Ascent Sample | Settlement_ID | settlement_id | Brand_Name -> `commercial_rebate_fact.brand_name` |
| IQVIA Rx Sample | Record_ID | record_id | Brand_Name -> `commercial_rx_fact.brand_name` |
| Caremark Sample | Coverage_Record_ID | coverage_record_id | Synthetic_NDC, PA_Required, Utilization_Units, Illustrative_Rebate_USD -> `commercial_coverage_fact` synthetic_ndc, pa_required, utilization_units, illustrative_rebate_usd |

### Gold tables (Delta, 12)

Owned by DBX-01 (`gold_types.GOLD_TYPES`, `gold-delta-schema`). DBX-02 writes rows only. Per table the INSERT column list is `GOLD_TYPES[table]` columns, then that table's offline targets. Types: BIGINT and DOUBLE per the map; offline columns STRING (workspace authority). Class: synthetic, no PII; the `qa.PATIENT_COLUMNS` guard (Q08) runs in the gate and no patient column is written.

## 2. Migrations

N/A for DDL — the load never creates, alters or drops. Fresh catalog/schema override: DBX-01 deploy creates the 12 tables without the 10 offline columns; a human adds them (`ALTER TABLE ... ADD COLUMNS (...)` statements are documented in README, not run by the load). The DESCRIBE pre-check blocks the load until they exist. Backout: human `TRUNCATE TABLE` on the 12 tables.

## 3. Ownership & tenancy

N/A — single-tenant synthetic data; access is governed by Unity Catalog grants outside this story (grants are out of scope).

## 4. Data classification & retention

Synthetic only; no PII; no retention policy (tables are fully rewritten each run). Credentials: profile name only, never logged (AC 7, `security-baseline`).

## 5. Consistency & concurrency

- Per table: TRUNCATE then INSERT batches; not atomic (ADR-0005). A failure after TRUNCATE leaves that table empty or partial until a rerun succeeds.
- No cross-table transaction. Dimensions load before facts.
- Idempotency: full refresh. Same input gives the same content and counts (TC-06).
- Concurrent loads are not serialised. Limit: one operator at a time; add a lock only if a scheduler is introduced.
- Reconciliation: after each table, `COUNT(*)` against `len(rows)`. Any difference marks MISMATCH; run exits 3 after all tables are reported.

## 6. Caching

N/A — no cache; the plan is built in memory per run.

## 7. Ephemeral / session state

In-memory per-run plan only: per-table row tuples and the join-key index per offline sheet (about 542 rows). Nothing persisted by the load itself.

## 8. Query-path & access-path performance

- 48 statements per run on the real data: 12 DESCRIBE, 12 TRUNCATE, 12 INSERT (all tables at most 100 rows), 12 COUNT. Extra INSERTs only when a table exceeds 500 rows (`ceil(rows/500)`). No per-row statement, no N+1.
- Offline attach is a dict lookup per row.
- Budget and upgrade path: D-07.

## 9. Contract (API / interface)

- Contract: gold-delta-schema → docs/requirements/data.md#gold-delta-schema (consumer; produced by DBX-01).
- Contract: offline-added-columns → docs/requirements/data.md#offline-added-columns (consumer; DBX-02 owns the mapping file that implements it).
- CLI (feature-internal): `context-layer-load [--workbook PATH] [--profile P] [--warehouse-id ID] [--catalog C] [--schema S] [--startup-timeout N] [--statement-timeout N] [--config DIR]`; also `python -m context_layer.commercial.load`. Flag > env (`DATABRICKS_CONFIG_PROFILE`, `CONTEXT_LAYER_WAREHOUSE_ID`, `CONTEXT_LAYER_CATALOG`, `CONTEXT_LAYER_SCHEMA`, `CONTEXT_LAYER_STARTUP_TIMEOUT_S`, `CONTEXT_LAYER_STATEMENT_TIMEOUT_S`) > default. No new env var.
- Exit codes: 0 ok; 1 config, ontology error, duplicate join key, missing target column; 2 QA failure (build `EXIT_QA`); 3 statement failure or reconciliation mismatch; 4 warehouse start-up failure.
- Log lines (stderr): per table `table=<t> rows_loaded=<n> delta=<n> projection=<n> reconciliation=OK|MISMATCH`; one `warehouse running startup_ms=<n>`; unmapped workbook columns by `<sheet>.<column>`; one final summary. Profile name only; no host, token or SDK error text.
- Warehouse seam: `load.LoadWarehouse` = `deploy.Warehouse` plus `query(sql, timeout_s) -> list[list[str | None]]` (D-05).

## 10. Async & messaging

N/A — synchronous batch CLI; no messages or jobs.
