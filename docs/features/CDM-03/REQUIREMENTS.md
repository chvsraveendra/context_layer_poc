# Feature: CDM-03 — Generate 12 draft business pages (R01-R12) from Integration Rules, registered to the Commercial domain

## Problem
Data stewards have no reviewable artifact per business rule. The 12 in-scope rules (R01-R12) live only as rows in the `Integration Rules` sheet of an unversioned workbook, so they cannot be diffed, certified or tied to the Commercial domain. CDM-04 (certification) has nothing to certify until a page file per rule exists.

## Outcome
- One command writes exactly 12 versioned JSON page files (`page_id` R01-R12), each carrying `domain` read from `domains/commercial.json` (`Commercial`), `status = draft`, an empty `certification` block and `applies_to = []`.
- Rerun with an unchanged workbook produces byte-identical files (0 diffs) and still 12 pages.
- Pages a steward has touched (non-empty certification, or `status != draft`) are never modified: 0 bytes changed, each listed as skipped.

## Constraints
- **Scope is R01-R12 only.** The sheet now holds 40 rules (R01-R40). R13-R40 are AI-governance rules, out of scope, recommended as a separate story. The generator selects IDs R01-R12 explicitly; it never infers scope from row count.
- **AC 7 applies to in-scope rows.** The "exactly 12 rows" check counts the R01-R12 rows found, not the sheet total (40). The story's AC 7 wording ("row count other than 12") reads as a sheet total; if the user wants it to say "in-scope rows R01-R12", the story needs a story-level edit. This PRD does not edit the story file.
- Settled: a draft page with a non-empty `certification` block is skipped and reported, never overwritten. Certified pages are never modified. Duplicate Rule IDs fail closed. The domain value is read from `domains/commercial.json`, never hard-coded.
- Synthetic data only; page text is copied from the workbook, with no new generated prose, credentials or patient identifiers.
- Upstream: CDM-02 (`commercial-domain`) gate passed. Downstream: CDM-04 consumes `business-page`; its shape is frozen here.
- Python 3.12, stdlib `unittest` under `tests/commercial/`; Windows dev and Linux runtime. Generic Python 3.12 idioms apply (`docs/specs/python/*` not consulted at research time; plan checks them).
- The workbook has uncommitted changes in the working tree; the source is unversioned.

## Solution sketch
A new module `src/context_layer/commercial/pages.py` with a pure plan step (read `Integration Rules` via the existing `workbook.read_all`, validate headers and IDs, select R01-R12, read the domain name via `domain.read_definition`, build page dicts and decide per-page write/skip) followed by an I/O step (atomic per-page write, run report). Exposed as the `context-layer-pages` script with an optional workbook-path flag.

## Addressing Research Conditions
- C-1: Q2 resolved: 12 pages. Story AC 1/5/7 and data.md:73 already fix 12; no edit needed. — Scope and Constraints fix 12 pages (R01-R12). FR-1 selects IDs R01-R12 explicitly and counts in-scope rows; a test fixture with R01-R40 asserts exactly 12 pages are written and R13-R40 are ignored. AC 7 wording note is in Constraints.
- C-2: Plan freezes the `business-page` JSON schema (with `schema_version`), including `status`, `applies_to: []`, and the empty `certification` block. — FR-2 defines the schema (`schema_version = 1`, 10 keys incl. empty `certification`). FR-8 writes the frozen shape into `docs/requirements/data.md#business-page`. `tests/commercial/test_pages_contract.py` asserts the key set and types.
- C-3: Plan adds: required-header check, strict `page_id` pattern, duplicate-id failure, atomic write, workbook sha256 in the run report. — FR-1 (header check, `R(0[1-9]|1[0-2])` pattern, duplicate failure), FR-5 (atomic write via temp file + `os.replace`), FR-6 (sha256 in report). Each has a dedicated unit test.
- C-4: Test: rerun bytes identical; no page written on bad input; non-draft and certified pages untouched. — NFR-Reliability and FR-4 each map to a unit test: byte-compare of two runs, directory-listing-empty assertion after each failure fixture, and mtime plus byte-equality assertion on skipped pages.
- C-5: Confirm the 5 pending CDM-02 manual validation items do not change `domains/commercial.json`. — Plan task: at implementation start, record the sha256 of `domains/commercial.json`; a unit test asserts `name == "Commercial"` read at runtime. Any later change to the file is picked up at runtime, so a rename cannot cause a stale page; at validation, diff the file against the recorded hash.
- C-6: Measure one live run against the 10 s budget. — NFR-Performance: validation records wall time of one run against the real workbook; if over 10 s, read only the `Integration Rules` sheet (risk 13 fallback).

