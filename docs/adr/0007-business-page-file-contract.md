# ADR-0007: Business pages are committed per-rule JSON files with a frozen schema_version 1 and a never-overwrite rule for steward-touched pages

- Status: Accepted
- Date: 2026-12-16
- Deciders: project owner (story CDM-03 clarifications Q1, Q2); plan CDM-03 D-02

## Context

CDM-03 generates one page per Integration Rules row R01-R12; CDM-04 certifies them and writes reviewer, date and decision into the same file. The files become durable, human-edited state, so the generator must never destroy a steward's record, and CDM-04 needs a shape that does not move.

## Decision

- Location and name: `business-pages/commercial/<page_id>.json`, committed to the repo. `page_id` matches `R(0[1-9]|1[0-2])` before any path is built.
- Schema: exactly 10 keys, `schema_version = 1` (full list in `docs/requirements/data.md#business-page`). Serialization: UTF-8, LF, `sort_keys`, indent 2, `ensure_ascii=False`, trailing newline.
- The certification record lives in the page file (`certification`: reviewer, date, decision, reason; all null at generation).
- Overwrite rule: the generator rewrites only absent files and `draft` pages whose `certification` is all null. A page with any certification value, or `status != draft`, is never modified. An unreadable existing page fails the run with nothing written.
- A change to the key set or serialization needs a new `schema_version` and a migration of every existing page.

## Consequences

- Positive: reviewable diffs per rule; reruns are byte-stable; certified pages and audit records survive regeneration.
- Negative: workbook edits to a certified rule are reported, not applied, until CDM-04 returns the page to draft. Pages in git mean the generated output is part of the PR diff.
- Reversible? Medium. Moving the directory is a rename; changing the schema after CDM-04 has certified pages needs a migration of those pages.
