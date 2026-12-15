# CDM-02 — Decisions

Decision log for CDM-02 (Commercial domain tag on `pharma.commercial`). PLAN.md §1 points here. Story-level decisions are in `docs/stories/CDM-02.md` § Decision log and are not repeated. Live numbers come from `docs/features/CDM-02/SPIKE.md` once the manual tasks run.

### D-01: Tags applied by SQL `SET TAGS` in a new `domain.py` over the existing Warehouse seam · blast:service · rev:mechanical · adr:—

**Context**: CDM-03 consumes the tag, but the write path is one CLI. `deploy.py` and `load.py` signatures are imported by CDM-01 and DBX-02 and must not change. The SDK 0.176.0 tag API exists but would add a second write path beside the one tested in CDM-01.

**Decision**: New `src/context_layer/commercial/domain.py` with its own `main(argv, env, connect, sleep, rng, clock)`, registered as `context-layer-domain`. It imports `Warehouse`/`LoadWarehouse` (for `query`), `Settings`, `resolve_settings`, `validate_identifier`, `with_retry`, `table_names`, `ConfigError`, `EXIT_*`, `_default_connect` and `load._query`; edits none of them. Exit codes are deploy's: 0, 1, 3, 4. Upgrade path if the spike shows the SQL syntax unusable: the SDK tag API behind the same `apply` function. Reversal is `UNSET TAGS ('domain')` on the 13 objects (tags are metadata), so this stays story-local.

### D-02: Spike first; scratch-only writes before the pre-flight exists; gold writes only after it · blast:feature · rev:mechanical · adr:—

**Context**: The pre-flight privilege method and the tag syntax are fixed by the live spike (C-1), so the spike must precede the pre-flight code, yet the constraint says no tag is written before the fail-closed check exists. A spike on a scratch table cannot be done without a tag write.

**Decision**: T-01 is the only task that writes a tag before the pre-flight exists, and only on a scratch table in a scratch schema, never on a `pharma.commercial` object, and only after explicit user go-ahead. Every task that writes to a gold object (T-11 first apply, T-13 conflict check, T-14 double run) depends on the pre-flight task T-04 and on the live denial test T-10. SQL builders and pre-flight code (T-03, T-04) are written against the syntax recorded in SPIKE.md and `verified-facts.md` only.

### D-03: Pre-flight is fail-closed, residue-free, and reads conflicts in two queries · blast:feature · rev:mechanical · adr:—

**Context**: R-01 (HIGH): APPLY TAG denial is unverified and a probe that sets a tag would itself write. AC 4 needs conflicts detected before any write. Per-object reads would add 13 statements against a 60 s budget.

**Decision**: Order: `ensure_running`; `list_tables` (member table absent exits 3); one `information_schema.schema_tags` and one `information_schema.table_tags` query filtered to key `domain` for conflicts (value other than the definition `name` exits 3, naming object and existing value); then a per-object privilege check (APPLY TAG and USE SCHEMA) by the method the spike fixes (candidate order: grant inspection first; a set-then-unset probe only if the spike shows grant inspection cannot see inherited privileges, and then only with a reserved probe key, never `domain`). Any denial exits 3 with zero `domain` statements issued. No override flag. All denials and conflicts are collected and reported together.

### D-04: 60 s budget: full per-object pre-flight by default, narrowing only if measured over budget; over-budget is a warning · blast:feature · rev:mechanical · adr:—

**Context**: C-3. About 28 statements run in about 32 s at the 1.16 s spike rate and about 76 s at CDM-01's live 2.7 s per statement; the budget is an assumption from the story.

**Decision**: T-05 builds the full per-object pre-flight and a budget check that logs a warning above 60 s and never changes the exit code. T-11 measures the first live run and appends the measured value and chosen option as a new entry. If over 60 s, T-12 narrows the pre-flight privilege check to the schema and first table (CDM-01 pattern); if not, T-12 closes as a no-op with the measured value as the reason. Upgrade path beyond that: raise the budget with evidence, not drop checks.

### D-05: Definition read from `domains/commercial.json` with a strict name regex and a `--definition` flag · blast:feature · rev:mechanical · adr:—

**Context**: AC 9 and CLAUDE.md put ontology config in `ontology/commercial/`, so the file lives in `domains/`. The tag value comes from the file, which makes it an input to SQL. Tests need an alternate definition without editing the committed file.

**Decision**: `DEFINITION_PATH = Path("domains") / "commercial.json"`; `--definition <path>` overrides it (documented in README, not a secret). Exactly four fields (`name`, `description`, `owner`, `member_tables`); `name` must match `^[A-Za-z][A-Za-z0-9_]{0,63}$` unless the spike shows UC rules narrower, in which case the spike's rule wins. `member_tables` must equal `deploy.table_names(ontology)` as sets. `owner` is a non-empty string, never in SQL. Any violation exits 1 before connecting.

### D-06: Read-back is the exit gate; reruns reissue every statement · blast:feature · rev:mechanical · adr:—

**Context**: AC 3 needs 13 of 13 confirmed, and CDM-01 D-06 already chose this shape. `SET TAGS` is an upsert, so reissuing is safe.

**Decision**: After the last statement, one `schema_tags` and one `table_tags` query (filtered to the target catalog/schema and key `domain`). Exit 0 only if all 13 objects show the definition `name`; otherwise exit 3 naming each missing or different object. No skip-if-already-tagged logic.

### D-07: Domain name is two to 64 characters · blast:feature · rev:mechanical · adr:—

**Context**: D-05's regex `{0,63}` accepts a one-letter name, but TC-17 lists `"C"` as invalid. The spike gave no narrower rule.

**Decision**: The definition `name` must match `^[A-Za-z][A-Za-z0-9_]{1,63}$` (fullmatch). This supersedes the `{0,63}` quantifier in D-05.

### D-08: Pre-flight privilege check is read-only: owner or explicit grant · blast:feature · rev:mechanical · adr:—

**Context**: D-02 forbids probe writes before the check. SPIKE.md shows grant views list explicit grants only, and the owner holds APPLY TAG implicitly.

**Decision**: Before any write, for the schema and each of the 12 tables: pass if `current_user()` equals the object's owner (`information_schema.schemata.schema_owner` / `tables.table_owner`), or if `SHOW GRANTS` lists `APPLY TAG` for `current_user()` on that object. The schema also needs `USE SCHEMA` for `current_user()` (owner or grant). Otherwise record a denial and exit 3 with nothing written.

**Correction**: the first wording accepted `APPLY TAG` or `USE SCHEMA` on each object. That passed a user who can read the schema but cannot tag. Corrected before T-04 closed.

**Consequence**: a user whose rights come only from a group is denied even if permitted. This fails closed. Group-inherited grants are unverified until T-10.

### D-09: Keep the full per-object pre-flight; budget stays warn-only · blast:feature · rev:mechanical · adr:—

**Context**: T-11 measured 62.4 s against 60 s (13 tags, owner identity). The conditional T-12 would narrow the pre-flight to the schema plus the first table.

**Decision**: No narrowing. The pre-flight checks every object, and the 60 s budget stays warn-only under D-04. T-12 is not needed.

**Why**: The overrun is 2.4 s. Narrowing would drop per-object privilege checks on 11 tables, and the warehouse enforces privileges per statement only after a write is attempted.
