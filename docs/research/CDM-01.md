# Research: CDM-01 — Apply Data Dictionary column comments to pharma.commercial

**Story**: docs/stories/CDM-01.md (Validated, P1) · **Assessed**: 2026-12-15 · **Run**: 1

## Upstream dependency summary

- DBX-01 (`gold-delta-schema`): research=complete, GO-WITH-CONDITIONS, phase=plan-implementation. Open T-10 (warehouse cold start) inherited.
- DBX-02 (`offline-added-columns`): research=complete, GO-WITH-CONDITIONS, validation=passed, review=PASS. 10 offline STRING columns live in workspace.
- Gate: both upstreams passed. Story validated, 0 story clarifications.
- Downstream: none.
- Repo: not clean (M docs/activity, docs/requirements/RTM.md, data.md, docs/state/features.json; ?? docs/stories/CDM-01..04). Docs only, no code changes. Non-blocking.
- Toolchain: `uv run python` runs (openpyxl imports).

## Exploration Log

- `docs/stories/CDM-01.md` → AC 1–12, NFR, Decision log (assumptions). Clarifications section empty.
- `docs/requirements/data.md` `gold-delta-schema` (lines 3–26) → 12 tables, 64 gold columns (dims 15, facts 49); `offline-added-columns` (lines 28–52) → 10 columns.
- `docs/requirements/data.md` note: `CREATE TABLE IF NOT EXISTS` for gold DDL; offline columns added manually in workspace.
- Data Dictionary sheet (read-only openpyxl, read_only=True) → 60 rows, 7 datasets, 0 duplicate (dataset, column), 0 empty definitions, 0 definitions containing `'`, `\`, or newline, max length 74 chars.
- Dictionary has no row named in `PATIENT_COLUMNS` (`patient_id, patient_name, patient_dob, date_of_birth, npi, ssn`).
- Dictionary has rows for `Formulary_ID` (Caremark), `Synthetic_HCP_ID` (IQVIA), `Synthetic_Contract_ID` (ESI), `Report_Month` (IQVIA/ESI/Optum/Caremark). Dim drafts per AC 3 do not reuse these; choice follows story.
- Dictionary `Report_Month` is typed DATE; gold is STRING `YYYY-MM` (data.md type_rules). Definition text is "Report Month" only.
- `src/context_layer/commercial/qa.py:18-20` → `PATIENT_COLUMNS` frozenset, lowercase.
- `src/context_layer/commercial/load.py:67-93` → `sql_literal` escapes `\`, `'`, `\n`, `\r` for STRING.
- `src/context_layer/commercial/load.py:220` → existing `PATIENT_COLUMNS` check in `validate_offline`.
- `src/context_layer/commercial/deploy.py:41-50` → timeouts 300 s start-up / 60 s statement, `MAX_ATTEMPTS=3`, backoff base 1 s cap 8 s, EXIT_STATEMENT=3, EXIT_WAREHOUSE=4.
- `src/context_layer/commercial/deploy.py:83-98` → `Warehouse` protocol (`ensure_running`, `execute`, `list_tables`).
- `src/context_layer/commercial/deploy.py:256-292` → `backoff_delay` (full jitter), `with_retry`, `_execute`, `_log_statement`.
- `src/context_layer/commercial/deploy.py:372-458` → `SdkWarehouse.execute` and `.query` (returns rows; reusable for read-back).
- `src/context_layer/commercial/deploy.py:144-192` → `validate_identifier`, `_pick`, `resolve_settings` (flag > env > default).
- `docs/adr/0005-full-refresh-truncate-then-insert.md` → loader issues only TRUNCATE + INSERT, no DROP/ALTER/CREATE. Comments survive TRUNCATE.
- `src/context_layer/commercial/ontology.py:80` → `load(config_dir)` reads named files only.
- Not verified (no workspace access in this run): ALTER COLUMN COMMENT privilege model on pharma.commercial; max comment length; whether one `ALTER TABLE` accepts multiple `ALTER COLUMN … COMMENT` clauses; warehouse cold start (DBX-01 T-10).

## Pattern map

### Existing code to extend
- `deploy.py` `Warehouse` seam, `with_retry`, `backoff_delay`, `_execute`, `validate_identifier`, `resolve_settings` — reuse for catalog/schema flags and env (AC 9, 10) and retry (story NFR).
- `load.py` `sql_literal` STRING escape — reuse for comment literals (AC 11). Do not copy.
- `load.py` `_columns_query` / `precheck_columns` pattern — reuse for `information_schema.columns` target-column check (AC 7) and read-back of `comment` (AC 4, 8).
- `qa.py` `PATIENT_COLUMNS` — import, do not copy (AC 12).
- `ontology.py` `load()` — add a named read for the draft file if drafts live in ontology config.

### Existing patterns to follow
- argparse + `main(argv) -> int` + `EXIT_*` constants (`build.py`, `deploy.py`).
- Fake `Warehouse` in `tests/commercial/test_deploy.py` and `load_fakes.py`.
- CLAUDE.md: ontology config under `ontology/commercial/*.json`; transforms never hard-code it. Drafts go in JSON, not in Python.
- Exit codes: missing or unmapped column → EXIT_CONFIG (1), per DBX-02 precedent; statement failure → EXIT_STATEMENT (3); warehouse start-up → EXIT_WAREHOUSE (4).

### New files to create
- `ontology/commercial/column_comments.json` — draft definitions (5 entries, `[DRAFT - needs review]` prefix applied by code, not stored) and any explicit dictionary-to-column overrides.
- `src/context_layer/commercial/comments.py` — dictionary read via `workbook.read_all`, mapping, comment plan, apply, read-back, report.
- `tests/commercial/test_comments.py` — fake Warehouse, fixture dictionary (see Test mapping in story).

