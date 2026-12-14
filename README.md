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

## Layout

| Path | Purpose |
|---|---|
| `ontology/commercial/entities.json`, `relations.json` | Authored ontology: entities, grains, keys, source columns, measures, relations |
| `ontology/commercial/rules.json`, `qa_checks.json` | Seeded from the workbook (`scripts/seed_commercial_ontology.py`) |
| `src/context_layer/commercial/workbook.py` | Reads the workbook (openpyxl) |
| `src/context_layer/commercial/ontology.py` | Loads and validates the ontology against the workbook |
| `src/context_layer/commercial/qa.py` | QA checks Q01–Q08 as pure functions |
| `src/context_layer/commercial/build.py` | Local batch build: validate, QA gate, write gold CSVs |
| `tests/commercial/` | Unit tests |
| `docs/specs/` | Team specs (Databricks and Python) |
| `docs/adr/` | Architecture decisions |

## Data model

Fact tables keep their own grain and measure basis. Measures from different feeds are never
summed together (rule R01). Facts join only through conformed dimensions (rule R10). The full
rule set is in [docs/specs/databricks/commercial/business-rules.md](docs/specs/databricks/commercial/business-rules.md).

## Known gaps

See ADR-0002 "Flagged gaps" for the current list.
