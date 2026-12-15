# Research: CDM-02 — Create the Commercial domain and assign pharma.commercial tables

**Story**: docs/stories/CDM-02.md (Validated, P1) · **Assessed**: 2026-12-15

## Upstream dependency summary

- Upstream: DBX-01 via contract `gold-delta-schema` (docs/requirements/data.md). **Gate: PASS.** Index `DBX-01`: story=validated, research=complete, research_verdict=GO-WITH-CONDITIONS.
- DBX-01 gold tables are live: DBX-02 validated (`docs/features/DBX-02`), CDM-01 applied comments to `pharma.commercial` (commit 9e38066).
- Downstream: CDM-03 via contract `commercial-domain` (docs/requirements/data.md). CDM-02 fills the definition file path.
- Index `CDM-02`: story=validated, needs_clarification_count=0, phase=story-validated.

## Exploration Log

- `git status --short` → only `docs/activity/activity.jsonl` modified (not source). Repo clean for this assessment.
- `docs/stories/CDM-02.md` → 9 ACs, Clarifications empty, Decision log 8 entries (all assumptions logged, no markers).
- `docs/requirements/data.md:54-64` → `commercial-domain` contract: domain "Commercial", UC tag `domain=Commercial` on schema and 12 tables, definition file path left to CDM-02.
- `docs/requirements/RTM.md:18` → Q1 resolved: tag, not catalog, not Genie space; no ontology or gold_types change.
- `src/context_layer/commercial/deploy.py:30-96` → `Warehouse` protocol (`ensure_running`, `execute`, `list_tables`), `Settings`, `validate_identifier`, `_IDENTIFIER` regex, `table_names(onto)` (ontology-derived 12 gold tables), exit codes 0/1/3/4, `MAX_ATTEMPTS=3`, full-jitter backoff `BACKOFF_CAP_S=8`.
- `deploy.py:194-201` → `gold_entities()`, `table_names()` — reuse for member tables (AC 6), no new derivation.
- `deploy.py:256-275` → `with_retry` retries only `TransientError` (AC 7 satisfied by reuse).
- `deploy.py:372-458` → `SdkWarehouse.execute`/`query`/`_run`: submit with `wait_timeout="0s"`, poll every 2 s, cancel on timeout. Errors mapped to class name only (`_classify`).
- `src/context_layer/commercial/load.py:52` → `LoadWarehouse` adds `query()`. `load.py:329` → `_query(warehouse, sql, timeout)` returns a thunk for `with_retry`.
- `src/context_layer/commercial/comments.py:274-283` → `alter_sql()` pattern: validate identifiers, literal text via `sql_literal`. `comments.py:319-354` → pre-flight probe per table (no-op re-set of one column). `comments.py:402-420` → read-back gate from `information_schema`.
- `ontology/commercial/` → `entities.json`, `offline_columns.json`, `column_comments.json`, `qa_checks.json`, `relations.json`, `rules.json`. AC 9 forbids changing `ontology/commercial/*.json`.
- `.venv/Lib/site-packages/databricks/sdk/service/tags.py` and `catalog.py` → SDK 0.176.0 exposes tag APIs. Not used in the SQL design (see Decision log).
- `pyproject.toml:13` → `databricks-sdk==0.176.0` pinned. No new dependency needed.
- `docs/research/CDM-01.md` and `docs/features/CDM-01/SPIKE.md` → SQL round-trip 1.16 s mean (SDK), cold start 4.4 s, live apply 2.7 s/statement, privilege denial path (R1) untested.
- `docs/specs/databricks/verified-facts.md` → empty. No verified UC tag facts in the repo.
- Open: UC tag key and value character rules, and the exact `APPLY TAG` privilege requirement, are not verified in-repo. Live spike required (see Conditions).

## Pattern map

### Existing code to extend
- `src/context_layer/commercial/deploy.py` — reuse `Warehouse`, `Settings`, `validate_identifier`, `with_retry`, `table_names`, `_default_connect`, exit codes. Do not change existing signatures (CDM-01 and DBX-02 import them).
- `src/context_layer/commercial/load.py` — reuse `_query`, `LoadWarehouse`, `_quote`, `_quote_literal`.
- `pyproject.toml [project.scripts]` — add one entry alongside `context-layer-deploy` / `context-layer-comments`.

