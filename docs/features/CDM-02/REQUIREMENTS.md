# Feature: CDM-02 — Create the Commercial domain and assign pharma.commercial tables

## Problem
The 12 gold tables in `pharma.commercial` belong to no governed domain. Business pages (CDM-03) cannot register to a `Commercial` domain, and the Commercial analytics lead has no versioned record of what the domain contains or who owns it.

## Outcome
- Schema `pharma.commercial` and its 12 gold tables carry UC tag `domain=Commercial`: 13 tagged objects, confirmed by read-back from `information_schema`.
- `domains/commercial.json` holds name, description, member tables and owner, versioned in git; its member tables equal the ontology-derived gold table list.
- A second run leaves tags identical and exits 0; a missing or conflicting tag exits non-zero.
- `ontology/commercial/*.json` and `gold_types.py` are byte-identical to before; no catalog, Genie space or grant is created.

## Constraints
- Metadata only: no row read or written, no column or type change, no data commit on any gold table.
- Domain is a UC tag, not a catalog and not a Genie space (user-resolved Q1, RTM).
- Definition file lives at `domains/commercial.json`, outside `ontology/commercial/` (AC 9 forbids changes there).
- Owner value `Oleg Zabolotsky` (Commercial analytics lead); governance metadata only, never used in SQL.
- Synthetic data only. Credentials by env var or profile name only; no literal in code, config or logs.
- No signature change in `deploy.py` or `load.py` (CDM-01 and DBX-02 import them).
- Upstream contract `gold-delta-schema` (DBX-01); downstream contract `commercial-domain` (CDM-03), both in `docs/requirements/data.md`.

## Solution sketch
A new CLI module, `src/context_layer/commercial/domain.py`, reads and validates `domains/commercial.json`, checks its member tables against `deploy.table_names(ontology)`, runs a fail-closed pre-flight (privilege and conflicting-tag checks), applies `SET TAGS ('domain' = 'Commercial')` to the schema then each table through the existing `Warehouse` seam with `with_retry`, reads tags back from `information_schema` as the exit gate, and logs one line per object plus a summary count.

## Addressing Research Conditions
- C-1: Live spike before the first apply (`ALTER ... SET TAGS` syntax, tag key/value rules, idempotent re-set, persistence across OPTIMIZE and overwrite, no `DESCRIBE HISTORY` data commit) — Mitigation: a manual spike on a scratch table runs first and is the first plan task; results go to `docs/features/CDM-02/SPIKE.md` and `docs/specs/databricks/verified-facts.md`. The tag SQL builder is written against the verified syntax only. A spike showing tags lost on overwrite is recorded in the README rerun rule (see CDM-02-FR-6); one showing a data commit blocks apply and escalates.
- C-2: Live denial test with an identity lacking APPLY TAG / USE SCHEMA; command must exit 3 and write nothing — Mitigation: CDM-02-FR-3 pre-flight maps denial to `PermanentError` and exits `EXIT_STATEMENT` (3) before the first write; a unit test with a fake warehouse that denies asserts exit 3 and zero tag statements; a manual live denial test (no-APPLY-TAG identity) runs once before the first apply and its evidence is saved in `SPIKE.md`.
- C-3: Measure the live tagging run (about 28 statements) against 60 s; if over, drop the per-object probe after the first object or make the budget warn-only — Mitigation: CDM-02-FR-7 requires a measured full run recorded in `DECISIONS.md`. Default is full per-object pre-flight. If the measured run exceeds 60 s, the pre-flight narrows to the schema and the first table (CDM-01 pattern); the budget stays 60 s and a run over budget logs a warning but does not fail. The chosen option and the measured value are logged before plan approval.
- C-4: Pre-flight conflict check for a pre-existing `domain` tag with a different value (AC 4) — Mitigation: CDM-02-FR-3 reads `information_schema.schema_tags` and `table_tags` before any write; a `domain` tag with a value other than `Commercial` on any member object exits 3, names the object and the existing value (value shown, no credential), and writes nothing. There is no override flag. A unit test seeds a conflicting value.
- C-5: PLAN writes the final definition path into `docs/requirements/data.md` `commercial-domain` — Mitigation: a documentation task updates `definition_file` to `domains/commercial.json` and adds the field list; a contract test asserts the path in `data.md` equals the module constant.
- C-6: PLAN confirms the owner value — Mitigation: confirmed by the project owner: `Oleg Zabolotsky`. Written into `domains/commercial.json`; a unit test asserts the field is a non-empty string.

## Scope
- In: `domain.py` CLI and `context-layer-domain` script entry; `domains/commercial.json`; tag apply on schema and 12 tables; pre-flight privilege and conflict checks; read-back gate; catalog/schema override (flag, then env, then default); unit tests with a fake warehouse; `data.md` contract update; README section; live spike, live denial test and manual double run.
- Out: any change to `ontology/commercial/*.json`, `gold_types.py`, `deploy.py` or `load.py`; catalog, Genie space or grant creation; tag removal or domain rename; a conflict-override flag; the SDK tag API; business page registration (CDM-03).

## Functional requirements

FRs trace 1:1 to story ACs; see `docs/stories/CDM-02.md` for canonical wording.
New impl constraints introduced below (when any):

**CDM-02-FR-1** — Definition file shape  *(extends AC 2 and 6 with: fields, validation, match rule)*