## Scope
- In: generator module and CLI for 12 pages R01-R12; header, ID, duplicate and row-count validation; skip rules for certified and certification-bearing pages; atomic write; run report; frozen `business-page` schema in data.md; unit and contract tests; `[project.scripts]` entry.
- Out: R13-R40 (separate AI-governance story); certification workflow (CDM-04); `applies_to` mapping (stays `[]`); any Databricks connection; editing the workbook or the story file; committing the workbook (plan decides, not required here).

## Functional requirements

FRs trace 1:1 to story ACs; see `docs/stories/CDM-03.md` for canonical wording.
New impl constraints introduced below (when any):

**CDM-03-FR-1** — Row selection and input validation  *(extends AC 1, 7 with: explicit in-scope IDs, header check, ID pattern, duplicates)*

Validation runs in memory before any file is written; any failure exits 1 and writes 0 files.
- Required headers `Rule ID`, `Area`, `Business / technical rule`, `Rationale` must all be present; the error lists the missing names.
- Select rows whose Rule ID is one of the 12 IDs R01-R12 (pattern `R(0[1-9]|1[0-2])`). Rows with other well-formed IDs (e.g. R13-R40, pattern `R\d{2}`) are ignored and not counted.
- A blank Rule ID on any row, or a non-blank ID not matching `R\d{2}`, fails (exit 1); the log names the row number, never the value.
- Fail unless exactly 12 distinct in-scope IDs are found. A repeated in-scope ID fails (exit 1).
- Every in-scope row must have non-blank `Area`, `Business / technical rule`, `Rationale` cells.
- `page_id` is validated against the pattern before any path is built.

**CDM-03-FR-2** — Frozen page schema  *(extends AC 2, 3, 4, 9 with: exact keys and serialization)*

Each page is a JSON object with exactly these 10 keys: `schema_version` (int, `1`), `page_id`, `rule_id` (equal to `page_id`), `area`, `rule`, `rationale`, `applies_to` (`[]`), `domain`, `status` (`"draft"`), `certification` (object with keys `reviewer`, `date`, `decision`, `reason`, each `null`). Text cells are cast to `str` and copied with no strip or normalisation. Serialization: UTF-8, LF, `json.dumps(sort_keys=True, indent=2, ensure_ascii=False)` plus one trailing newline. "Empty" certification means all four values `null`.

**CDM-03-FR-3** — Domain source  *(extends AC 3 with: runtime read)*

`domain` is the `name` returned by `domain.read_definition` on `domains/commercial.json` (`DEFINITION_PATH`). A definition that fails to load exits 1 and writes 0 files. No literal `"Commercial"` appears in `pages.py`.

**CDM-03-FR-4** — Rerun and overwrite rules  *(extends AC 5, 6 with: certification-bearing drafts, unreadable pages)*

Decided per page against the existing file, in memory, before any write:

| Existing file | Action |
|---|---|
| absent | write |
| `status == "draft"`, all four `certification` values null | rewrite body from workbook; if bytes equal, do not touch the file (reported unchanged) |
| `status == "draft"`, any of `certification` `reviewer`, `date`, `decision`, `reason` non-null | skip, report reason `certification-present` |
| `status != "draft"` (e.g. `certified`) | skip, report reason `status:<value>`; never modified |
| not valid JSON, not an object, or missing `status`/`certification` | exit 1, 0 files written |

