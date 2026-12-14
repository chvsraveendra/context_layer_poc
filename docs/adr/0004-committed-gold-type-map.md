# ADR-0004: Gold Delta column types come from a committed map, frozen at first deploy

- Status: Accepted
- Date: 2026-12-14
- Deciders: project owner (via DBX-01 requirements Product Gate, C-1/C-2)

## Context

`CREATE TABLE IF NOT EXISTS` fixes column types the first time it runs; DBX-02 loads and the Genie layer build on them. Workbook value types are mixed (rebate measures are int/float) and `report_month` is text. Inferring types from the workbook at deploy time would make the DDL depend on data present on the deploying machine and let it drift silently.

## Decision

Column names, order and types are a committed explicit map, `src/context_layer/commercial/gold_types.py`, keyed by table then column. BIGINT: eight int measures; DOUBLE: `rebate_per_unit_usd`, `rebate_amount_usd`; STRING: all others including `report_month` and `source_sheet`; no DATE, no DECIMAL. The map is pinned to `build.project()` output by `test_gold_types.py` and to the published contract `docs/requirements/data.md#gold-delta-schema` by `test_gold_schema_contract.py`. A column missing from the map is a hard error. Deploy never alters existing tables, so a type change after first deploy is a deliberate human migration (drop empty tables, redeploy) and a new decision.

## Consequences

- Positive: deterministic DDL, no workbook at deploy time, DBX-02 builds on a published contract.
- Negative: any change to ontology columns requires editing the map, the contract text and re-running tests.
- Reversible? Medium before DBX-02 loads data (drop 12 empty tables, redeploy). After data load it is a table migration.
