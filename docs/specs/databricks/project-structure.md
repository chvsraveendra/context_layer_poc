# databricks project structure

<!-- Harness scaffold: STRUCTURE only. Team-owned; `harness generate` never rewrites it. -->
<!-- Data source found locally: data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx. No Databricks code yet. -->
<!-- Bullets tagged [proposed] are not built yet. -->

## Project structure

- [proposed] `databricks.yml` at repo root: targets (dev/prod), catalog variable, jobs and pipeline includes.
- [proposed] `resources/` for job and pipeline YAML.
- [proposed] `src/context_layer/commercial/` for the Commercial transforms, built as a wheel by the bundle.
- [proposed] `ontology/commercial/` for versioned ontology config (see below).
- [proposed] `genie/commercial/` for the Genie Agent definition: instructions, example SQL, table and column comments.
- [proposed] `notebooks/` or `jobs/` for entry points only.
- [proposed] `tests/commercial/` for package unit tests.
- [project-specific] Shared package name: `context_layer` (matches `CLAUDE.md` project name).

## Ontology config (`ontology/commercial/`)

| file | authored or seeded | used by |
|---|---|---|
| `entities.json` | authored: entities, grains, keys, source columns, measures | `ontology.load`, `ontology.validate` |
| `relations.json` | authored: ontology triples (superset of workbook `Ontology Triples`) | `ontology.load`, Genie |
| `rules.json` | seeded from workbook `Integration Rules` (R01–R12) | docs, silver checks |
| `qa_checks.json` | seeded from workbook `QA Checks` (Q01–Q08) | `context_layer.commercial.qa` |

- [project-specific] JSON, not YAML: no YAML dependency is installed, and stdlib `json` suffices.
- [project-specific] Seeded files are written by `scripts/seed_commercial_ontology.py`. The workbook is the source; re-seed when it changes.
- [project-specific] `ontology.validate` cross-checks every config against the workbook: unknown columns and missing triples are errors; uncovered data columns are reported.
- [project-specific] Glossary terms (`commercial/glossary.md`) feed Genie synonyms. They are not copied into code.

## Entry points

- [generic] Job or pipeline notebook → parses widgets/params, calls package transform, writes bronze/silver/gold table. No business logic in cells.
- [generic] Lakeflow Spark Declarative Pipeline definition → declares bronze/silver/gold datasets for ingestion and conformance.
- [generic] DAB `databricks.yml` → declares targets (dev/prod), bundle variables, and the jobs/pipelines to deploy.
- [project-specific] Genie Agent / metric view definition → exposes gold objects only to consumers.

BAD:
```python
# notebooks/load_commercial.py
df = spark.table("bronze.commercial_rx_raw")
df = df.groupBy("territory_id").sum("TRx_Est")
df.write.saveAsTable("gold.commercial_rx_metrics")
```

GOOD:
```python
# notebooks/load_commercial.py
from context_layer.commercial.gold import build_rx_metrics

rx = spark.table("silver.commercial_rx_fact")  # entry point owns table I/O
build_rx_metrics(rx).write.mode("overwrite").saveAsTable("gold.commercial_rx_metrics")
```

## Where things live

| folder | owns | add a new … here |
|---|---|---|
| `src/context_layer/commercial/` | transform functions, QA check functions, shared helpers | pure DataFrame-in/DataFrame-out function |
| `notebooks/` or `jobs/` | entry points: params, I/O, call package | thin job or pipeline entry file |
| `resources/` | DAB job and pipeline YAML | new job or pipeline definition |
| `ontology/commercial/` | versioned ontology config | new entity, triple, mapping row, rule or QA check |
| `genie/commercial/` | Genie Agent instructions, example SQL | new example question or instruction |
| `tests/commercial/` | pytest unit tests for the package | test for a new transform or QA check |
| `docs/specs/databricks/commercial/` | domain spec pages | new term, rule or entity definition |
