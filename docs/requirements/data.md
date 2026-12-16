# docs/requirements/data.md

### gold-delta-schema
```yaml
produced_by: DBX-01
consumed_by: [DBX-02, CDM-01, CDM-02]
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

### offline-added-columns
```yaml
produced_by: manual, added to pharma.commercial in Databricks outside DBX-01 (not in gold_types.py or the ontology)
consumed_by: [DBX-02, CDM-01]
verified: discover-schema on profile lifesciences, 2026-12-14
types_authority: workspace (user-confirmed 2026-12-14); contract BIGINT/DOUBLE applies to DBX-01 columns only
mapping_home: ontology/commercial/offline_columns.json (DBX-02-owned; not in build.project() or gold_types.py)
join_keys:   # workbook sheet: key column used to attach offline values to gold rows
  Optum Claims Sample: "Aggregate_ID"
  ESI Ascent Sample: "Settlement_ID"
  IQVIA Rx Sample: "Record_ID"
  Caremark Sample: "Coverage_Record_ID"
columns:   # table: column TYPE; all STRING as observed
  commercial_claims_fact: "synthetic_ndc STRING, paid_rate STRING, allowed_amount_usd STRING, patient_oop_usd STRING"
  commercial_rebate_fact: "brand_name STRING"
  commercial_rx_fact: "brand_name STRING"
  commercial_coverage_fact: "synthetic_ndc STRING, pa_required STRING, utilization_units STRING, illustrative_rebate_usd STRING"
source_mapping:   # workbook sheet: Source_Column -> target column
  Optum Claims Sample: "Synthetic_NDC -> synthetic_ndc, Paid_Rate -> paid_rate, Allowed_Amount_USD -> allowed_amount_usd, Patient_OOP_USD -> patient_oop_usd"
  ESI Ascent Sample: "Brand_Name -> brand_name"
  IQVIA Rx Sample: "Brand_Name -> brand_name"
  Caremark Sample: "Synthetic_NDC -> synthetic_ndc, PA_Required -> pa_required, Illustrative_Rebate_USD -> illustrative_rebate_usd, Utilization_Units -> utilization_units"
unmapped_in_workspace: none   # every workbook data column has a target column in a gold table
note: "synthetic_ndc is on commercial_product, commercial_claims_fact and commercial_coverage_fact. DBX-02 must load the claims columns, brand_name on the rebate and Rx facts, and the coverage columns."
```

### commercial-domain
```yaml
produced_by: CDM-02
consumed_by: [CDM-03]
shape:
  domain: "Commercial"
  tag: "UC tag domain=Commercial on schema pharma.commercial and each of the 12 gold tables (13 objects); not a catalog, not a Genie space"
  definition_file: "domains/commercial.json"   # equals domain.DEFINITION_PATH; outside ontology/commercial/ (CDM-02 AC 9)
  definition_fields: "name (Commercial), description, owner (Oleg Zabolotsky; governance metadata only), member_tables (exactly deploy.table_names(ontology), 12 names)"
  command: "context-layer-domain; exit 0 ok, 1 config, 3 statement/denied/conflict/read-back, 4 warehouse start-up"
  idempotent: "rerun leaves tags identical; rerun after DROP or CREATE OR REPLACE of a gold table"
  page_registration: "business pages register to the domain by domain name (CDM-03)"
```

### business-page
```yaml
produced_by: CDM-03
consumed_by: [CDM-04]
shape:
  identity: "one versioned page file per Integration Rules row, page_id = rule id (R01-R12); 12 pages, not grouped by area"
  directory: "business-pages/commercial/<page_id>.json (ADR-0007)"
  schema_version: 1
  fields: "schema_version (int, 1), page_id (str), rule_id (str, equals page_id), area (str), rule (str), rationale (str), applies_to (list, [] at generation), domain (str, from the domain definition), status (str, draft at generation), certification (object: reviewer, date, decision, reason; all null at generation)"
  serialization: "sorted keys, indent 2, non-ASCII kept, one trailing LF; written atomically (temp file then replace)"
  skip_rules: "an existing page is never overwritten when certification-present (any of certification reviewer, date, decision or reason non-null) or status:<value> (status is not draft); both reported as skipped with that reason. An existing draft with empty certification is rewritten, or reported unchanged when bytes match"
  status: "draft | certified (certified -> draft on edit; rejection returns to draft with reason)"
  written_by: "CDM-03 writes status=draft only; only CDM-04 (human-invoked CLI) may set certified; no agent may"
  certification_record: "reviewer, date, decision written to the page file itself"
```
