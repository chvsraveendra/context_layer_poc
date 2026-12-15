# Story: CDM-01 — Apply Data Dictionary column definitions to pharma.commercial tables (plus flagged draft definitions for 4 dictionary-less dims)

**Epic**: CDM
**Status**: Validated
**Priority**: P1
**Owner**: —
**Updated**: 2026-12-15

## User story

As a Data engineer, I want the workbook Data Dictionary business definitions applied as column comments on the `pharma.commercial` gold tables, with draft definitions for the four dictionary-less dimension tables clearly flagged, so that Genie end users and stewards see governed column meanings and reviewers can find every unreviewed definition.

## Acceptance criteria

1. Given the `Data Dictionary` sheet of `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx` and the 12 tables of `gold-delta-schema`, when the apply runs, then each gold column that has a dictionary row for its source dataset has its Delta column comment set to that row's `Business Definition` text.
2. Given the columns in `offline-added-columns` (claims `synthetic_ndc`, `paid_rate`, `allowed_amount_usd`, `patient_oop_usd`; rebate and Rx `brand_name`; coverage `synthetic_ndc`, `pa_required`, `utilization_units`, `illustrative_rebate_usd`), when the apply runs, then each carries its dictionary definition on the table that holds it.
3. Given `commercial_formulary.formulary_id`, `commercial_pbm_contract.synthetic_contract_id`, `commercial_hcp.synthetic_hcp_id` and `commercial_reporting_period.report_month` have no dictionary row for their own table, when the apply runs, then each gets a drafted definition whose comment starts with `[DRAFT - needs review]`.
4. Given any comment applied from the dictionary, when the comments are read back, then none starts with `[DRAFT - needs review]`; the prefix appears only on drafted definitions.
5. Given a completed run, when it finishes, then the run report lists drafted definitions in a section separate from dictionary-sourced ones, with table, column and drafted text per entry.
6. Given a gold or offline column with neither a dictionary row nor a drafted definition (for example `source_sheet` before being drafted), when the apply runs, then it is named in the report and the run exits non-zero; nothing is silently skipped.
7. Given a dictionary row whose target column does not exist in the workspace table, when the apply runs, then it is named in the report and the run exits non-zero.
8. Given a successful run, when it is run a second time, then every comment equals the first run's and the table data and column types are unchanged.
9. Given no overrides, when the apply runs, then it targets `pharma.commercial`; given a CLI flag or env var for catalog/schema, then the override target is used.
10. Given the apply runs, when it connects, then it sends Databricks SQL to a SQL warehouse using credentials resolved by env var or profile name; no credential literal appears in code, config, or logs.
11. Given a definition containing a single quote or other SQL-special character, when it is applied, then the comment is stored verbatim without a SQL error or injection.
12. Given the commercial patient-identifier guard (`qa.py` `PATIENT_COLUMNS`), when the apply runs, then it creates no new column and writes only comments; a dictionary column that appears in `PATIENT_COLUMNS` is not applied and is named in the report.

## Non-functional requirements

- Performance: all comments applied in under 120 s — assumption (source gave no budget; per Decision log).
- Reliability: at most 3 attempts per statement with exponential backoff and jitter; 60 s timeout per statement — assumption (same bounds as DBX-02; per Decision log).
- Security: auth by env var or profile name only, never literals (per `.claude/rules` security baseline); synthetic data only; comments are metadata, no row data read or written.
- Accessibility: N/A — CLI entry point, no UI.
- Observability: one log line per table with columns commented, drafted and failed counts, plus the final report from AC 5.

## Dependencies

- Upstream: DBX-01 via contract `gold-delta-schema` (`docs/requirements/data.md`) — 12 managed Delta tables at `<catalog>.<schema>.<gold_table>`, column names and order per `types`. DBX-02 via contract `offline-added-columns` (`docs/requirements/data.md`) — workspace-only STRING columns on claims, rebate, Rx and coverage facts. Both buildable against a stubbed schema.
- Downstream: none.

## Test mapping

- E2E: NA — needs a live SQL warehouse; covered by Manual.
- Unit: new comment-apply entry point under `tests/commercial` with mocked SQL connector and a fixture dictionary (dictionary-to-column mapping, draft prefix, separate report, missing-column and unmapped-column exits, escaping, idempotency, target override, retry).
- Manual: run against the real workspace twice; confirm column comments via `DESCRIBE TABLE` and that the four draft comments carry the prefix.

## Clarifications

## Decision log

- 2026-12-15 Dictionary-less tables: formulary, pbm_contract, hcp, reporting_period get drafts prefixed `[DRAFT - needs review]`, listed separately in the run report (per RTM Decisions Q4, user answer)
- 2026-12-15 Target: `pharma.commercial` (per `gold-delta-schema` location default)
- 2026-12-15 Source: `Data Dictionary` sheet, columns `Dataset`, `Column`, `Business Definition` (per user request)
- 2026-12-15 Dataset-to-table mapping: IQVIA Rx Sample -> commercial_rx_fact; ESI Ascent Sample -> commercial_rebate_fact; Optum Claims Sample -> commercial_claims_fact; Caremark Sample -> commercial_coverage_fact and commercial_utilization_fact; Product/Territory/Plan Master -> commercial_product/territory/plan — assumption, source names no mapping; follows `offline-added-columns` source_mapping and column overlap
- 2026-12-15 Column match: dictionary `Column` lowercased equals gold column name (e.g. `Record_ID` -> `record_id`) — assumption, matches `gold-delta-schema` naming
- 2026-12-15 Comment mechanism: Delta column comment (`ALTER TABLE ... ALTER COLUMN ... COMMENT`) — assumption, RTM title says column definitions "COMMENTs on tables"; chosen as the least invasive metadata-only change
- 2026-12-15 Comment text: dictionary `Business Definition` verbatim, without `Caution` or `Data Provenance` — assumption, source does not say which fields compose a comment; many definitions merely echo the column name (e.g. "Record ID") and are applied as given
- 2026-12-15 Dictionary `Data Type` (DATE, DECIMAL, VARCHAR) is not applied: column types stay per contract and workspace (per `gold-delta-schema` type_rules and `offline-added-columns` types_authority)
- 2026-12-15 Utilization_Units and Report_Month definitions reused for both coverage and utilization facts — assumption, same Caremark dictionary row
- 2026-12-15 `source_sheet` (on the 5 facts) has no dictionary row (workbook lineage column added by DBX-01): treated as a drafted definition with the `[DRAFT - needs review]` prefix, listed with the draft set — assumption, beyond the four tables named in the RTM; flagged for human decision
- 2026-12-15 Unmapped or missing column: non-zero exit — assumption, source required nothing silent but gave no exit behaviour
- 2026-12-15 Entry point: Python script sending SQL to a SQL warehouse, mirroring DBX-02 — assumption, same stack and auth pattern
- 2026-12-15 Time budget 120 s; 3 attempts with backoff and jitter; 60 s statement timeout — assumption, reuse DBX-02 bounds (no source value)
- 2026-12-15 Patient-identifier guard: `patient_oop_usd` is a synthetic cost amount, not an identifier; `PATIENT_COLUMNS` columns are never commented — assumption, preserves the project guard
