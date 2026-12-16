# Research: CDM-03 — Generate 12 draft business pages (R01-R12) from Integration Rules, registered to the Commercial domain

**Story**: docs/stories/CDM-03.md (Validated, P1) · **Assessed**: 2026-12-16 (re-run: sheet changed)

## Upstream dependency summary

- Upstream: CDM-02 via contract `commercial-domain` (docs/requirements/data.md:54-66). **Gate: PASS.** Index `CDM-02`: research=complete, research_verdict=GO-WITH-CONDITIONS, review=PASS, validation=partial (35/35 automatable, 5 manual pending).
- Domain file exists: `domains/commercial.json` (`name` = `Commercial`, 12 member_tables). Read at runtime, not hard-coded.
- Downstream: CDM-04 via contract `business-page` (docs/requirements/data.md:68-78). Shape still a sketch.

## What changed in the sheet (vs prior run)

- Row count: 13 rows (header + 12) → **41 rows (header + 40)**.
- Rule IDs: R01-R12 → **R01-R40**; R13-R40 added (28 rows).
- R01-R12 text: byte-identical to committed HEAD copy (`git show HEAD:` diff, 0 changed). Prior report recorded counts only, so no finer prior-text diff is possible.
- New Areas (R13-R40): Data Quality, Data Standardization, Semantic Mapping, Master Data Management, Historical Data, Data Reconciliation, Data Freshness, AI Model Governance, AI Explainability, AI Hallucination Prevention, Confidence Management, Human Oversight, Model Monitoring, AI Evaluation, Regulatory Compliance, HCP Engagement, MLR Governance, Privacy Protection, Data Usage Rights, Auditability, Commercial Compliance, Access Control, Secure AI Integration, Agent Tool Governance, Error Handling, Data Lineage, Environment Separation, AI Output Governance.
- Columns: unchanged (`Rule ID | Area | Business / technical rule | Rationale`), exact match.
- Blank cells: 0. Non-string cells: 0. Whitespace-padded cells: 0.
- Duplicate Rule IDs: 0. ID pattern `R\d{2}`: all 40 valid.
- Domain/status values: the sheet has **no** domain or status column. Domain comes from `domains/commercial.json`; status is `draft` by contract.
- Workbook is modified in the working tree and not committed (`git status`: M). The source is unversioned.

## Exploration Log

- `git status --short` → workbook, `docs/activity/activity.jsonl`, `docs/state/features.json` modified; `docs/research/CDM-03.md` untracked. Source code clean.
- Workbook located: `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx` (17 sheets). openpyxl read-only: `Integration Rules` 41 rows × 4 cols.
- `git show HEAD:data/...xlsx` → `Integration Rules` 13 rows (R01-R12). Diffed against working copy.
- `src/context_layer/commercial/workbook.py:16` `read_all(path) -> dict[str, list[Row]]` — reads all sheets; keys by header text; no header validation.
- `src/context_layer/commercial/domain.py:81` `DEFINITION_PATH = domains/commercial.json`; `:87` `NAME_PATTERN`; `:138` `read_definition(path, onto)` raises ConfigError on violation.
- `pyproject.toml:19-23` `[project.scripts]` per module; no `context-layer-pages` entry yet.
- Not opened: `docs/specs/python/*`, `docs/specs/databricks/*`. Generic Python 3.12 idioms apply; say so in plan.

## Pattern map

### Existing code to extend
- `workbook.py:read_all` — reuse for sheet read. Required-header check in the caller, not in `read_all`.
- `domain.py:read_definition`, `DEFINITION_PATH` — reuse for domain name. No edit.
- `pyproject.toml [project.scripts]` — add `context-layer-pages`.

### Existing patterns to follow
- Two-part module: pure plan (rows → page dicts, validation) then I/O write (`domain.py:1-22`, `comments.py:1-22`).
- Exit codes: 0 ok, 1 config/validation, 3 write failure. Log reason, never cell values.
- Tests: stdlib `unittest` under `tests/commercial/`, fakes as in `domain_fakes.py`.

### New files to create (best guess; plan decides)
- `src/context_layer/commercial/pages.py`
- `tests/commercial/test_pages.py`, `tests/commercial/test_pages_contract.py`
- Output directory and file format: plan decides (e.g. `business-pages/commercial/R01.json`).

### Shared code at risk
- `workbook.read_all` — used by build and QA. No signature change.
- `domain.read_definition` — used by CDM-02 apply. No change.
- `docs/requirements/data.md` `business-page` — CDM-04 consumes it. Freeze at plan.

## Risk register

