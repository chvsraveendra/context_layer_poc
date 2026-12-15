# Feature: CDM-01 — Apply Data Dictionary column definitions to pharma.commercial tables

## Problem
The 12 gold tables in `pharma.commercial` plus 10 offline-added columns carry no column comments. Genie end users and stewards cannot see governed column meanings, and the workbook `Data Dictionary` sheet (60 rows, 7 datasets) is not reachable from the workspace. Five dimension-level and five lineage columns have no dictionary row at all, so unreviewed wording has nowhere to live.

## Outcome
- 74 columns (64 gold + 10 offline) on 12 tables carry a Delta column comment, verified by read-back from `information_schema.columns`.
- Dictionary-sourced comments equal the dictionary `Business Definition` verbatim.
- 9 drafted comments (4 dimension columns, `source_sheet` on 5 facts) start with `[DRAFT - needs review]`; no dictionary-sourced comment does.
- The run report lists drafted definitions in a section apart from dictionary-sourced ones.
- A second run leaves comments, data and column types unchanged.

## Constraints
- Metadata only: comments via `ALTER TABLE ... ALTER COLUMN ... COMMENT`. No new column, no type change, no row read or written.
- Synthetic data only. `qa.PATIENT_COLUMNS` columns are never commented.
- Credentials by env var or profile name only; no literal in code, config or logs.
- ADR-0005: `load.py` keeps TRUNCATE + INSERT only. ALTER statements live in a separate module.
- Upstream contracts `gold-delta-schema` (DBX-01) and `offline-added-columns` (DBX-02) in `docs/requirements/data.md`.
- Comments are lost on DROP or CREATE OR REPLACE; TRUNCATE keeps them.

## Solution sketch
A new CLI module, `src/context_layer/commercial/comments.py`, reads the `Data Dictionary` sheet, maps each dataset to its gold tables, builds a comment plan for 74 columns, runs a privilege pre-flight, applies comments through the existing `Warehouse` seam from `deploy.py`, reads comments back as the apply gate, and prints a report that separates dictionary-sourced from drafted entries. Draft texts live in `ontology/commercial/column_comments.json`; code adds the prefix.

## Addressing Research Conditions
- C-1: Integration — pre-flight privilege check before any ALTER; fail closed, nothing written. Document required grant in README. — Mitigation: CDM-01-FR-1 runs the check (SHOW GRANTS, or a no-op ALTER that re-sets one column's current comment) before the first ALTER. Failure exits `EXIT_STATEMENT` (3) with zero comments written. README documents the required grant (MODIFY or ownership on the target schema's tables).
- C-2: Performance — spike one ALTER round-trip and warehouse start-up; set budget from measurement; batch per table if multi-clause ALTER is supported. — Mitigation: CDM-01-FR-3 requires a spike before PLAN fixes the apply budget. The spike records (a) one ALTER round-trip, (b) warehouse cold start, (c) whether one `ALTER TABLE` accepts multiple `ALTER COLUMN ... COMMENT` clauses, (d) max comment length. If (c) holds, apply 12 statements (one per table); otherwise 74. The measured budget is logged as a Decision in `DECISIONS.md`.
- C-3: Domain — resolve the `source_sheet` marker. — Mitigation: resolved by user 2026-12-15; text fixed in CDM-01-FR-4 and recorded in Open questions.
- C-4: Domain — read back comments after apply. — Mitigation: CDM-01-FR-2 makes read-back from `information_schema.columns.comment` the apply gate; any mismatch exits non-zero.
- C-5: Domain — document rerun-after-rebuild. — Mitigation: CDM-01-FR-6 and the README requirement below state that apply must run after any DROP or CREATE OR REPLACE of a gold table; TRUNCATE (ADR-0005) does not require it.
- C-6: Security — import `qa.PATIENT_COLUMNS`; unit test a patient-named dictionary row. — Mitigation: CDM-01-FR-5 imports `PATIENT_COLUMNS` (no copy) and a unit test feeds a dictionary row named `patient_id`, asserting it is skipped, reported, and no ALTER is issued for it.
- C-7: Draft prefix (research risk 4 / AC 4) — drafts flagged, dictionary comments never prefixed. — Mitigation: CDM-01-FR-4 adds the prefix in code only to entries from `column_comments.json`; a unit test asserts no dictionary-sourced comment starts with it, and read-back checks the same.
- C-8: Reuse of deploy/load seam; keep ALTERs out of `load.py` (ADR-0005). — Mitigation: CDM-01-FR-3 reuses `Warehouse`, `with_retry`, `backoff_delay`, `validate_identifier`, `resolve_settings` from `deploy.py` and `sql_literal` from `load.py`; ALTER statements exist only in `comments.py`; a test asserts `load.py` statement set is unchanged.

