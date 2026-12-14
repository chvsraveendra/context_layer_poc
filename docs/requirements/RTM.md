# Requirements Traceability Matrix
Source hash: fe00a3ab7299

| ID | Title | Type | Parent | Pri | Size | Depends-on | Contract | Source | Tracker | Status |
|----|-------|------|--------|-----|------|------------|----------|--------|---------|--------|
| DBX | Databricks deploy and load | Epic | — | — | — | — | — | raw text | — | — |
| DBX-01 | Deploy UC catalog, schema and Delta tables from ontology | Story | DBX | P1 | M | — | gold-delta-schema | raw text | — | validated |
| DBX-02 | Load workbook sample data into Delta tables (QA-gated, idempotent) | Story | DBX | P1 | M | DBX-01 | gold-delta-schema | raw text | — | validated |

## Decisions
```yaml
- 2026-12-14 table set: the 12 ontology entities with a gold_table (7 dims, 5 facts) — each has rows in a data sheet (verified in entities.json sources). AllFacts (kind meta, gold_table null) is excluded; non-data sheets (START HERE, Dashboard, Data Dictionary, QA Checks, etc.) get no tables. Table list is derived from ontology config at deploy time, not hardcoded.
- 2026-12-14 table shape: columns/names identical to build.project() output (lowercase dim columns, fact measures, facts carry source_sheet) so Delta and CSV gold agree; reuse project(), do not reimplement.
- 2026-12-14 naming: table names = commercial_* gold_table names; catalog and schema default to pharma.commercial (user-resolved), overridable by CLI flag or env var.
- 2026-12-14 UC targets: catalog/schema created IF NOT EXISTS; tables are managed Delta in UC; no external locations or storage creds.
- 2026-12-14 load mechanism: Python entry point (extends context-layer-build or sibling) uses Databricks SQL statements/connector with batched INSERT of gold rows; Spark not required, runs from a laptop/CI against a SQL warehouse (user-resolved: not a Databricks job or notebook). Auth via env/profile by name only, never literals. Bounded retries with backoff, explicit timeouts.
- 2026-12-14 idempotent reload: CREATE TABLE IF NOT EXISTS for deploy; load = full refresh per table (user-resolved; TRUNCATE/INSERT OVERWRITE) so reruns converge and give the same result; dataset is small (~380 sample rows).
- 2026-12-14 gating: load reuses ontology.validate + qa.run_all (Q01-Q08, rebates at cent precision); QA failure -> nothing loaded, same exit codes as build.
- 2026-12-14 verification: load ends with per-table row-count reconciliation vs the gold projection.
- 2026-12-14 split rationale (vertical-slice test): DBX-01 (DDL/schema deploy, runs and is testable with zero data) and DBX-02 (data load, reads + gates workbook) own distinct mechanisms and Data Engineers run deploy without load; DBX-02 builds against the frozen gold-delta-schema contract, so P1 dependency is contract-only.
- 2026-12-14 deploy profile: Databricks CLI profile `lifesciences` (user-chosen; `db-agen` is invalid). Target workspace dbc-d8ff717d-de76. Profile is passed by name, never a token literal.
- 2026-12-14 catalog target: `pharma` created by the user in the UI (Default Storage); schema `pharma.commercial` created via CLI. Replaces `workspace.default` as the deploy target.
- 2026-12-14 out of scope: bronze/silver layers, Genie space, UC comments/PK-FK constraints, grants (README lists pipeline/Genie as not built).
```
