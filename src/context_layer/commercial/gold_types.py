"""Committed Delta column types for the gold tables (ADR-0004, DBX-01 D-02).

Ordered `{table: {column: type}}`; deploy generates DDL from it and never reads the workbook.
Pinned to `build.project()` by tests/commercial/test_gold_types.py and to
docs/requirements/data.md#gold-delta-schema by test_gold_schema_contract.py.
Regenerate (and republish the contract text) when ontology columns change.
"""

from __future__ import annotations

GOLD_TYPES: dict[str, dict[str, str]] = {
    "commercial_product": {
        "product_id": "STRING",
        "brand_id": "STRING",
        "brand_name": "STRING",
        "therapeutic_area": "STRING",
        "synthetic_ndc": "STRING",
    },
    "commercial_territory": {
        "territory_id": "STRING",
        "territory_name": "STRING",
        "market_id": "STRING",
    },
    "commercial_plan": {
        "plan_id": "STRING",
        "plan_name": "STRING",
        "market_id": "STRING",
    },
    "commercial_formulary": {
        "formulary_id": "STRING",
    },
    "commercial_pbm_contract": {
        "synthetic_contract_id": "STRING",
    },
    "commercial_hcp": {
        "synthetic_hcp_id": "STRING",
    },
    "commercial_reporting_period": {
        "report_month": "STRING",
    },
    "commercial_rx_fact": {
        "record_id": "STRING",
        "product_id": "STRING",
        "territory_id": "STRING",
        "synthetic_hcp_id": "STRING",
        "report_month": "STRING",
        "channel_scope": "STRING",
        "metric_basis": "STRING",
        "feed_archetype": "STRING",
        "nrx_est": "BIGINT",
        "trx_est": "BIGINT",
        "source_sheet": "STRING",
    },
    "commercial_rebate_fact": {
        "settlement_id": "STRING",
        "synthetic_contract_id": "STRING",
        "plan_id": "STRING",
        "product_id": "STRING",
        "report_month": "STRING",
        "rebate_type": "STRING",
        "settlement_status": "STRING",
        "feed_archetype": "STRING",
        "eligible_units": "BIGINT",
        "rebate_per_unit_usd": "DOUBLE",
        "rebate_amount_usd": "DOUBLE",
        "source_sheet": "STRING",
    },
    "commercial_claims_fact": {
        "aggregate_id": "STRING",
        "plan_id": "STRING",
        "product_id": "STRING",
        "report_month": "STRING",
        "privacy_grain": "STRING",
        "feed_archetype": "STRING",
        "submitted_claims": "BIGINT",
        "paid_claims": "BIGINT",
        "rejected_claims": "BIGINT",
        "source_sheet": "STRING",
    },
    "commercial_coverage_fact": {
        "coverage_record_id": "STRING",
        "plan_id": "STRING",
        "formulary_id": "STRING",
        "product_id": "STRING",
        "report_month": "STRING",
        "coverage_status": "STRING",
        "reporting_grain": "STRING",
        "feed_archetype": "STRING",
        "formulary_tier": "BIGINT",
        "source_sheet": "STRING",
    },
    "commercial_utilization_fact": {
        "coverage_record_id": "STRING",
        "plan_id": "STRING",
        "product_id": "STRING",
        "report_month": "STRING",
        "utilization_units": "BIGINT",
        "source_sheet": "STRING",
    },
}
