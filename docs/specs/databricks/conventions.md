# databricks conventions

<!-- Harness scaffold: STRUCTURE only. Team-owned; `harness generate` never rewrites it. -->
<!-- A section that outgrows this file can move to its own file under docs/specs/ — add -->
<!-- a docs/specs/specs.json entry for it. Domain rules: docs/specs/databricks/commercial/. -->

## Idioms

- [generic] Tables are three-part `catalog.schema.table` names; encode the layer in the schema (`bronze`, `silver`, `gold`).
- [project-specific] Table names: `commercial_<entity>`, snake_case. Fact tables end in `_fact`; metric views end in `_metrics`.
- [generic] Transform functions are `DataFrame -> DataFrame`, take `spark` as a parameter, and do no table I/O (see `docs/specs/databricks/architecture.md`).
- [generic] Notebooks are entry points only: read `dbutils.widgets`, call the shared package, write tables.
- [generic] Shared logic ships as a versioned package; notebooks import it. No `%run` and no sibling-notebook imports.
- [generic] Column names are snake_case; every derived column gets an explicit `.alias()`. No positional column references.
- [project-specific] Every measure column name carries its basis: `trx_est`, `nrx_est`, `paid_claims`, `eligible_units`, `rebate_amount_usd`. Never a bare `units` or `amount`.
- [project-specific] Every fact carries `source_family`, `feed_archetype`, `measure_basis`, `reporting_month`.

## Error handling

- [generic] Fail the run on bad input: raise, do not write partial output. In pipelines, use expectations that fail the update.
- [generic] No swallowed exceptions. Add context and re-raise with `raise ... from err`.
- [generic] A failed run must raise. Do not call `dbutils.notebook.exit` with a success-looking value on error.
- [generic] Consumers see only governed gold-layer errors. Stack traces stay in job run logs.
- [project-specific] QA check failures (Q01–Q08) fail the silver update. Row-level quarantine only where `commercial/business-rules.md` says so.

## Anti-patterns

- [generic] Hard-coded `/Volumes/...` or `dbfs:/` paths in shared code (violates `docs/specs/databricks/architecture.md`).
- [project-specific] `harness.yaml:12` lists `/Volumes/workspace/default/docs` as a stack path. It is config only and must not leak into shared code.
- [generic] `collect()` or `toPandas()` on unbounded tables (violates `.claude/rules/performance-baseline.md`, "no unbounded fan-out reads").
- [generic] `SELECT *` written into gold tables; the schema becomes implicit and breaks Genie metadata.
- [generic] Literal credentials in notebooks or code (blocked by `hooks/pre-write-secret-scan.mjs`).
- [project-specific] Summing NRx/TRx, paid claims, utilization units, eligible units or rebate amounts across families (R01). Summing ESI and Caremark rebates together.
- [project-specific] Treating `Synthetic_HCP_ID` as an NPI, or joining it to external provider data.
- [project-specific] Hard-coding a synthetic ID (`PRD001`, `PL001`) in transform logic. Use crosswalks from ontology config.

## Examples

BAD (illustrative; no project file verified):
```python
df = spark.read.format("delta").load("/Volumes/workspace/default/docs/orders")
try:
    write_gold(df)
except Exception:
    pass
```

GOOD (illustrative; no project file verified):
```python
df = spark.table("workspace.silver.commercial_rx_fact")  # UC name, not a path
try:
    write_gold(df)
except Exception as err:
    raise RuntimeError("gold write failed") from err
```

## References

- [project-specific] Project goal: Genie Agent over the Commercial ontology, built from the data model and synthetic data (see `CLAUDE.md`).
- [project-specific] Stack declared as `databricks` (see `harness.yaml:9`).
- [generic] Layering and forbidden calls: `docs/specs/databricks/architecture.md`.
- [project-specific] Domain rules, glossary and ontology: `docs/specs/databricks/commercial/`.
- [project-specific] Secrets referenced by name, never by value (see `.claude/rules/governance-deny-set.md`).

## Security (stack-specific)

- [generic] Access is governed by Unity Catalog grants only. No application-level ACL workarounds.
- [generic] Read secrets with `dbutils.secrets.get(scope, key)` in entry points only; pass the value down, never log it.
- [project-specific] Secrets are referenced by env var or secret-manager key, never by value (see `.claude/rules/governance-deny-set.md`).
- [generic] Row and column restrictions use UC row filters and column masks, not Python-side filtering.
- [project-specific] Patient-identifier columns are rejected at ingest (Q08, R07). The workbook has none.

## Data access & migrations

- [generic] Consumers read gold tables or metric views only (see `docs/specs/databricks/architecture.md`).
- [generic] One table write is one Delta transaction. Multi-table consistency is not guaranteed; document it in the job.
- [generic] Re-runnable jobs write idempotently: MERGE on the business key or overwrite a partition. No bare `append`.
- [generic] Table and column comments are Genie metadata; define them on gold objects only. Every gold comment states grain and measure basis.
- [generic] Migration tool: none declared in this repo. Record it here once chosen.

## Logging, config & observability

- [generic] Config enters through entry-point parameters or widgets. Transform code never reads env vars or `dbutils.secrets`.
- [generic] Log with the Python `logging` module and include the job run id. No `print` in package code.
- [generic] Env var names are UPPER_SNAKE_CASE. None are declared in this repo yet.

## Dependency, build & CI

- [project-specific] Python 3.12 is declared (see `CLAUDE.md`).
- [generic] The shared package is built as a versioned wheel by the bundle; pin its version per release.
- [generic] Package manager and lockfile policy: none declared in this repo. Record them here once chosen.