### Existing patterns to follow
- Two-part module layout (pure plan, then warehouse steps) from `comments.py:1-22`.
- Pre-flight probe, one statement per object, read-back gate (`comments.py:319-420`).
- Fake warehouse in tests (`tests/commercial/comments_fakes.py`, `load_fakes.py`).
- Logs: object name, outcome, error class only (`deploy.py:285-287`).

### New files to create (best guess)
- `src/context_layer/commercial/domain.py` — definition read/validate, tag SQL builder, apply, read-back, `main()`.
- `domains/commercial.json` — versioned domain definition (see Decision log for path).
- `tests/commercial/test_domain.py`, `test_domain_contract.py` — fakes, idempotency, retry, exit code, definition-vs-ontology match.
- `docs/features/CDM-02/` — created by plan, not here.

### Shared code at risk
- `deploy.py` `Warehouse` protocol and `_IDENTIFIER` — used by CDM-01, DBX-02. No signature change allowed.
- `ontology/commercial/*.json` — shared with build, QA and comments. AC 9 forbids edits.
- `docs/requirements/data.md` — contract text for `commercial-domain` must be updated with the final path at plan time.

### Path choice for the definition file
- CLAUDE.md says ontology config lives in `ontology/commercial/*.json`. AC 9 forbids changing that glob, so the domain file must not sit there.
- Chosen: `domains/commercial.json` (repo root, new directory). Reason: governance metadata, not ontology; keeps AC 9 clean.

### ASCII flow (apply path)

```
domain.json ──validate──► member tables = table_names(ontology)
                                  │
                     check equal? ──no──► exit 1 (nothing written)
                                  │yes
      ensure_running ─► pre-flight SET TAGS no-op probe (schema + 12 tables)
                                  │ denied ──► exit 3, nothing written
                         SET TAGS domain=Commercial (schema, then 12 tables)
                                  │
              read-back: information_schema schema_tags + table_tags
                                  │ missing/mismatch ──► exit 3
                                  ok ──► exit 0
```

## Risk register

| # | Dimension | Severity | Description | Mitigation |
|---|---|---|---|---|
| 1 | Security | HIGH | APPLY TAG privilege unverified. The no-MODIFY identity was never tested (CDM-01 R1 denial path untested). A tag command may run under an identity that can read but not tag, or may fail with an error that looks like a transient one. | Pre-flight probe per object before any write (CDM-01 pattern). Map denial to PermanentError (exit 3, class name only). Run one live denial test with a no-APPLY-TAG identity before the first apply. |
| 2 | Performance | HIGH | Statement count is 13 apply + 13 probe + 2 read-back ≈ 28. CDM-01 live cost was 2.7 s/statement, so ≈ 76 s, above the 60 s budget. At the 1.16 s spike rate it is ≈ 32 s. The budget is an assumption. | Read back in one `information_schema` query per view (2 total). Measure live. If over 60 s, either drop the per-object probe after the first object or record the budget as warn-only (CDM-01 D-03 pattern). Decide in plan. |
| 3 | Domain | MED | Tag key/value character rules and length limits are not verified. A value like `Commercial` is safe, but the definition file is untrusted input if a name is ever read from it. | Validate `name` and tag value against a strict regex before any SQL (same pattern as `_IDENTIFIER`). Verify UC tag limits in the live spike. |
| 4 | Domain | MED | Pre-existing `domain` tags with a different value on a member object. `SET TAGS` overwrites silently. AC 4 requires no conflicting tag. | Pre-flight read of `information_schema` tags. Fail before writing if a different `domain` value exists, unless the plan adds an explicit override flag. |
| 5 | Domain | MED | Tag persistence across table rewrites is unverified. CREATE OR REPLACE TABLE may drop table tags. | Live spike: tag a scratch table, run OPTIMIZE and an overwrite, read back. Keep the command re-runnable (idempotent) so a rerun restores tags. |
| 6 | Integration | LOW | Tag DDL under a scoped identity: the schema tag needs `USE CATALOG`/`USE SCHEMA` as well as APPLY TAG. Missing USE grants surface as a permission error. | Include in the privilege probe. Same mitigation as Risk 1. |
| 7 | Compatibility | LOW | Definition file path is not yet in `data.md`. CDM-03 reads the name only, so a later path change is low-cost. | Update `commercial-domain` in `data.md` with the final path in the plan. |
| 8 | Domain | LOW | Tagging must not alter gold content (AC 9). A tag change could create a Delta history entry. | Read-back row counts and `DESCRIBE HISTORY` version before and after. Assert no data commit. |
| 9 | Dependency | LOW | Shared seam: CDM-01 and DBX-02 import `deploy.py` / `load.py`. A convenience edit there breaks them. | New code only imports; no edits to existing functions. Existing tests must stay green (`uv run pytest tests/commercial`). |

