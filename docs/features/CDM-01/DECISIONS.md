# CDM-01 — Decisions

Decision log for CDM-01 (apply Data Dictionary column comments to `pharma.commercial`). PLAN.md §1 points here. Story-level decisions are in `docs/stories/CDM-01.md` § Decision log and are not repeated. Spike numbers come from `docs/features/CDM-01/SPIKE.md`.

### D-01: ALTERs live in a new `comments.py`, reusing the DBX-01/02 seam by import · blast:service · rev:mechanical · adr:—

**Context**: ADR-0005 limits `load.py` to TRUNCATE + INSERT, and `deploy.py` behaviour must not change (PRD Out of scope). The comment apply needs the same settings, retry, timeouts, SDK adapter and exit codes.

**Decision**: New module `src/context_layer/commercial/comments.py` with its own `main`, registered as `context-layer-comments` in `pyproject.toml [project.scripts]`. It imports `with_retry`, `validate_identifier`, `resolve_settings`, `ConfigError` and the `EXIT_*` values from `deploy`, `sql_literal` from `load`, `PATIENT_COLUMNS` from `qa`, and uses `load.LoadWarehouse` (Warehouse + `query`) as the seam type. `backoff_delay` is reached through `with_retry`, never redefined. No new exit code: 0 ok, 1 config (incl. unmapped, unmatched or missing column), 3 statement, privilege or read-back failure, 4 warehouse start-up. `load.py` and `deploy.py` are not edited. Cross-module use of the private helpers `load._workbook_arg`, `load._quote`, `load._quote_literal`, `load._query` and `deploy._describe` follows the existing precedent (`load.py` calls `deploy._describe`); making them public is a rename outside this story.

### D-02: One ALTER per column, 74 statements; comment length guard at 64,000 chars · blast:feature · rev:mechanical · adr:—

**Context**: Spike (TC-27, c): multi-clause `ALTER COLUMN a COMMENT .., ALTER COLUMN b COMMENT ..` is a syntax error; two single statements work. Spike (d): 64,000 chars accepted and stored in full, 128,000 rejected, so the true limit lies between them. Dictionary maximum is 74 chars.

**Decision**: Statement shape is `ALTER TABLE `cat`.`schema`.`table` ALTER COLUMN `col` COMMENT '<sql_literal>'`, one per planned column (64 gold + 10 offline = 74). The plan rejects any comment over `MAX_COMMENT_CHARS = 64_000` with exit 1 before any write (the proven-safe value, not the unknown true limit). Docstring in `comments.py` states the limit and the upgrade path: if Databricks adds multi-clause ALTER, batch per table (12 statements).

### D-03: Apply budget 120 s, set by the spike; projection includes the pre-flight probes · blast:feature · rev:mechanical · adr:—

**Context**: Story assumption is 120 s (no source value); PRD C-2 requires the budget from measurement. Spike: ALTER via SDK n=10 min 1.00 s, median 1.14 s, max 1.59 s, mean 1.16 s (CLI path ~3.5 s is not the production path); cold start STOPPED to RUNNING 4.4 s. SPIKE.md projected ~92 s with a ~2 s pre-flight; D-04 makes the pre-flight 12 per-table statements, which changes the projection.

**Decision**: Budget is `APPLY_BUDGET_S = 120`. Projection: 74 x 1.16 s = 86 s apply, 12 x 1.16 s = 14 s probes, 4.4 s cold start, about 2.4 s for two `information_schema` queries (not measured; assumed at one round-trip each), total about 107 s, margin about 13 s (11%). The run logs elapsed time and warns when it exceeds the budget; it never aborts mid-apply (a partial apply is worse than a slow one). The projection is not a full-run measurement: T-10 measures the first real apply. If the measured run exceeds 120 s, upgrade path in order: bounded concurrency across tables, then raise the budget by a new decision. TC-21 guards statement count (74 apply + 12 probes) on a virtual clock using the spike latencies.

### D-04: Pre-flight is a per-table no-op ALTER, not SHOW GRANTS · blast:feature · rev:mechanical · adr:—

**Context**: PRD C-1 allows SHOW GRANTS or a no-op ALTER. Spike (TC-26, partial): `SHOW GRANTS ON TABLE pharma.commercial.commercial_rx_fact` returned no explicit grants and `DESCRIBE DETAIL` returned no owner, so grants output cannot prove ownership-derived or inherited MODIFY. The no-MODIFY identity was not available, so the denial path is untested.

**Decision**: After the warehouse is running and the column check passes, for each of the 12 tables the run re-sets the first planned column to its current comment (read in the column check; `''` when none). A PermanentError or exhausted TransientError marks the table denied. All 12 are probed, every denied table is named in the report with `MODIFY (or ownership) required`, and the run exits 3 before any planned comment is written. The statement text cannot tell a privilege denial from another permanent rejection, so the report names the required privilege and the error class only. Residual risks recorded in PLAN §6 and closed by T-09: a probe on a column with no comment may store `''` instead of NULL (expected to display as no comment, unverified), and the denial path and table ownership are unverified until a no-MODIFY identity runs it.

### D-05: Dataset-to-table mapping and draft texts in `ontology/commercial/column_comments.json`, read by `comments.py` · blast:feature · rev:mechanical · adr:—

