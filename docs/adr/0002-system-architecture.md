# ADR-0002: System architecture

- Status: Accepted (items marked Proposed / [NEEDS CLARIFICATION] are unsettled)
- Date: 2026-12-14
- Deciders: TBD (project owner)

## Context

Brownfield. Commercial-domain code exists (`src/context_layer/commercial/`, `scripts/seed_commercial_ontology.py`, `ontology/commercial/`). Goal: a Databricks Genie context layer over a data model and synthetic data. Stack: ADR-0001. Layer rules: `docs/specs/databricks/architecture.md`.

## Decision

| Dimension | Decision |
|---|---|
| Runtime & delivery | Local Python 3.12 CLI for batch build; Databricks workspace runtime. Deployment: Databricks Asset Bundles (DABs) for project resources, coupled with Terraform (`databricks` provider) for governance and identity. Boundary [Decided]: Terraform owns catalog, schemas, UC grants, service principals, and external locations. DABs owns jobs, pipelines, volumes (in Terraform-owned schemas), apps, dashboards. Metric views [Proposed]: committed `CREATE … WITH METRICS` SQL run by a bundle-managed SQL job; grants via Terraform if supported. Genie Agent [Proposed]: versioned `genie/commercial/genie_agent.json` deployed by a bundle job (create or update per target, space ID kept out of git); not a Terraform resource. Coupling: Terraform outputs (catalog, schema, service principal id) feed bundle variables (`var.catalog`, `var.schema`, `run_as`) per target. |
| State & data | Unity Catalog gold tables / metric views are the consumer surface. Authored model is versioned JSON under `ontology/commercial/`. |
| Interfaces & contracts | Genie space consumes gold objects only. Ontology JSON (entities, relations, rules, qa_checks) is the contract between config and pipeline. |
| Execution model | Batch, manual or scheduled. No streaming. Schedule [NEEDS CLARIFICATION]. |
| Trust & access | Synthetic data only. UC grants gate access. Patient-identifier column guard in `qa.py`. |
| Operability | QA checks Q01-Q08 return Failure records (empty list = pass); the local build refuses to write output when any fail. Q04 compares rebate to units × rate at cent precision. Explicit I/O timeouts and bounded retries per `.claude/rules/performance-baseline.md`. |
| Toolchain | Python 3.12 (`requires-python >=3.12,<3.13`). uv manages the environment and lockfile (`uv.lock`). Ruff for lint and format; strict mypy for typecheck; pytest for tests. Config in `pyproject.toml`. CI: `.github/workflows/ci.yml`. |

## Consequences

- Positive: config-driven model; QA gate before gold; no streaming complexity; one command runs every gate.
- Negative: no deployment or scheduling definition in the repo; UC grants not codified; retry/timeout behaviour is a rule, not yet verified in code.
- Reversible? Yes. Execution model and deployment can change by superseding this ADR; ontology JSON contract is the costly part to change.

## Gaps resolved

- `README.md` added (scope, status, quick start, layout).
- `pyproject.toml` added. `openpyxl>=3.1` declared; dev group holds pytest, ruff, mypy, types-openpyxl.
- `.venv` rebuilt on Python 3.12.16 (uv). The Python 3.15 venv is kept at `.venv.py315.bak` until you confirm deletion.
- Lint, format and typecheck configured (ruff, strict mypy). `docs/config/project-commands.yaml` filled in; it had `TODO` placeholders, which made the post-edit typecheck hook fail.
- `tests/__init__.py` added. `uv run pytest` discovers and passes 17 tests.
- Local batch build implemented: `context-layer-build` validates the ontology, runs the QA gate, and writes gold CSVs plus `build_report.json`. It writes nothing unless both gates pass.
- Q04 compares at cent precision. The 0.02 USD tolerance is removed. The workbook's "=" is read as cent-level equality.
- CI: `.github/workflows/ci.yml` runs `uv sync --locked`, ruff check, ruff format check, mypy, pytest, and the build on Python 3.12. The `harness-gates.yml` Python pin moved from 3.11 to 3.12.

## Gaps still open

- Bronze/silver/gold pipeline on Databricks (Spark) is not built. The local build is the only transform.
- No bundle or job definition, no Terraform configuration, no UC grants, no scheduler. Blocked on: Terraform state backend (decision), and a valid Databricks profile (`db-agen` reports not valid; re-authenticate).
- Genie and metric-view deployment mechanisms (above) are unverified against the bundle reference, which lists no native Genie or metric-view resource. Verify the bundle SQL and job YAML before writing it. Terraform support for metric-view grants is unverified.
- Deploy order [Proposed]: Terraform (catalog, schemas, grants, service principal) → `bundle deploy` → pipeline run (gold populated) → metric-view job → Genie job.
- Terraform state location and backend are undecided; required before the first `terraform apply`.
- `harness-gates.yml` "Install the Harness CLI" step still exits 1 (unfilled TODO). Install method is a per-project decision: git ref, internal index, or wheel. `harness-2.1.0-py3-none-any.whl` at the repo root is untracked.
- Genie Agent not created. Needs audience, benchmark intent, and the metric-view-first decision.

### Open items from Phase 6 deep scan

Open items, not verified facts.

- `pyproject.toml`, requirements, `README.md`; `openpyxl` declared nowhere. Status: resolved (see Gaps resolved).
- `harness-gates.yml`: the "Install the Harness CLI" step exits 1 until filled, so every PR fails. Status: open (per-project decision).
- CI pins Python 3.11 (`harness-gates.yml`); declared stack is 3.12. No CI test or lint job. Status: resolved (3.12 pin; `ci.yml` adds lint, typecheck, test, build).
- `.venv` was Python 3.15 (`cpython-315` pyc files); tests passed on 3.15, not 3.12. Status: resolved (`.venv` on 3.12.16; tests pass on 3.12).
- Q04 was described as exact equality in `qa_checks.json`, but `qa.py` used a 0.02 USD tolerance. Status: resolved (cent-level equality in `qa.py`).
- All 8 QA checks are labelled "Pass by construction" in `qa_checks.json`; this says nothing about real data. Status: resolved for this build: the label is the workbook's and is not evidence. `qa.run_all` runs at every build and blocks output on failure. Real feeds will need their own evidence.
