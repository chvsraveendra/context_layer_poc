# databricks Commercial domain: business rules

<!-- Team-owned spec. Source: workbook sheets `Integration Rules` (R01–R12) and `QA Checks` (Q01–Q08). -->
<!-- Seeded into ontology/commercial/rules.yaml and qa_checks.yaml. The workbook stays the source. -->

## Integration rules

| id | rule | enforced in |
|---|---|---|
| R01 | No sum or equivalence across NRx/TRx, paid claims, utilization units, eligible rebate units | gold metric views: one measure family per view; no cross-family metric |
| R02 | Explicit source-to-master crosswalks for Product_ID, NDC, Plan_ID, HCP | silver conform step; unmatched key fails the update |
| R03 | Align reporting month, lag, period and effective date before comparison | `commercial_reporting_period` dim; silver |
| R04 | Paid + Rejected = Submitted (simplified sample; real feeds have reversals/pending) | silver QA (Q02) |
| R05 | Rebate = eligible units × rebate per unit (synthetic); real contracts have exclusions, true-ups | silver QA (Q04); no gold claim of negotiated terms |
| R06 | Coverage status and tier are plan/formulary/product/period specific | `commercial_coverage_fact` keys; Genie instruction |
| R07 | No real patient records or NPI values | ingest allow-list; QA Q08 |
| R08 | Retain source family, feed type, extract date, grain, methodology | fact columns `source_family`, `feed_archetype`, `measure_basis`, `extract_date` |
| R09 | Promotion–Rx correlation is not promotional impact | Genie instruction; metric view comment |
| R10 | Do not join facts directly at different grains; join via conformed dims after aggregating | gold metric views; reviewed in `/arh-review` |
| R11 | NDC-like IDs are fictional; not valid crosswalks | `Synthetic_NDC` column comment |
| R12 | PBM, payer, plan, formulary are separate entities | ontology entities; no merged dim |

## QA checks

| id | dataset | test | action on failure |
|---|---|---|---|
| Q01 | IQVIA Rx | TRx_Est ≥ NRx_Est | fail update (expectation) |
| Q02 | Optum | Paid + Rejected = Submitted | fail update |
| Q03 | Optum | 0 ≤ Paid_Rate ≤ 1 | fail update |
| Q04 | ESI | Rebate = Eligible_Units × Rebate_Per_Unit, compared at cent precision | fail update |
| Q05 | all feeds | Product_ID in Product Master | quarantine row, fail update |
| Q06 | ESI, Optum, Caremark | Plan_ID in Plan Master | quarantine row, fail update |
| Q07 | Caremark | Formulary_Tier ∈ {1,2,3,4} | fail update |
| Q08 | all feeds | no patient-identifier columns | fail update |

- [project-specific] Verified against the workbook by `qa.run_all` (run at every build): all eight pass on the synthetic data (100 IQVIA, 80 ESI, 100 Optum, 100 Caremark). The workbook's "Pass by construction" label is not evidence for real feeds; each feed needs its own QA run.
- [project-specific] "Quarantine" and "fail update" are proposals. Confirm the action with the team.

## Business questions to answer

Source: workbook sheet `Business Questions`.

| id | question | answer rule |
|---|---|---|
| 1 | Brands with highest estimated TRx by territory? | TRx_Est by product × territory; prescriber estimate only |
| 2 | Formulary coverage vs claim paid rate? | plan × product × month; no causal claim |
| 3 | Hypothetical rebates by product? | sum ESI illustrative rebate by product; fictional economics |
| 4 | Can rebate eligible units be used as TRx? | **No** (R01) |
| 5 | Which data maps to FormularyCoverage? | Caremark sample + triples |

## Guardrails for the context agent

- [project-specific] Always state the measure basis and grain in the answer.
- [project-specific] Refuse cross-family totals; say why (R01) and offer the per-family figures.
- [project-specific] Label every figure as synthetic and illustrative.
