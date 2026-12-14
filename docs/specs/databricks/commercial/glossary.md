# databricks Commercial domain: glossary

<!-- Team-owned spec. Definitions from workbook sheets `Data Dictionary` and `Source Overview`. -->
<!-- Every term is synthetic-data context. Genie synonyms and comments are generated from this page. -->

| term | definition | measure basis / caution |
|---|---|---|
| Brand | Product line sold under a brand name (e.g., Cardiovex, Glycora, Immunara) | Product Master |
| Product_ID | Conformed synthetic product key | Real product needs NDC crosswalk (R02, R11) |
| Synthetic_NDC | Fictional NDC-like code | Not a valid NDC |
| Territory | Sales territory (e.g., Northeast, Southeast, Midwest) | historical assignment needed in production |
| Market_ID | Market code (US) | Product/territory/plan attribute |
| Plan | Payer plan (e.g., Commercial PPO, Commercial HMO, Medicare Part D) | separate from PBM and formulary (R12) |
| PBM | Pharmacy benefit manager contracting with manufacturers | ESI/Ascent rebate settlements |
| PBMContract | Synthetic contract between a PBM and a manufacturer | not proof of a real agreement |
| Formulary | List of covered drugs for a plan | Caremark `Formulary_ID` |
| Formulary_Tier | Cost-sharing tier 1–4 | plan-specific; not universal (R06) |
| Coverage_Status | Covered / Excluded for a plan, formulary, product, period | coverage ≠ dispensing |
| PA_Required | Prior authorization required (Yes/No) | plan-specific |
| HCP | Healthcare provider; here a synthetic ID | not an NPI; do not map to vendor NPI |
| NRx_Est | Estimated new prescriptions | estimate; source-dependent; not paid claims |
| TRx_Est | Estimated total prescriptions | estimate; not paid claims; not Optum paid claims |
| Metric_Basis | Basis of the Rx estimate (`Estimated`) | carry into gold |
| Channel_Scope | Channel covered by the Rx estimate (e.g., Retail/Mail projected) | must match when comparing |
| Eligible_Units | Units eligible for a rebate in a settlement | settlement basis; not prescriptions (R01) |
| Rebate_Per_Unit_USD | Illustrative rebate per eligible unit | fictional |
| Illustrative_Rebate_USD | Eligible_Units × Rebate_Per_Unit_USD | invented economics; never infer negotiated terms (R05) |
| Rebate_Type | Performance or Formulary rebate | ESI sample values |
| Settlement_Status | Settlement state (`Synthetic settlement`) | — |
| Submitted_Claims | Claims submitted in the period | Optum aggregate; no patient level |
| Paid_Claims | Claims paid | not TRx (R04) |
| Rejected_Claims | Claims rejected | denominator must be stated |
| Paid_Rate | Paid_Claims ÷ Submitted_Claims, 0–1 | simplified (Q03) |
| Allowed_Amount_USD | Allowed amount on claims | unmapped (see ontology open items) |
| Patient_OOP_USD | Patient out-of-pocket amount | aggregate; not patient level |
| Utilization_Units | Plan-product utilization units | not Rx or sales units |
| Reporting_Month | Calendar month of a feed record (`Report_Month`) | align lag and period before comparing (R03) |
| Feed_Archetype | Which vendor pattern a record imitates | synthetic label; not vendor truth |
| Privacy_Grain | Aggregation level for privacy (`Aggregated synthetic`) | no patient records (R07) |
| Ontology class | Named entity in ontology/commercial/ (see ontology.md) | — |
