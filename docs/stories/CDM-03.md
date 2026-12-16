# Story: CDM-03 — Generate 12 draft business pages (R01-R12) from Integration Rules, registered to the Commercial domain

**Epic**: CDM
**Status**: Validated
**Priority**: P1
**Owner**: —
**Updated**: 2026-12-15

## User story

As a Data engineer, I want one draft business page generated per Integration Rules row (R01-R12) and registered to the Commercial domain, so that data stewards have reviewable, versioned page files to certify.

## Acceptance criteria

1. Given the workbook `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx` with its `Integration Rules` sheet, when generation runs, then exactly 12 page files exist, one per rule, each with `page_id` equal to its rule id (R01-R12).
2. Given a generated page, when it is read, then `rule_id`, `area`, `rule` and `rationale` equal the sheet's `Rule ID`, `Area`, `Business / technical rule` and `Rationale` cells for that row, verbatim and not hardcoded in code.
3. Given a generated page, when it is read, then `domain` is `Commercial` (the `domain` value of contract `commercial-domain`) and `status` is `draft`.
4. Given a generated page, when it is read, then its `certification` block (`reviewer`, `date`, `decision`, `reason`) is empty; generation never writes `certified` or any certification value.
5. Given generation has run, when it is rerun with an unchanged workbook, then page contents are identical and there are still 12 pages (idempotent, no duplicates).
6. Given an existing page whose `status` is not `draft`, when generation reruns, then that page file is left unmodified and the run report lists it as skipped.
7. Given the `Integration Rules` sheet has a row count other than 12, a missing column, or a blank rule id, when generation runs, then no page is written and the process exits non-zero with the reason in the log.
8. Given the workbook path is not supplied, when generation runs, then it reads the default workbook path under `data/`; given a CLI flag, then the flag path is used.
9. Given a page's `applies_to` field, when it is read, then it is an empty list, because the workbook gives no table/column mapping per rule.
10. Given generation completes, when it finishes, then it prints a report listing pages written, pages skipped (AC 6) and the total count.
11. Given the Databricks profile `lifesciences`, when publishing runs, then a governed tag policy with tag key `Commercial` exists in Unity Catalog, and a rerun creates no duplicate.
12. Given tag `Commercial`, when publishing runs, then a Discover domain `Commercial` is bound to that tag key with subtitle `Commercial Analytics`, and a sub-domain `Commercial Analytics` exists under it.
13. Given the 12 local page files, when publishing runs, then each page is created through the Knowledge Pages API (`/api/2.0/knowledge/pages`) with its page content, and a rerun creates no duplicates.
14. Given published pages, when read back, then all 12 are associated to sub-domain `Commercial Analytics`.
15. Given each published page, when read back, then it has `## Definition`, `## Business rules` and `## Authoritative source` sections, the rules are checked against `pharma.commercial` Delta tables, and the authoritative source names the tables and columns that hold the rule's data.

Publishing status (2026-12-16): domains via `databricks domains`; Knowledge Pages via `databricks api post /api/2.0/knowledge/pages` (run with `MSYS_NO_PATHCONV=1` on Git Bash). 12 pages created in sub-domain `Commercial Analytics`, state DRAFT. AC 13 and 14 met.

## Non-functional requirements

- Performance: full generation of 12 pages completes in under 10 s locally — assumption (source gave no budget; per Decision log).
- Security: synthetic data only; page text is copied from the workbook, with no credentials or patient identifiers added (per RTM Decisions, patient guard / R07). No Databricks connection is needed.
- Accessibility: N/A — file generator, no UI.
- Observability: run report with written / skipped counts and total (AC 10); a non-zero exit logs the failure reason (AC 7).

## Dependencies

- Upstream: CDM-02 via contract `commercial-domain` (`docs/requirements/data.md#commercial-domain`) — domain name `Commercial`; pages register to the domain by name. Buildable against a stubbed domain definition.
- Downstream: CDM-04 via contract `business-page` (`docs/requirements/data.md#business-page`), produced here: page file shape (identity, fields, status, certification block).

## Test mapping

- E2E: NA — local file generation; covered by Unit.
- Unit: generator with a fixture `Integration Rules` sheet (12 rows, field mapping, domain/status, empty certification, idempotent rerun, non-draft skip, row-count/column/blank-id failures, path override).
- Manual: generate from the real workbook and eyeball one page against the sheet.

## Clarifications

## Decision log

- 2026-12-15 Page granularity: one versioned page file per rule, R01-R12, not grouped (per RTM Decisions, Q2)
- 2026-12-15 Domain: pages register to domain `Commercial` (per RTM Decisions, Q1; contract `commercial-domain`)
- 2026-12-15 State: CDM-03 writes `status=draft` only; certification belongs to CDM-04 (per RTM Decisions, Q3 and split rationale)
- 2026-12-15 Page shape: fields per contract `business-page` (per data.md)
- 2026-12-15 Page directory and file format: set at plan time, not fixed here — assumption, the contract gives no path or format
- 2026-12-15 `applies_to`: empty list — assumption, the contract lists the field but the workbook has no per-rule table/column mapping and inventing one would be unsourced
- 2026-12-15 Rerun on non-draft page: skip and report, never overwrite — assumption, protects CDM-04 certification records; source gave no rule
- 2026-12-15 Row-count/schema failure: fail closed, write nothing, non-zero exit — assumption, source says 12 rules but gives no failure behaviour
- 2026-12-15 Default workbook path: `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx` with CLI override — assumption, the source file is named in the RTM but the override is not
- 2026-12-15 Generation time budget: 10 s — assumption, 12 small files; no source budget
- 2026-12-16 Databricks publish added (AC 11-14): governed tag `Commercial`, Discover domain `Commercial` with subtitle `Commercial Analytics`, sub-domain `Commercial Analytics`, pages via Knowledge Pages API — per requester; structure chosen: sub-domain under `Commercial` (requester answer)