**CDM-03-FR-5** — Atomic, all-or-nothing write  *(extends AC 7 with: I/O failure behaviour)*

All 12 pages are rendered in memory first. Each write goes to a temp file in the output directory, then `os.replace`. On an I/O error the run exits 3, stops, and lists pages already written. Exit codes: 0 ok, 1 config/validation, 3 write failure. Logs never contain cell values.

**CDM-03-FR-6** — Run report  *(extends AC 10 with: unchanged count, skip reasons, workbook hash)*

Printed on exit 0: workbook path, workbook sha256 (first 12 hex), pages written, pages unchanged, pages skipped (each with page_id and reason), total. Invariant: written + unchanged + skipped = 12.

**CDM-03-FR-7** — CLI  *(extends AC 8 with: entry point)*

`[project.scripts]` gains `context-layer-pages`. Optional workbook flag; when absent, the default `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx` is read. A missing workbook file exits 1.

**CDM-03-FR-8** — Contract freeze

`docs/requirements/data.md#business-page` is updated so `shape` carries the FR-2 schema, output directory and file naming chosen at plan time, and the FR-4 skip rules, replacing the "sketch" note. CDM-04 consumes only that section.

**CDM-03-FR-9** — Databricks governed tag and domain  *(added 2026-12-16 after Product Gate APPROVE)*

Profile `lifesciences`. Idempotent; rerun creates no duplicates.
- Governed tag policy `Commercial`: `databricks tag-policies create-tag-policy` (tag key `Commercial`).
- Domain `Commercial`, bound to tag key `Commercial`, subtitle `Commercial Analytics`: `databricks domains create-domain Commercial`.
- Sub-domain `Commercial Analytics`, parent = domain `Commercial`: `databricks domains create-domain` with `--parent-domain-id`.
- Created 2026-12-16 on `lifesciences`:
  - Tag policy `Commercial`: id `a939cd1e-77d5-4ce6-a0af-680c3d104e3d`.
  - Domain `Commercial`, subtitle `Commercial Analytics`: id `98be7e64-4a38-4c25-a6b1-c85ee29eea27`.
  - Tag policy `Commercial/Commercial Analytics`: id `9366a85b-d56d-4ddb-b745-887b231c8f56`. Required because the server rejects a sub-domain tag key that is not `Commercial/<SubdomainName>`.
  - Sub-domain `Commercial Analytics`, parent `98be7e64-…`: id `9a3d74ab-fec5-4ea4-9c44-68c9a73c1ab6`.
- Out of scope: the CDM-02 UC object tag `domain=Commercial` on `pharma.commercial` and its 12 gold tables. It is unchanged.

**CDM-03-FR-10** — Publish pages via Knowledge Pages API  *(added 2026-12-16)*

Each of the 12 local page files is created through `/api/2.0/knowledge/pages`. Payload is the local page JSON. Rerun creates no duplicates.
- Status: DONE 2026-12-16. `POST /api/2.0/knowledge/pages` (via `databricks api post`, `MSYS_NO_PATHCONV=1` on Git Bash). Body: `domain`, `display_name` (`<rule_id> <area>`), `body` (markdown: area, rule, rationale, source), `state: DRAFT`. 12 pages created, ids `pages/42e0d7e6-…` (R01) through `pages/5b88976c-…` (R12).
- Earlier "Not Found" results were a Git Bash path-conversion artefact (`/api/...` rewritten to a Windows path), not a missing endpoint.

**CDM-03-FR-11** — Sub-domain association  *(added 2026-12-16)*

All 12 pages are associated to sub-domain `Commercial Analytics`. Read-back must show 12 of 12.
- Status: DONE 2026-12-16, 12 of 12 (`state: DRAFT`).

**CDM-03-FR-12** — Knowledge Page content standard  *(added 2026-12-16)*

Each published page follows the `Active Customer` page (Customer Success domain) pattern:
- `description`: one sentence.
- `body` sections, in this order:
  - `## Definition`: what the business term means.
  - `## Business rules`: one bullet per rule from the Integration Rules sheet, verbatim.
  - `## Authoritative source`: each table as `pharma.commercial.<table>` with its key columns, plus the validation result for the rule.