**Context**: CLAUDE.md: ontology config lives under `ontology/commercial/*.json`, transforms never hard-code it. The dataset-to-table mapping (story Decision log) is config too. `ontology.load()` is shared by build, deploy and load, and ADR-0006 notes it reads named files only; making `column_comments.json` required there would break those commands if it were missing.

**Decision**: One file with `dataset_tables` (7 datasets; Caremark Sample maps to coverage and utilization facts) and `drafts` (9 entries: table, column, text without prefix). `comments.py` reads it with its own named read from `settings.config_dir`; `ontology.py` is not modified. Code prepends `DRAFT_PREFIX`. A draft is used only for a target column with no dictionary row; if a dictionary row exists it wins. A draft naming a table or column outside the target set is a config error (exit 1). Target columns per table are `GOLD_TYPES` columns plus `ontology.load(...).offline_columns` for that table.

### D-06: Read-back is the apply gate; reruns reissue every statement · blast:feature · rev:mechanical · adr:—

**Context**: PRD FR-2 makes read-back from `information_schema.columns` the gate. A rerun that skipped columns already holding the planned comment would save about 1 s per skipped column but add a branch and hide drift.

**Decision**: After the last ALTER one query returns `table_name, column_name, comment` for the 12 tables. The run passes only when every planned comment equals the stored one and no dictionary-sourced stored comment starts with `[DRAFT - needs review]`; any mismatch is named in the report (table, column, expected, stored) and exits 3. The same query shape, run before the probes, supplies the missing-column check (exit 1) and the probe comment values. Every run reissues all 74 ALTERs; idempotence comes from identical statements, not from skipping. Limit: if a rerun budget matters, skip columns whose stored comment already equals the plan.

### D-07: `--preflight-only` flag so the live privilege gate runs without applying · blast:feature · rev:mechanical · adr:—

**Context**: The spike left the privilege path unverified (D-04). PRD rollout says the first real apply must follow a live check; TC-26 needs a no-MODIFY identity run that writes nothing. Without a flag the only way to run the check is a full apply.

**Decision**: `comments.py` owns `--preflight-only` (parsed before `deploy.resolve_settings`, as `load.py` does for `--workbook`). It runs every step through the probes, prints the report, and exits 0 (all 12 tables modifiable) or 3 (denied) without issuing a planned ALTER. T-09 runs it live with a no-MODIFY and a MODIFY identity before T-10's first real apply.

### D-08: Apply order, report and exit-code routing · blast:feature · rev:mechanical · adr:—

**Context**: Several failure kinds must write nothing (unmapped, missing, too long, denied) and each maps to an existing exit code.

**Decision**: `main` order, each step stopping the run: settings, workbook, config and ontology read (1) -> plan: patient skip, dictionary match, drafts, unmapped, unmatched dictionary rows, length guard (1, nothing connected) -> connect, `ensure_running` (4) -> column check query (3 on query failure; 1 on missing columns) -> per-table probes (3) -> 74 ALTERs in table order, stopping at the first failure after retries (3) -> read-back (3 on mismatch or failed query) -> report. The report prints to stdout on every path that reached the plan, with sections: dictionary-sourced, drafted, skipped patient columns, unmapped columns, unmatched dictionary rows, missing columns, privilege denials, read-back mismatches. Logs carry counts and identifiers only, one line per table (`commented`, `drafted`, `failed`), never definition text; definition text appears only in the report.

### D-09: ADR-0001 package-manager line is stale; flagged, not edited · blast:service · rev:mechanical · adr:—

**Context**: ADR-0001 states "no `pyproject.toml`; test runner `unittest`", but `pyproject.toml` (hatchling, uv, pytest, ruff, mypy) and `docs/config/project-commands.yaml` exist and every command in this plan uses them. The instruction for this run is to leave ADR-0001 unchanged.

**Decision**: CDM-01 plans against the real tooling (`uv run pytest`, `uv run mypy`, `uv run ruff check .`), not the ADR text. This is a decision-promotion item for the project owner: the ADR is project-wide, so a superseding ADR (not an in-place edit) should record the tooling; it is not authored here because ADR-0001's Deciders field is open and the instruction forbids editing it. Logged `service` because the drift is documentation only and does not change this story's code; the owner may re-rate it.

### D-10: ESI Illustrative_Rebate_USD resolves through the ontology measure source · blast:feature · rev:mechanical · adr:—

**Context**: FR-5 plain lowercase match leaves the ESI row `Illustrative_Rebate_USD` unmatched (exit 1) and its target uncommented, so the 65 dictionary comments would not be reached.

**Decision**: comments.build_plan resolves that row through the ontology measure source (entities.json: `ESI Ascent Sample.Illustrative_Rebate_USD` → `rebate_amount_usd`). All other columns use the lowercased-name match.

**Blast radius**: comments.build_plan only. Reversible by removing the ontology lookup.

### D-11: Accept the 201 s live apply as a one-off · blast:service · rev:mechanical · adr:—

**Context**: The live apply on pharma.commercial took 201.2 s for 74 statements, against the 120 s budget (spike projected ~86 s). Exit 0, 0 read-back mismatches.

**Decision**: Accept the 201.2 s run as a one-off. The apply is not on the refresh path. The 120 s value stays as the APPLY_BUDGET_S warning threshold; the code still warns and never aborts on time.

**Blast radius**: none on code. Re-measure before any re-apply that is run on a schedule.

