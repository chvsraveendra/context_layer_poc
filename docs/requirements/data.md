# docs/requirements/data.md

### gold-delta-schema
```yaml
produced_by: DBX-01
consumed_by: [DBX-02]
shape:   # filled by DBX-01 PLAN; pinned to build.project() by tests/commercial/test_gold_types.py and to this text by test_gold_schema_contract.py
  location: "<catalog>.<schema>.<gold_table>"   # defaults pharma.commercial; --catalog/--schema flags, else CONTEXT_LAYER_CATALOG/CONTEXT_LAYER_SCHEMA env, else default
  tables: "one managed Delta table per ontology entity with non-null gold_table (12: 7 dims, 5 facts); none for AllFacts; created empty (0 rows) by CREATE TABLE IF NOT EXISTS ... USING DELTA"
  columns: "same names and order as build.project(entity) output; facts end with source_sheet; every column nullable, no keys or constraints"
  type_rules: "BIGINT: nrx_est, trx_est, eligible_units, submitted_claims, paid_claims, rejected_claims, formulary_tier, utilization_units. DOUBLE: rebate_per_unit_usd, rebate_amount_usd. STRING: every other column, including report_month (text 'YYYY-MM' as in source) and source_sheet. No DATE, no DECIMAL (rebate DECIMAL review deferred to DBX-02 QA)."
  types:   # authoritative; table: column TYPE, in column order
    commercial_product: "product_id STRING, brand_id STRING, brand_name STRING, therapeutic_area STRING, synthetic_ndc STRING"
    commercial_territory: "territory_id STRING, territory_name STRING, market_id STRING"
    commercial_plan: "plan_id STRING, plan_name STRING, market_id STRING"
    commercial_formulary: "formulary_id STRING"
    commercial_pbm_contract: "synthetic_contract_id STRING"
    commercial_hcp: "synthetic_hcp_id STRING"
    commercial_reporting_period: "report_month STRING"
    commercial_rx_fact: "record_id STRING, product_id STRING, territory_id STRING, synthetic_hcp_id STRING, report_month STRING, channel_scope STRING, metric_basis STRING, feed_archetype STRING, nrx_est BIGINT, trx_est BIGINT, source_sheet STRING"
    commercial_rebate_fact: "settlement_id STRING, synthetic_contract_id STRING, plan_id STRING, product_id STRING, report_month STRING, rebate_type STRING, settlement_status STRING, feed_archetype STRING, eligible_units BIGINT, rebate_per_unit_usd DOUBLE, rebate_amount_usd DOUBLE, source_sheet STRING"
    commercial_claims_fact: "aggregate_id STRING, plan_id STRING, product_id STRING, report_month STRING, privacy_grain STRING, feed_archetype STRING, submitted_claims BIGINT, paid_claims BIGINT, rejected_claims BIGINT, source_sheet STRING"
    commercial_coverage_fact: "coverage_record_id STRING, plan_id STRING, formulary_id STRING, product_id STRING, report_month STRING, coverage_status STRING, reporting_grain STRING, feed_archetype STRING, formulary_tier BIGINT, source_sheet STRING"
    commercial_utilization_fact: "coverage_record_id STRING, plan_id STRING, product_id STRING, report_month STRING, utilization_units BIGINT, source_sheet STRING"
  loading_note: "report_month is STRING: DBX-02 loads it as text. Rebate measures are DOUBLE: int values in the source cast losslessly."
```