## Scope
- In: dictionary-to-column mapping; 65 dictionary-sourced and 9 drafted comments; privilege pre-flight; read-back gate; run report; catalog/schema override; unit tests with mocked warehouse; README section; manual double run on the real workspace.
- Out: new columns or type changes; table-level comments; applying `Caution` or `Data Provenance` text; ontology or Genie-space changes; editing the dictionary workbook; rewriting thin definitions (reviewed through the draft flow); any change to `load.py` or `deploy.py` behaviour.

## Functional requirements

FRs trace 1:1 to story ACs; see `docs/stories/CDM-01.md` for canonical wording.
New impl constraints introduced below (when any):

**CDM-01-FR-1** — Privilege pre-flight  *(extends AC 10 with: fail-closed check before any ALTER)*

Before the first ALTER, verify the apply identity can modify the target tables. On failure, exit `EXIT_STATEMENT` (3), name the table and missing privilege in the report, and write no comment.

**CDM-01-FR-2** — Read-back apply gate  *(extends AC 4 and 8 with: gate definition)*

After the last ALTER, query `information_schema.columns` for `column_name` and `comment` on the 12 target tables. The run succeeds only when every planned comment equals the stored comment and no dictionary-sourced comment starts with `[DRAFT - needs review]`. Any mismatch exits non-zero and is named in the report.

**CDM-01-FR-3** — Module placement and statement shape  *(extends AC 9, 10, 11 with: seam reuse and batching)*

- New module `src/context_layer/commercial/comments.py`; entry point follows the argparse + `main(argv) -> int` + `EXIT_*` pattern of `deploy.py`. No new exit codes.
- Reuse `Warehouse`, `with_retry`, `backoff_delay`, `validate_identifier`, `resolve_settings` (flag, then env, then default `pharma.commercial`) and `sql_literal`. Do not copy them.
- Statement granularity (one per table or one per column) is fixed after the spike (C-2).
- Warehouse start-up: 300 s, per-statement 60 s, 3 attempts (existing `deploy.py` constants).

**CDM-01-FR-4** — Draft definitions  *(extends AC 3, 5 with: texts, storage, prefix rule)*

Draft texts are stored without prefix in `ontology/commercial/column_comments.json`; code prepends `[DRAFT - needs review] `. Nine entries, listed separately in the report with table, column and final text:

| Table | Column | Draft text (after prefix) |
|---|---|---|
| commercial_formulary | formulary_id | Identifier of the payer formulary referenced by coverage records |
| commercial_pbm_contract | synthetic_contract_id | Synthetic identifier of the PBM rebate contract |
| commercial_hcp | synthetic_hcp_id | Synthetic identifier of the healthcare provider (HCP) on Rx records |
| commercial_reporting_period | report_month | Reporting month as text in YYYY-MM format |
| commercial_rx_fact, commercial_rebate_fact, commercial_claims_fact, commercial_coverage_fact, commercial_utilization_fact | source_sheet | Workbook sheet the row was loaded from (lineage column added by DBX-01) |

The `source_sheet` text is the user-resolved wording. The four dimension texts are proposals for steward review.

**CDM-01-FR-5** — Patient guard and failure exits  *(extends AC 6, 7, 12 with: exit codes and guard source)*