## Clarifications

- None unresolved. Decisions logged below. Open clarifs: **0**.

## Decision log (assumptions logged, not markers)

- 2026-12-15 Mechanism: SQL `ALTER SCHEMA/TABLE ... SET TAGS ('domain' = 'Commercial')` through the existing `Warehouse` seam — assumption; reuses CDM-01 pattern and test fakes. The SDK tag API (`databricks/sdk/service/tags.py`) is the alternative; rejected for now because it would add a second write path.
- 2026-12-15 Definition file path: `domains/commercial.json` — assumption; CLAUDE.md ontology rule and AC 9 forbid placing it under `ontology/commercial/`.
- 2026-12-15 Owner value: `Oleg Zabolotsky` (Commercial analytics lead), confirmed by the project owner. Governance metadata only; it does not drive tagging.
- 2026-12-15 Member tables: `deploy.table_names(ontology)` — no new derivation; matches AC 6.
- 2026-12-15 Idempotency: `SET TAGS` upsert with the same value — assumption; live verification in the spike.
- 2026-12-15 Budget: 60 s total, from the story. Measured risk in Risk 2.

## Score

| Dimension | Weight | Score (0–100) | Weighted | Basis |
|---|---|---|---|---|
| Integration | 25 | 70 | 17.5 | Warehouse seam and SDK live-verified (CDM-01 apply, DBX-02). Tag DDL syntax and APPLY TAG denial unverified. |
| Compatibility | 20 | 85 | 17.0 | Additive metadata only; AC 9 pins ontology and gold_types. Definition path not yet written into `data.md`. |
| Domain | 20 | 70 | 14.0 | Domain meaning resolved (Q1). Open: tag char rules, pre-existing conflicting tags, persistence across rewrites. |
| Performance | 15 | 60 | 9.0 | Budget 60 s set. Estimate ≈ 32 s (spike rate) to ≈ 76 s (live CDM-01 rate) for ≈ 28 statements. Ambiguous. |
| Dependency | 20 | 85 | 17.0 | DBX-01 research complete; gold tables live; no blocking external work. |
| **Total** | 100 | | **74.5** | |

**Total: 75/100 → GO-WITH-CONDITIONS** (74.5 rounded half-up)

## Conditions for GO

- Live spike before the first apply (PLAN task, not a re-assessment): confirm `ALTER ... SET TAGS` syntax, tag key/value rules, idempotent re-set, persistence across OPTIMIZE and overwrite, and no `DESCRIBE HISTORY` data commit.
- Live denial test with an identity lacking APPLY TAG / USE SCHEMA. The command must exit 3 and write nothing (closes CDM-01 R1 for tags).
- Measure the live tagging run (≈ 28 statements). If over 60 s, PLAN must pick: drop per-object probe after the first object, or make the budget warn-only.
- Pre-flight conflict check for pre-existing `domain` tags with a different value (AC 4).
- PLAN writes the final definition path into `docs/requirements/data.md` `commercial-domain`.
- PLAN confirms the owner value (see Decision log).

## Synthesis

GO-WITH-CONDITIONS, 75/100. DBX-01 gate passed and the 12 gold tables are live, so the upstream is ready. The score is held back by three unverified points: the APPLY TAG denial path (never tested), the 60 s budget (about 28 statements, which at the live CDM-01 rate is about 76 s), and the UC tag syntax and rewrite persistence (no in-repo facts). The biggest risk is the privilege denial path, which must fail closed before any write. Next step: run the tag spike (syntax, persistence, denial), then `/arh-plan-requirements CDM-02`. Owner value is logged as an assumption for sign-off.

Open clarifs: **0**.
