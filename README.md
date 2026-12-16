# Context layer: Commercial pharma domain

A Databricks Genie context layer for the Commercial pharma domain. It models synthetic
vendor feeds (IQVIA-style Rx, ESI/Ascent rebates, Optum claims, Caremark coverage) as an
ontology, checks them with QA gates, and serves governed gold tables and metric views to a
Genie Agent.

> All data is synthetic. Names, IDs, values and contracts are invented. Nothing here is a
> vendor schema or a real feed.

## Status

| Area | State |
|---|---|
| Ontology config (`ontology/commercial/`) | Built, validated against the workbook |
| Validation and QA checks Q01–Q08 | Built, tested |
| Local batch build (`context-layer-build`) | Built, tested |
| Databricks bronze/silver/gold pipeline | Not built |
| Metric views | Not built (pending decision, see ADR-0002) |
| Genie Agent | Not built (pending audience and benchmark decisions) |
| Bundle, Terraform, UC grants, scheduler | Not built (pending Terraform state backend, profile) |

Architecture: [docs/adr/0002-system-architecture.md](docs/adr/0002-system-architecture.md).
Domain rules and glossary: [docs/specs/databricks/commercial/](docs/specs/databricks/commercial/).

## Requirements

- Python 3.12 (matches Databricks Runtime 3.12; `requires-python` is `>=3.12,<3.13`)
- [uv](https://docs.astral.sh/uv/) for environment and dependency management

## Quick start

```bash
uv sync                                   # create .venv on Python 3.12, install deps + dev tools
uv run context-layer-build --out out/     # validate, run QA gate, write gold CSVs
uv run pytest                             # tests
```

The build reads `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx` by default.
Pass another workbook as the first argument: `uv run context-layer-build path/to.xlsx --out out/`.

## Quality gates

```bash
uv run ruff check .        # lint
uv run ruff format --check .   # format (drop --check to apply)
uv run mypy               # strict typecheck
uv run pytest             # unit tests
```

CI runs the same four steps on Python 3.12: `.github/workflows/ci.yml`.

## Deploy to Unity Catalog

```bash
uv run context-layer-deploy --profile <cli-profile> --warehouse-id <id>
```

Creates the catalog, the schema and the 12 gold Delta tables with `CREATE ... IF NOT EXISTS`, so
reruns are safe. Table list comes from the ontology; column types from
`src/context_layer/commercial/gold_types.py`. The workbook is not read.

Each setting resolves flag, then env var, then default. An empty value counts as unset.

| Flag | Env var | Default |
|---|---|---|
| `--profile` | `DATABRICKS_CONFIG_PROFILE` | none, required |
| `--warehouse-id` | `CONTEXT_LAYER_WAREHOUSE_ID` | none, required |
| `--catalog` | `CONTEXT_LAYER_CATALOG` | `pharma` |
| `--schema` | `CONTEXT_LAYER_SCHEMA` | `commercial` |
| `--startup-timeout` | `CONTEXT_LAYER_STARTUP_TIMEOUT_S` | `300` seconds |
| `--statement-timeout` | `CONTEXT_LAYER_STATEMENT_TIMEOUT_S` | `60` seconds |
| `--config` | none | `ontology/commercial` |

Auth is a Databricks CLI profile name only. No token or credential is accepted as a flag or env
var, and none is logged. Catalog and schema must match `[A-Za-z_][A-Za-z0-9_]*`. Timeouts must be
whole seconds greater than 0.

| Exit code | Meaning |
|---|---|
| 0 | All objects deployed (created or already present) |
| 1 | Configuration error: missing or invalid setting, unreadable ontology, DDL not buildable, SDK or profile unavailable. Nothing was sent. |
| 4 | Warehouse did not reach RUNNING within the start-up timeout, or could not be started |
| 3 | A statement failed. Stops at the first failure; earlier objects stay created. |

## Load gold tables

```bash
uv run context-layer-load --profile <cli-profile> --warehouse-id <id> --workbook <path/to.xlsx>
```

Run the deploy first. The load validates the ontology config, runs QA checks Q01–Q08 and checks
the offline columns, all before connecting. It then loads the 12 gold tables.

It takes every deploy flag and env var in the table above, plus `--workbook` (default
`data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx`). `--help` shows the deploy text and
does not list `--workbook`. Settings, auth and timeouts behave as for deploy.

Full refresh, not atomic: per table the load runs `TRUNCATE`, then batched `INSERT`. After all
tables load, one `UNION ALL` `COUNT(*)` query reconciles every table against its expected row count.
A failure leaves earlier tables loaded and the failing table empty or partly filled; a rerun converges.

Offline columns are declared in `ontology/commercial/offline_columns.json`. They are not created
by deploy. Add each column to its table manually first. Before any write the load runs one
`information_schema.columns` query over all target tables and exits 1 if a target column is missing.

| Exit code | Meaning |
|---|---|
| 0 | All tables loaded and reconciled |
| 1 | Configuration error: missing or invalid setting, unreadable workbook or ontology, ontology validation error, duplicate join key, or target column missing. Nothing was written. |
| 2 | QA gate failed (Q01–Q08). Nothing was written. |
| 3 | A statement failed (stops at the first failure), or a table's row count did not match after load (every mismatched table is reported). |
| 4 | Warehouse did not reach RUNNING within the start-up timeout, or could not be started |

## Apply column comments

```bash
uv run context-layer-comments --profile <cli-profile> --warehouse-id <id> --workbook <path/to.xlsx>
```

Run the deploy and load first. Sets a Unity Catalog comment on every gold column (the 64 deployed
columns plus the 10 offline columns): 65 from the workbook Data Dictionary and 9 drafted. Drafted
comments start with `[DRAFT - needs review]`; the data steward reviews them in the printed report,
then replaces the draft text in `ontology/commercial/column_comments.json` and reruns. Patient
identifier columns are never commented.

It takes every deploy flag and env var in the deploy table above, including `--catalog` and
`--schema`, plus `--workbook` (default `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx`)
and `--preflight-only`. `--help` does not list `--workbook` or `--preflight-only`. Settings, auth
and timeouts behave as for deploy.

Required grant: the identity needs `MODIFY` on each of the 12 gold tables, or must own them. Before
any comment is written the run re-sets one column's current comment on each table. If any table is
denied, the report names every denied table and the run exits 3 with nothing written.
`--preflight-only` runs every step through this check, prints the report and writes no planned
comment: exit 0 if all 12 tables are modifiable, 3 if not.

After the writes, one `information_schema.columns` query reads every comment back. The run passes
only if each stored comment equals the planned one. Every run reissues all statements, so reruns are
safe and converge.

Rerun apply after any `DROP` or `CREATE OR REPLACE` of a gold table: the recreated table holds no
comments. `TRUNCATE` (used by the load) keeps comments and does not require a rerun. A fresh
`--catalog` or `--schema` override target holds no comments until apply runs against it.

| Exit code | Meaning |
|---|---|
| 0 | All planned comments applied and read back (or `--preflight-only`: all tables modifiable) |
| 1 | Configuration error: missing or invalid setting, unreadable workbook or ontology, dictionary column unmapped or unmatched, target column missing, comment over 64,000 characters. Nothing was written. |
| 3 | A statement failed (stops at the first failure), a table is denied `MODIFY`, or read-back did not match. Denied tables and mismatches are listed in the report. |
| 4 | Warehouse did not reach RUNNING within the start-up timeout, or could not be started |

## Domain command

```bash
uv run context-layer-domain --profile <cli-profile> --warehouse-id <id>
```

Run the deploy first. Tags the schema and its 12 gold tables with `domain=Commercial`, read from
`domains/commercial.json` (domain owner: Oleg Zabolotsky). Every run reissues all tags, so reruns are
safe and converge.

It takes every deploy flag and env var in the deploy table above, including `--catalog`,
`--schema` and `--config`, plus `--definition` (default `domains/commercial.json`). Settings, auth
and timeouts behave as for deploy.

Required grant: the identity needs to own each object, or hold `APPLY TAG` on each object plus
`USE SCHEMA` on the schema. A grant to a group only is denied (fails closed). Before any tag is
written the run checks every object; a denial exits 3 with nothing written.

After the writes, every tag is read back; the run passes only if each stored value is `Commercial`.

Rerun after any `DROP` or `CREATE OR REPLACE` of a gold table: the recreated table holds no tags.
`OPTIMIZE` and overwrite keep tags (`docs/features/CDM-02/SPIKE.md`), so they need no extra rerun.

| Exit code | Meaning |
|---|---|
| 0 | All tags applied and read back |
| 1 | Configuration error: missing or invalid setting, unreadable ontology, or definition name or member mismatch. Nothing was connected or written. |
| 3 | A statement failed, a privilege is denied, a tag conflicts, a gold table is missing, or read-back failed or did not match |
| 4 | Warehouse did not reach RUNNING within the start-up timeout, or could not be started |

## Business pages

```bash
uv run context-layer-pages [--workbook <path/to.xlsx>]
```

Local only; no Databricks connection. Reads the `Integration Rules` sheet and writes one draft
business page per rule R01-R12 to `business-pages/commercial/`. The `domain` value is read from
`domains/commercial.json`.

- `--workbook` defaults to `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx`.
- Validation runs in memory first; on any failure nothing is written.
- Rerunning on an unchanged workbook writes byte-identical files.
- A page is skipped, reported and never overwritten when any of its `certification` `reviewer`, `date`,
  `decision` or `reason` is non-null (reason `certification-present`) or `status` is not `draft` (reason `status:<value>`).
- An unreadable existing page (not valid JSON, not an object, or missing `status` or
  `certification`) fails the run with exit 1.

| Exit code | Meaning |
|---|---|
| 0 | Run completed; the report lists pages written, unchanged and skipped (12 in total) |
| 1 | Configuration or validation error: missing workbook, bad headers or Rule IDs, duplicate ID, not exactly 12 in-scope rules, unreadable domain definition or existing page. Nothing was written. |
| 2 | Usage error: unknown or malformed command-line flag (argparse). Nothing was written. |
| 3 | A page write failed; the run stops and lists the pages already written |

## Layout

| Path | Purpose |
|---|---|
| `ontology/commercial/entities.json`, `relations.json` | Authored ontology: entities, grains, keys, source columns, measures, relations |
| `ontology/commercial/rules.json`, `qa_checks.json` | Seeded from the workbook (`scripts/seed_commercial_ontology.py`) |
| `src/context_layer/commercial/workbook.py` | Reads the workbook (openpyxl) |
| `src/context_layer/commercial/ontology.py` | Loads and validates the ontology against the workbook |
| `src/context_layer/commercial/qa.py` | QA checks Q01–Q08 as pure functions |
| `src/context_layer/commercial/build.py` | Local batch build: validate, QA gate, write gold CSVs |
| `src/context_layer/commercial/pages.py` | Generates the 12 draft business pages from Integration Rules |
| `business-pages/commercial/` | Generated business pages (`context-layer-pages` output) |
| `tests/commercial/` | Unit tests |
| `docs/specs/` | Team specs (Databricks and Python) |
| `docs/adr/` | Architecture decisions |

## Data model

Fact tables keep their own grain and measure basis. Measures from different feeds are never
summed together (rule R01). Facts join only through conformed dimensions (rule R10). The full
rule set is in [docs/specs/databricks/commercial/business-rules.md](docs/specs/databricks/commercial/business-rules.md).

## Known gaps

See ADR-0002 "Flagged gaps" for the current list.