- Each rule is validated against the Delta table in `pharma.commercial` before the page is published. Validation results are stated on the page.
- A rule with no data check (structural or documentary) says so on the page. It is not reported as passed.
- Cross-references: a rule that depends on another names it as `Rnn Name` (e.g. `R03 Time`). Each reference must resolve to an existing rule, match its name, and not point to the same page.
- Pages are updated with `PATCH /api/2.0/knowledge/pages/<id>?update_mask=description,body`. Local `business-pages/` JSON is not changed by this requirement.

## Non-functional requirements

- Performance: one full run (read workbook, validate, write or skip 12 pages) completes in < 10 s wall time on the local dev machine against the real 17-sheet workbook; measured once at validation (C-6).
- Reliability: two consecutive runs on an unchanged workbook produce byte-identical files (0 differing bytes across 12 files); any exit-1 path leaves the pages directory byte-identical to before the run.
- Security: Per `.claude/rules/governance-deny-set.md`: no credential literals in code, fixtures or logs. Feature-specific: `page_id` matched against the strict pattern before use in any path (0 path-traversal values accepted); page text is copied from the sheet with no added fields beyond FR-2; no patient-identifier column names introduced (`qa.py` `PATIENT_COLUMNS` guard unchanged).
- Compatibility: output is byte-identical when generated on Windows and Linux (UTF-8, LF, sorted keys, per FR-2).
- Reusability: Per `.claude/rules/reusability-baseline.md`: reuse `workbook.read_all` and `domain.read_definition` unchanged; no signature changes to either; no new dependency (stdlib `json`, `hashlib`, `os`).
- Observability: Per FR-6, every successful run prints the 5 report items; every non-zero exit logs one reason line, with 0 cell values in the log.
- Testing: stdlib `unittest`; at least one test per FR-1 failure branch (missing header, blank ID, malformed ID, duplicate ID, 11 in-scope rows, 40-row fixture), per FR-4 table row (5), plus a contract test on the FR-2 key set.

## Rollout plan
- **Strategy**: bang-bang
- **Feature flag**: none
- **Backout plan**: delete the generated pages directory and revert the commit; no other system reads the pages until CDM-04 ships. Skipped (certified) pages are never touched by the generator, so backout of CDM-03 code does not alter them.
- **Success signal**: the real workbook yields 12 pages, rerun yields 0 diffs, and a run time < 10 s.

## Documentation requirements
- **README updates**: `README.md` — add the `context-layer-pages` command, its optional workbook flag, exit codes 0/1/3, and the skip rules.
- **Runbook**: none — local file generator.
- **API reference**: `docs/requirements/data.md#business-page` (FR-8).
- **Inline code comments**: module docstring for `pages.py` stating the plan/I-O split, exit codes and the R01-R12 scope; comment at the ID pattern naming R13-R40 as out of scope.
- **Examples / how-to**: none — README section covers it.

## Visual spec

Not applicable — `integrations.design = none`; no design provider produces a spec for this project.

## Open questions
None.

Decisions logged in `docs/stories/CDM-03.md` § Decision log.

## Approvals
- APPROVE (re-approval) — Product Gate, 2026-12-16. Requested by the user in session after FR-9..FR-11 and AC 11-14 were added. Covers FR-1..FR-11 and AC 1-14.
  - Not yet covered: PLAN.md, tasks.json and test cases do not include FR-9..FR-11. Re-run `/arh-plan-implementation CDM-03` before implementing them.
- APPROVE — Product Gate, 2026-12-16 (`/arh-plan-requirements` Phase 4). Approved by the product owner via the gate prompt. Covers FR-1..FR-8 and AC 1-10.
  - No-placeholder check ✓ · `[NEEDS CLARIFICATION]` count=0
  - Research verdict GO-WITH-CONDITIONS (all 6 conditions addressed)
  - Test cases: 32 (31 automatable, 1 manual), coverage uncovered=[]
