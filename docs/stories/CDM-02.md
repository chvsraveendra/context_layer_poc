# Story: CDM-02 — Create the Commercial domain and assign pharma.commercial tables

**Epic**: CDM
**Status**: Validated
**Priority**: P1
**Owner**: —
**Updated**: 2026-12-15

## User story

As a Data Engineer, I want the Commercial domain created as a Unity Catalog tag on the `pharma.commercial` schema and its 12 gold tables, backed by a versioned domain definition file, so that the tables are assigned to one governed domain that business pages can register to.

## Acceptance criteria

1. Given the DBX-01 schema and 12 gold tables exist, when the domain command runs, then the schema `pharma.commercial` and each of the 12 gold tables carry UC tag `domain=Commercial`.
2. Given the domain definition file in the repo, when it is read, then it holds the domain name `Commercial`, a description, the member tables, and an owner, and is versioned in git.
3. Given the definition file and the tagged workspace, when the command finishes, then it reports the tagged objects and exits non-zero if any member table in the definition lacks the tag.
4. Given the tags already exist, when the command is run a second time, then the resulting tags are identical and no duplicate or conflicting `domain` tag is created.
5. Given no overrides, when the command runs, then it targets `pharma.commercial`; given a CLI flag or env var for catalog/schema, then the override target is used instead.
6. Given the member table list, when the command runs, then the tables are derived from ontology config (entities with non-null `gold_table`), not a hardcoded list, and the definition file's member tables match them.
7. Given a transient SQL warehouse error, when a statement fails, then it is retried up to the bounded attempt limit with exponential backoff and jitter, then fails with a non-zero exit.
8. Given the command runs, when it connects, then credentials are resolved by env var or profile name; no credential literal appears in code, config, or logs.
9. Given the change is applied, when the repo diff is inspected, then `ontology/commercial/*.json` and `gold_types.py` are unchanged, and no catalog, Genie space, or grant is created.

## Non-functional requirements

- Performance: tagging 1 schema and 12 tables completes in under 60 s — assumption (source gave no budget; per Decision log).
- Reliability: at most 3 attempts per statement, exponential backoff with jitter; 60 s timeout per statement — assumption (source required bounds, gave no values; reuses DBX-02 values; per Decision log). Rerun is idempotent (per RTM Decisions).
- Security: auth by env var or profile name only, never literals; secret scan hooks apply. Synthetic data only (per RTM Decisions).
- Accessibility: N/A — CLI entry point, no UI.
- Observability: per-object log line with object name and tag result; summary count of tagged objects (13 expected = 1 schema + 12 tables, per contract `gold-delta-schema`).

## Dependencies

- Upstream: DBX-01 via contract `gold-delta-schema` (`docs/requirements/data.md`) — location `<catalog>.<schema>.<gold_table>`, 12 managed Delta tables (7 dims, 5 facts). Buildable against a stubbed schema.
- Downstream: CDM-03 via contract `commercial-domain` (`docs/requirements/data.md`) — produced by this story; business pages register to the domain by name `Commercial`. CDM-02 fills the contract's definition file path at plan time.

## Test mapping

- E2E: NA — needs a live workspace; covered by Manual.
- Unit: domain command with mocked SQL connector (tag statements for schema and 12 tables, idempotent rerun, target override, retry, verification exit code); table-list derivation from ontology config; definition file shape and member-table match.
- Manual: run against a real workspace twice and confirm the `domain=Commercial` tag on the schema and all 12 tables in Catalog Explorer.

## Clarifications

## Decision log

- 2026-12-15 Domain meaning: UC tag `domain=Commercial` on schema `pharma.commercial` and its 12 gold tables, plus a versioned domain definition file in the repo; not a catalog, not a Genie space (per user-resolved Q1, RTM Decisions)
- 2026-12-15 Out of scope: no change to `ontology/commercial/*.json` or `gold_types.py`; no grants, Genie config (per RTM Decisions)
- 2026-12-15 Definition file fields: name, description, member tables, owner (per contract `commercial-domain`); file path and format left to CDM-02 plan (per contract)
- 2026-12-15 Target and table set: `pharma.commercial` default, overridable; tables from ontology `gold_table` — assumption, mirrors DBX-02 (same flag/env override pattern; no source for CDM-02)
- 2026-12-15 Mechanism: Python entry point sending Databricks SQL to a SQL warehouse — assumption, consistent with DBX-02; source gave no mechanism
- 2026-12-15 Verification exit code: non-zero on missing tag — assumption, source gave no failure behaviour
- 2026-12-15 Tagging time budget: 60 s — assumption, 13 statements; no source budget
- 2026-12-15 Retry limit: 3 attempts, 60 s statement timeout — assumption, reuses DBX-02 values; source required bounds without values