| # | Dimension | Severity | Description | Mitigation |
|---|-----------|----------|-------------|------------|
| 1 | Domain | MED | Sheet has 40 rules; AC 1 and AC 7 require 12. | Resolved Q2: generate R01-R12 only. Select IDs R01-R12 explicitly; AC 7 row-count check counts in-scope rows. Exit 1 on mismatch. |
| 2 | Compatibility | HIGH | `business-page` is a sketch (data.md:72). CDM-04 consumes the file; page count and any field change break it. | Plan freezes JSON schema with `schema_version`; writes it to data.md; contract test. |
| 3 | Domain | MED | Rerun on a draft page holding a certification or rejection record could erase CDM-04's audit trail. | Settled Q1: skip and report any draft page with a non-empty `certification` block. |
| 4 | Security | MED | `page_id` becomes a file name; `../x` escapes the output directory. | Validate against the strict pattern before building any path. Exit 1; do not echo the value. Pattern `R(0[1-9]\|1[0-2])` (Q2 = 12). |
| 5 | Domain | MED | Header rename or reorder: `read_all` keys by header, so a missing key fails late or silently. | Check the four required headers first. Exit 1 listing missing names (AC 7). |
| 6 | Domain | MED | Duplicate Rule ID (not in AC 7). Would overwrite one file. Currently 0 duplicates. | Fail closed, exit 1 (Decision log). Test with a duplicate fixture. |
| 7 | Compatibility | MED | Windows dev / Linux runtime. Line endings, encoding, key order break AC 5. | UTF-8, LF, `json.dumps(sort_keys=True, indent=2, ensure_ascii=False)` + trailing newline. Test rerun bytes equal. |
| 8 | Domain | MED | Partial write on I/O error leaves a subset of pages. | Render all in memory first. Temp file + `os.replace` per page. Exit 3 and list written pages. |
| 9 | Dependency | MED | Workbook change is uncommitted, so a run is not reproducible from HEAD. | Record workbook sha256 in the run report. Plan decides whether to commit the workbook. |
| 10 | Security | LOW | Rule text is untrusted prose (R13-R40 include AI and prompt-injection wording). `qa.py` `PATIENT_COLUMNS` guards column names, not text. | Copy-only, no generated text, no new fields. Manual check per story Test mapping. |
| 11 | Domain | LOW | Whitespace or non-string cells. AC 2 needs verbatim text. Currently clean. | Cast to `str`, no strip. Test with padded fixture. |
| 12 | Dependency | LOW | `read_definition` needs the ontology loader; broken CDM-02 definition blocks CDM-03. | Intended fail-closed (exit 1). Note in test plan. |
| 13 | Performance | LOW | 40 small files plus full 17-sheet read. Budget 10 s. | Measure live. If over budget, read only `Integration Rules`. |

## Clarifications

- Q1 (2026-12-16) — **Answered: (a) skip and report.** On rerun, a `draft` page with a non-empty `certification` block is left untouched and reported. Source: user decision.
- Q2 (2026-12-16) — **Answered: 12 pages (R01-R12 only).** R13-R40 (AI-governance) are out of scope for this feature; recommended as a separate story. Source: user decision.

Open clarifs: **0**.

## Decision log (assumptions logged, not markers)

- 2026-12-16 Domain value: read from `domains/commercial.json` via `domain.read_definition` — assumption; reuses CDM-02, no hard-coded `Commercial`.
- 2026-12-16 Duplicate Rule IDs: fail closed, exit 1 — assumption; extends AC 7 to a case the story does not name.
- 2026-12-16 Certified pages: CDM-03 never modifies a page whose `status` is `certified`; workbook drift is reported, not written — assumption; CDM-04 owns certified → draft on edit.
- 2026-12-16 Draft pages with non-empty `certification`: skip and report (Q1 answer a). Draft pages with no certification block: overwrite body from workbook.
- 2026-12-16 Output serialization: UTF-8, LF, sorted keys — assumption; needed for AC 5 on Windows and Linux.
- 2026-12-16 Write atomicity: render all, then temp file + `os.replace` per page — assumption; not in source.
- 2026-12-16 Scope: 12 pages (R01-R12) per Q2. Generator reads only those rows; R13-R40 excluded — assumption that AC 7 row-count check applies to in-scope rows.
- 2026-12-16 Strict `page_id` check: pattern `R(0[1-9]|1[0-2])`, 12 ids (Q2).

## Score

| Dimension | Weight | Score (0–100) | Weighted | Basis |
|---|---|---|---|---|
| Integration | 25 | 80 | 20.0 | Domain file and sheet present; 40 rows conflict with AC 1/7 (scope, not wiring). |
| Compatibility | 20 | 60 | 12.0 | `business-page` still a sketch; page count now open. |
| Domain | 20 | 50 | 10.0 | Edge cases enumerated; scope conflict unresolved (Q2). Duplicates and headers currently clean. |
| Performance | 15 | 90 | 13.5 | 40 small files; 10 s budget easily met. Measure once. |
| Dependency | 20 | 80 | 16.0 | CDM-02 gate passed. Workbook uncommitted. Validation partial. |
| **Total** | 100 | | **71.5** | |

**Total: 71.5/100 → GO-WITH-CONDITIONS**

No dimension is below 40, so no automatic SPIKE.

## Conditions for GO

- Q2 resolved: 12 pages. Story AC 1/5/7 and data.md:73 already fix 12; no edit needed.
- Plan freezes the `business-page` JSON schema (with `schema_version`), including `status`, `applies_to: []`, and the empty `certification` block.
- Plan adds: required-header check, strict `page_id` pattern, duplicate-id failure, atomic write, workbook sha256 in the run report.
- Test: rerun bytes identical; no page written on bad input; non-draft and certified pages untouched.
- Confirm the 5 pending CDM-02 manual validation items do not change `domains/commercial.json`.
- Measure one live run against the 10 s budget.

## Synthesis

GO-WITH-CONDITIONS, 71.5/100. The sheet grew from 12 to 40 rules (R13-R40 are AI-governance rules); R01-R12 are unchanged versus HEAD. The story and data.md both fix 12 pages, so as-is generation fails closed. Q2 resolved: 12 pages (R01-R12). R13-R40 excluded; recommend a separate AI-governance story. Score not recomputed after Q2; re-run `/arh-research CDM-03` to refresh. Next step: `/arh-plan-requirements CDM-03`.

Open clarifs: **0**.