`domains/commercial.json` is a JSON object with exactly `name` (`Commercial`), `description`, `owner` (`Oleg Zabolotsky`) and `member_tables` (list of the 12 gold table names). The module validates it before any SQL: `name` and the tag value must match a strict identifier-style regex; unknown or missing fields exit `EXIT_CONFIG` (1). `member_tables` must equal `deploy.table_names(ontology)` as sets; a mismatch exits 1 and names the extra and missing tables. Tag value comes from `name`, never from a literal in SQL code.

**CDM-02-FR-2** — Tag statement shape  *(extends AC 1 and 4 with: statement form, order, idempotency)*

One statement per object: `ALTER SCHEMA` for the schema first, then `ALTER TABLE` for each member in definition order, each `SET TAGS ('domain' = '<name>')`. Identifiers pass `validate_identifier`; exact syntax is the one verified by the spike (C-1). `SET TAGS` is an upsert, so a rerun with identical values changes nothing.

**CDM-02-FR-3** — Fail-closed pre-flight  *(extends AC 1, 4 and 8 with: checks and exit)*

Before the first tag statement, for the schema and each member table: (a) verify the apply identity holds APPLY TAG and USE SCHEMA, by a method that leaves no tag (fixed by the spike); (b) read the existing `domain` tag. Denial or a `domain` value other than `Commercial` exits `EXIT_STATEMENT` (3) with the object and reason in the report and no write. A member table missing from the schema also exits 3 with nothing written.

**CDM-02-FR-4** — Read-back gate and exit codes  *(extends AC 3 with: query shape, codes)*

After the last statement, run one `information_schema.schema_tags` query and one `information_schema.table_tags` query. The run exits 0 only when all 13 objects show `domain=Commercial`. Any missing or different tag exits 3 and is named in the report. Other codes follow `deploy.py`: config 1, statement failure after retries 3, warehouse start-up failure 4. No new exit codes.

**CDM-02-FR-5** — Module placement and reuse  *(extends AC 5, 7 and 8 with: seam reuse)*

New module `src/context_layer/commercial/domain.py` with argparse, `main(argv) -> int` and `EXIT_*` as in `deploy.py`; script `context-layer-domain` added to `[project.scripts]`. Reuse `Warehouse`, `LoadWarehouse` (for `query()`), `Settings`, `resolve_settings`, `validate_identifier`, `with_retry`, `table_names` and `_query`; do not copy them. Existing tests stay green.

**CDM-02-FR-6** — Rerun rule  *(extends AC 4 with: operational rule)*

The README states that the command must be rerun after any DROP or CREATE OR REPLACE of a `pharma.commercial` table, and, if the spike shows tags are lost on overwrite or OPTIMIZE, after those operations too.

**CDM-02-FR-7** — Measured run  *(extends NFR performance with: evidence)*

The first live run records wall-clock time, statement count and per-statement latency in `SPIKE.md`; the value and the C-3 decision are logged in `DECISIONS.md`.

## Non-functional requirements

- Performance: tagging 1 schema and 12 tables, including pre-flight and read-back (about 28 statements), completes in under 60 s (story budget, assumption logged there). Over budget logs a warning only when C-3 narrows the pre-flight.
- Reliability: at most 3 attempts per statement, exponential backoff with full jitter (base 1 s, cap 8 s per `deploy.py`), 60 s per statement, 300 s warehouse start-up. Per `.claude/rules/performance-baseline.md`: bounded retries and explicit I/O timeouts apply. Rerun is idempotent.
- Security: Per `.claude/rules/security-baseline.md`: applies to the new CLI and its warehouse connection. Feature-specific: only tag value from the validated definition file reaches SQL; logs carry object name, outcome and error class only.
- Accessibility: N/A — CLI entry point, no UI.
- Observability: one log line per object (name, tag result); summary `tagged 13 of 13`; report lists any missing, conflicting or denied object.
- Data volume: 13 tag targets (1 schema, 12 tables); 2 read-back queries.

## Visual spec

Not applicable — `integrations.design = none`; no design provider produces a spec for this project.

## Rollout plan
- **Strategy**: bang-bang
- **Feature flag**: none
- **Backout plan**: `ALTER ... UNSET TAGS ('domain')` on the 13 objects, using the syntax verified by the spike; tags are metadata, so no data or schema change needs reverting. Delete `domains/commercial.json` and the script entry to remove the command.
- **Success signal**: two consecutive manual runs exit 0 and Catalog Explorer shows `domain=Commercial` on the schema and all 12 tables; second-run output reports 13 of 13 with no change.

## Documentation requirements
- **README updates**: `README.md` section for the domain command: flags and env vars for catalog/schema, required privileges (APPLY TAG, USE SCHEMA), definition file path, rerun rule (CDM-02-FR-6), exit codes.
- **Runbook**: none — single CLI, covered by README.
- **API reference**: none — no API. `docs/requirements/data.md` `commercial-domain` is updated with the path and field list (C-5).
- **Inline code comments**: docstrings in `domain.py` for the pre-flight method, the spike-verified tag syntax, and the upgrade path to the SDK tag API if SQL syntax proves unusable.
- **Examples / how-to**: none — README command example suffices.

## Open questions
- None blocking.
- Manual, non-blocking: live tag spike on a scratch table before the first apply (C-1).
- Manual, non-blocking: live denial test with a no-APPLY-TAG identity before the first apply (C-2).
- Manual, non-blocking: measured full tagging run recorded before plan approval (C-3).

Decisions logged in `docs/stories/CDM-02.md` § Decision log.

## Approvals
APPROVE — Oleg Zabolotsky (project owner), plan-requirements gate.
