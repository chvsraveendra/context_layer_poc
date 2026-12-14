# databricks architecture

<!-- Harness scaffold: STRUCTURE only. Team-owned; `harness generate` never rewrites it. -->

## Scope

- [project-specific] Domain: **Commercial** (pharma commercial analytics). Domain pages: `docs/specs/databricks/commercial/` (ontology, business rules, glossary).
- [project-specific] Source: `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx`. All records are synthetic.
- [project-specific] Outcome: a context-serving agent, a Genie Agent (formerly Genie Space) over the Commercial ontology. It answers with governed definitions, measure bases and guardrails.

## Layers

| layer | schema | tables | role |
|---|---|---|---|
| source | `data/*.xlsx` (landed to a UC volume) | 4 feed sheets + 3 master sheets | vendor-shaped input |
| bronze | `bronze` | `commercial_<sheet>` (7 tables) | raw copy + `source_file`, `ingest_ts`; no edits |
| silver | `silver` | conformed dims `commercial_{product,territory,plan,hcp,formulary,pbm_contract,reporting_period}`; cleaned facts `commercial_{rx,rebate,claims,coverage,utilization}_fact` | crosswalks (R02), QA checks (Q01–Q08), period alignment (R03) |
| gold | `gold` | facts and dims as above, with `source_family`, `measure_basis`; metric views `commercial_{rx,rebate,claims,formulary}_metrics` | consumer-facing; Genie metadata lives here only |

- [project-specific] Table names: `<catalog>.<layer>.commercial_<entity>`. Catalog is a bundle variable, never hard-coded.

## Layering & dependency rules

- [generic] A layer reads only from the layer directly below it. Skipping a layer is forbidden.
- [generic] Consumers read gold tables or metric views only, via Unity Catalog grants. Raw source and bronze tables are never exposed to consumers.
- [generic] Transform functions take and return DataFrames and take the SparkSession as a parameter. They do not call `dbutils` or create sessions, so they stay unit-testable without a workspace.
- [generic] Table I/O lives only in job or pipeline entry points. Transform modules do not read or write tables themselves.
- [generic] Shared logic ships as a versioned Python package built by the bundle. Notebooks and jobs import it. Notebooks do not `%run` each other or import sibling notebook files.
- [generic] Notebooks are entry points only: parse parameters, call the package, write tables. No business logic lives in notebook cells.
- [generic] Unity Catalog is the access-control boundary. Shared code references `catalog.schema.table` names, not hard-coded `/Volumes/...` or `dbfs:/` paths.
- [project-specific] Ontology config is versioned under `ontology/commercial/` and read at runtime by the pipeline. Entities, triples, source mapping, rules and QA checks are not hard-coded into transforms (see `commercial/ontology.md`, `commercial/business-rules.md`).
- [project-specific] Measure families do not mix. Rx estimates, claims, rebate units, utilization units and coverage are separate facts (R01).
- [project-specific] Fact tables are never joined directly at different grains. Aggregate each fact to Plan × Product × Month, then join via conformed dims (R10).
- [generic] Genie semantic metadata (table and column comments, instructions, example SQL) is defined on gold objects only, so the agent's vocabulary matches the governed model.

## Forbidden cross-layer calls

- [generic] Consumer → bronze or silver direct reads.
- [generic] Gold or silver code that calls `spark.table` on a layer more than one step below it.
- [generic] Package code that imports from notebooks or entry-point modules (creates cycles and breaks testing).
- [generic] Transform code that reads `dbutils.secrets` or environment variables directly. Config is passed in by the entry point.
- [project-specific] Genie Agent or metric view that sums across measure families (R01).
- [project-specific] Any join of two fact tables without a conformed dim in between (R10).

BAD (illustrative; no project file verified):
```python
# gold/revenue.py
orders = spark.table("bronze.commercial_rx_raw")  # skips silver
revenue = orders.groupBy("region").sum("TRx_Est")
```

GOOD (illustrative; no project file verified):
```python
# gold/rx.py
def build_rx_metrics(rx_silver: DataFrame) -> DataFrame:
    return rx_silver.groupBy("product_id", "territory_id", "reporting_month").agg(
        F.sum("TRx_Est").alias("trx_est"), F.sum("NRx_Est").alias("nrx_est")
    )
```