### Shared code at risk
- `ontology.py` `load()` — shared by build, deploy, load. Adding a named file must not change existing reads.
- `deploy.py` / `load.py` `EXIT_*` — new code reuses them; no new exit codes.
- `qa.PATIENT_COLUMNS` — single source; drift would unguard patient columns.
- ADR-0005 statement set — loader forbids ALTER. CDM-01 adds ALTER in its own module; do not add ALTER to `load.py`.

## Risk register

| # | Dimension | Severity | Description | Mitigation |
|---|---|---|---|---|
| 1 | Security / Integration | HIGH | Apply identity may lack MODIFY (or ownership) on `pharma.commercial`; all 74 ALTERs fail after retries. Unverified. | Pre-flight: check privilege before any ALTER (`SHOW GRANTS` or a test ALTER on one column with comment unchanged). Fail closed with EXIT_STATEMENT (3); write nothing. Document required grant in README. |
| 2 | Performance | HIGH | 74 ALTER statements (64 gold + 10 offline) inside the 120 s budget (story NFR, assumption). Cold start unmeasured (DBX-01 T-10). Per-statement 60 s timeout ×3 retries can exceed budget. | Measure one ALTER round-trip and warehouse start-up in a spike before PLAN sets budget. If multi-clause ALTER is supported, batch per table (12 statements). Otherwise record measured time and revise budget as a Decision. |
| 3 | Domain | MED | Comments are lost on DROP or CREATE OR REPLACE. Fresh-target override (AC 9) has no comments until apply runs. ADR-0005 TRUNCATE keeps them. | Run apply after any DDL rebuild; make read-back (AC 4, 8) the gate; document in README. |
| 4 | Domain | MED | `source_sheet` (5 facts) has no dictionary row. Drafting it is a scope decision not yet made by a human. | Draft per story Decision log; raise marker below. |
| 5 | Domain | MED | Many definitions are thin ("Brand Name", "Patient OOP USD", "Report Month", "Utilization Units") with no units or grain. Applied verbatim per story. Comments for USD/rate columns carry no unit. | Apply verbatim (story AC 1). Flag in report as reviewable text. Steward review follows via draft flow. |
| 6 | Security | MED | A future dictionary row could name a `PATIENT_COLUMNS` entry; the guard is only enforced in code. | Import `qa.PATIENT_COLUMNS`; unit test that a patient-named dictionary row is skipped and reported (AC 12). |
| 7 | Integration | LOW | Max comment length and multi-clause ALTER support unverified. Max dictionary text is 74 chars. | Spike check on one table. Unit test asserts length cap documented in code. |
| 8 | Compatibility | LOW | `Report_Month` definition typed DATE in dictionary, STRING in gold. Text is generic, so the mismatch is low impact. | Apply verbatim; note in report. |

## Clarifications

- RESOLVED (user, 2026-12-15): source_sheet on the 5 fact tables takes the draft "[DRAFT - needs review] Workbook sheet the row was loaded from (lineage column added by DBX-01)", listed separately for human review.

## Decision log (research assumptions)

- 2026-12-15 Draft texts stored in `ontology/commercial/column_comments.json`, prefix added by code — per CLAUDE.md ontology config rule.
- 2026-12-15 Exit codes: unmapped or missing column → EXIT_CONFIG (1); statement failure → EXIT_STATEMENT (3) — assumption, reuse DBX-02 precedent.
- 2026-12-15 Apply module adds ALTER statements in `comments.py`; `load.py` keeps ADR-0005 statement set — assumption, preserves ADR-0005.
- 2026-12-15 Read-back via `information_schema.columns.comment` — assumption, same source the DBX-02 precheck uses.

## Score

| Dimension | Weight | Score (0–100) | Weighted | Basis |
|---|---|---|---|---|
| Integration | 25 | 75 | 18.75 | Warehouse seam and retry reusable. ALTER privilege and comment limits unverified (R1, R7). |
| Compatibility | 20 | 80 | 16.0 | Metadata only; no schema or type change. ADR-0005 statement set kept intact by separate module. |
| Domain | 20 | 70 | 14.0 | Edge cases enumerated (escape, draft prefix, patient guard, missing column). Comment loss on rebuild (R3). source_sheet open (R4). |
| Performance | 15 | 60 | 9.0 | 74 statements vs 120 s budget; cold start unmeasured (R2). |
| Dependency | 20 | 75 | 15.0 | Both upstreams GO-WITH-CONDITIONS and passed. DBX-01 T-10 inherited. |
| **Total** | 100 | | **72.75** | |

**Total: 73/100 → GO-WITH-CONDITIONS**

## Conditions for GO

PLAN.md must address:

- **Integration**: pre-flight privilege check before any ALTER; fail closed, nothing written. Document required grant in README.
- **Performance**: spike one ALTER round-trip and warehouse start-up; set budget from measurement; batch per table if multi-clause ALTER is supported.
- **Domain**: resolve the `source_sheet` marker; read back comments after apply; document rerun-after-rebuild.
- **Security**: import `qa.PATIENT_COLUMNS`; unit test a patient-named dictionary row.

## Synthesis

GO-WITH-CONDITIONS at 73/100. Both upstream contracts are in place and the reusable deploy seam (`Warehouse`, retry, timeouts, exit codes) covers most of the work. The biggest risk is unverified: the apply identity may lack MODIFY on `pharma.commercial`, so a pre-flight privilege check must run before any of the 74 ALTERs. One marker remains open: whether `source_sheet` takes the proposed draft text, which blocks `/arh-plan-requirements` until a human answers. Next step is to answer that marker, then run a short spike on privilege and ALTER timing before `/arh-plan-requirements CDM-01`.

Open clarifs: **0** (source_sheet resolved by user: draft with prefix).