- Import `qa.PATIENT_COLUMNS`; a dictionary row whose lowercased column is in it is skipped and named in the report.
- Unmapped gold or offline column, or dictionary row with no workspace column: report entry and `EXIT_CONFIG` (1). Statement failure after retries: `EXIT_STATEMENT` (3). Warehouse start-up failure: `EXIT_WAREHOUSE` (4).
- Column name lookup compares the lowercased dictionary `Column` with the gold column name. Dataset-to-table mapping is as in the story Decision log.

**CDM-01-FR-6** — Rerun after rebuild  *(extends AC 8 with: operational rule)*

The README states that apply must be rerun after any DROP or CREATE OR REPLACE of a `pharma.commercial` table, and that a fresh override target holds no comments until apply runs.

## Non-functional requirements

- Performance: apply budget is measured later. The spike (C-2) sets it from measured ALTER round-trip and warehouse start-up; the story's 120 s is the upper bound (story assumption, no source budget). The measured value is recorded in `DECISIONS.md` before PLAN approval.
- Reliability: max 3 attempts per statement, exponential backoff with full jitter (base 1 s, cap 8 s per `deploy.py`), 60 s statement timeout, 300 s warehouse start-up timeout. Per `.claude/rules/performance-baseline.md`: bounded retries and explicit I/O timeouts apply.
- Security: Per `.claude/rules/security-baseline.md`: applies to the new CLI and its warehouse connection. Feature-specific: comment text is bound through `sql_literal` escaping (`\`, `'`, newline), covered by a test with a single-quote definition; no definition text or credential appears in logs beyond the report.
- Accessibility: N/A — CLI entry point, no UI.
- Observability: one log line per table with columns commented, drafted and failed counts; final report with separate dictionary-sourced and drafted sections, plus lists of skipped patient columns, unmapped columns and missing columns.
- Data volume: 74 comment targets, max definition length 74 characters (dictionary scan).

## Visual spec

Not applicable — `integrations.design = none`; no design provider produces a spec for this project.

## Rollout plan
- **Strategy**: bang-bang
- **Feature flag**: none
- **Backout plan**: rerun apply with corrected text, or set a column comment to its prior value with `ALTER COLUMN ... COMMENT`; comments are metadata, so no table data or type changes need reverting.
- **Success signal**: two consecutive manual runs on the live workspace exit 0, `DESCRIBE TABLE` shows 74 comments, and exactly 9 start with `[DRAFT - needs review]`.

## Documentation requirements
- **README updates**: `README.md` section for the comment-apply command: flags and env vars for catalog/schema, required grant (C-1), rerun-after-rebuild rule (C-5), exit codes.
- **Runbook**: none — single CLI, covered by README.
- **API reference**: none — no API.
- **Inline code comments**: docstrings in `comments.py` for the comment-length limit, the statement granularity chosen after the spike, and the upgrade path if multi-clause ALTER is unsupported.
- **Examples / how-to**: none — README command example suffices.

## Open questions
- RESOLVED (user, 2026-12-15): `source_sheet` on the 5 fact tables takes the draft "[DRAFT - needs review] Workbook sheet the row was loaded from (lineage column added by DBX-01)", listed separately for human review. Not a marker.
- Non-blocking: the four dimension draft texts in CDM-01-FR-4 are proposals; stewards revise them after the run via the draft flow.

Decisions logged in `docs/stories/CDM-01.md` § Decision log.

## Approvals
- **APPROVE** — Product Gate passed by the project owner (user), 2026-12-15. Covers the PRD, the 8 research-condition mitigations, the 9 draft column definitions (4 dimension-table drafts are proposals for steward review), and the 28 test cases.
  - UI specs: N/A for backend-only features
  - No-placeholder check ✓ · `[NEEDS CLARIFICATION]` count=0
  - Research verdict GO-WITH-CONDITIONS (all 8 conditions addressed)
  - Tracker subtask: none
