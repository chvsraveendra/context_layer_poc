# databricks Commercial domain: ontology

<!-- Team-owned spec. Source of truth: data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx. -->
<!-- All records are SYNTHETIC (workbook sheet `START HERE`). Ontology config lives in ontology/commercial/. -->

## Entities

| class | gold table | key | source fields | source |
|---|---|---|---|---|
| Product | `commercial_product` | `Product_ID` (PRD001–PRD005; brands Cardiovex, Glycora, Immunara, Neurovia, Respira) | Brand_ID, Brand_Name, Therapeutic_Area, Synthetic_NDC | Product Master |
| Territory | `commercial_territory` | `Territory_ID` (T001–T004) | Territory_Name, Market_ID | Territory Master |
| Plan | `commercial_plan` | `Plan_ID` (PL001–PL004) | Plan_Name, Market_ID | Plan Master |
| Formulary | `commercial_formulary` | `Formulary_ID` (FORM001–FORM004, one per plan) | Plan_ID | Caremark Sample |
| PBMContract | `commercial_pbm_contract` | `Synthetic_Contract_ID` (CTR001…) | Plan_ID | ESI Ascent Sample |
| HCP | `commercial_hcp` | `Synthetic_HCP_ID` (SYNHCP001…, 28 distinct in IQVIA sample) | none (demo identity) | IQVIA Rx Sample |
| ReportingPeriod | `commercial_reporting_period` | `Report_Month` (2026-01 … 2026-05 observed) | — | all feeds |

- [project-specific] Plan, Product and Territory are conformed across feeds (Source Mapping `ALL` rows).
- [project-specific] PBM, Plan, Formulary are separate entities (R12). Do not collapse them.
- [project-specific] HCP ID is not an NPI (START HERE; R02). Never join to external HCP data.

## Facts

| class | gold table | grain | measures | source |
|---|---|---|---|---|
| PrescriptionEstimate | `commercial_rx_fact` | HCP × Product × Territory × Month | NRx_Est, TRx_Est | IQVIA Rx Sample |
| RebateSettlement | `commercial_rebate_fact` | PBMContract × Plan × Product × Month | Eligible_Units, Rebate_Amount (USD) | ESI Ascent Sample |
| ClaimsAggregate | `commercial_claims_fact` | Plan × Product × Month | Submitted/Paid/Rejected claims | Optum Claims Sample |
| FormularyCoverage | `commercial_coverage_fact` | Plan × Formulary × Product × Month | Formulary_Tier, Coverage_Status, PA_Required | Caremark Sample |
| UtilizationAgg | `commercial_utilization_fact` | Plan × Product × Month | Utilization_Units | Caremark Sample |

- [project-specific] Each fact keeps `source_family`, `feed_archetype`, `measure_basis` (R08). Grain conflicts: see Open items.
- [project-specific] Facts are never joined to each other directly (R10). Aggregate each to Plan × Product × Month, then join via conformed dims.

## Triples (workbook sheet `Ontology Triples`)

- PrescriptionEstimate —measuresProduct→ Product; —attributedToSyntheticHCP→ HCP; —inTerritory→ Territory
- RebateSettlement —referencesProduct→ Product; —underContract→ PBMContract; —forPlan→ Plan
- ClaimsAggregate —forPlan→ Plan; —measuresProduct→ Product
- FormularyCoverage —coversProduct→ Product; —forPlan→ Plan; —inFormulary→ Formulary
- AllFacts —reportedForMonth→ ReportingPeriod

## Open items (fix before gold build)

- [project-specific] Validator (`ontology.validate`) reports 9 data columns with no entity: IQVIA/ESI `Brand_Name`, Optum/Caremark `Synthetic_NDC` (redundant with Product Master); Optum `Paid_Rate` (derivable); Optum `Allowed_Amount_USD`, `Patient_OOP_USD`, Caremark `Illustrative_Rebate_USD`, `PA_Required` (no workbook target). Keep these in silver; exclude from gold until mapped.
- [project-specific] Caremark rebate has no mapping and must not be summed with ESI rebate (Summary Dashboard note).
- [project-specific] `UtilizationUnits` is mapped in Source Mapping but has no triple. Add one or drop the class.
- [project-specific] Source Mapping calls the class `Contract`; triples call it `PBMContract`. Use `PBMContract`.
- [project-specific] Caremark grain conflicts: Source Overview says plan-formulary-product-month; `Reporting_Grain` column says `Synthetic plan-month`. Confirm before building `commercial_coverage_fact`.
- [project-specific] Months observed: Jan–May 2026. START HERE says Jan–Jun. Treat as Jan–May until the workbook is corrected.
- [project-specific] Sample IDs (NDC, HCP, contract) are fictional. Production needs licensed reference data (R11).
