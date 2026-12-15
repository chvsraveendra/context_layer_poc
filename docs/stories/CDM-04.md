# Story: CDM-04 — Certify business pages through the CLI manual gate (human-only, recorded in page file)

**Epic**: CDM
**Status**: Validated
**Priority**: P1
**Owner**: —
**Updated**: 2026-12-15

## User story

As a Data steward, I want a CLI that records my certify or reject decision on a business page, so that only human-reviewed pages are certified and the reviewer, date and decision are auditable in the page file.

## Acceptance criteria

1. Given a page with `status: draft`, when the CLI certifies it with an explicit reviewer id, then the page file's `status` is `certified` and its `certification` block holds `reviewer`, `date` and `decision: certified`, plus the page content hash.
2. Given a page with `status: draft`, when the CLI rejects it with a reviewer id and a reason, then `status` stays `draft` and `certification` holds `reviewer`, `date`, `decision: rejected` and the `reason`.
3. Given a reject call with no reason, when the CLI runs, then it exits non-zero and the page file is unchanged.
4. Given a certify or reject call with no reviewer id, when the CLI runs, then it exits non-zero and the page file is unchanged.
5. Given a certified page whose content no longer matches the recorded content hash, when the CLI checks pages (any command that reads status), then the page `status` is reverted to `draft` and the revert is reported.
6. Given a certified page with unchanged content, when the CLI checks pages, then it stays `certified`.
7. Given a non-interactive invocation (stdin not a TTY), when certify is requested, then the CLI refuses, exits non-zero, and the page file is unchanged; no code path other than this CLI writes `status: certified`.
8. Given a page id that is not one of R01-R12 or has no page file, when the CLI runs, then it exits non-zero and reports the id.
9. Given the 12 pages, when the CLI lists status, then it prints each page id with its status and, for certified pages, reviewer and date.
10. Given a certify or reject call, when it completes, then only the `status` and `certification` fields of that page change; all other page content is byte-identical.

## Non-functional requirements

- Performance: certify, reject or list over all 12 pages completes in under 2 s — assumption (source gave no budget; per Decision log).
- Security: no agent may set certified (per RTM Decisions); reviewer id is passed explicitly, never inferred; no credentials read or written.
- Accessibility: N/A — CLI entry point, no UI.
- Observability: each transition prints one line with page id, old status, new status, reviewer and date; each revert prints page id and reason `content changed`.

## Dependencies

- Upstream: CDM-03 via contract `business-page` (`docs/requirements/data.md`) — one page file per rule R01-R12; fields `rule_id, area, rule, rationale, applies_to, domain, status, certification{reviewer, date, decision, reason}`; `status` is `draft | certified`; CDM-03 writes `draft` only. Buildable against stub page files.
- Downstream: none.

## Test mapping

- E2E: NA — CLI over local files; covered by Unit.
- Unit: certify and reject transitions, missing reviewer or reason, content-hash revert on edit, unchanged-stays-certified, non-TTY refusal, unknown page id, list output, untouched-fields invariant.
- Manual: a human runs certify from a terminal on one page and confirms the recorded reviewer, date and decision.

## Clarifications

## Decision log

- 2026-12-15 States: draft -> certified; edit reverts certified to draft; rejection returns to draft with a reason (per user-resolved Q3, RTM Decisions)
- 2026-12-15 Gate mechanism: CLI record; reviewer, date and decision written to the page file; reviewer id passed explicitly (per RTM Decisions)
- 2026-12-15 Ownership: CDM-04 owns the CLI; CDM-03 writes draft only (per business-page contract)
- 2026-12-15 Content hash: sha256 over page content excluding `status` and `certification`, stored in the certification block — assumption, source said "content hash" without algorithm or field name
- 2026-12-15 Revert trigger: evaluated whenever the CLI reads page status (check or list) — assumption, source did not say when detection runs
- 2026-12-15 Human-only enforcement: refuse certify when stdin is not a TTY — assumption, source said no agent may set certified without naming a mechanism
- 2026-12-15 Rejection record: `status` stays `draft`, `decision: rejected`, reason stored in `certification.reason` (per business-page contract fields)
- 2026-12-15 Date format: ISO `YYYY-MM-DD` — assumption, source gave no format
- 2026-12-15 Failure behaviour: non-zero exit and no write on missing reviewer, missing reason, unknown page, or non-TTY certify — assumption, source gave no exit semantics
- 2026-12-15 Performance budget: 2 s for 12 local files — assumption, no source budget
