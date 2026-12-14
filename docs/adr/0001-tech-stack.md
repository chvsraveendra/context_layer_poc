# ADR-0001: Tech stack

- Status: Accepted
- Date: 2026-12-14
- Deciders: TBD (project owner)

## Context

Brownfield: `commercial` domain code (ontology, QA checks, workbook loader) already exists under `src/context_layer/`, with `unittest` tests and a seed script. The project builds the context layer on Databricks Genie ontology, driven by a data model and synthetic data.

## Decision

The harness records the following stack:

- Stacks:
  - `databricks` — databricks v19
  - `python` — python v3.12
- Package manager / Build / Test / Lint / Format: not yet declared (no `pyproject.toml`; test runner `unittest`, from `tests/`). See `docs/config/project-commands.yaml` once generated.
- Integrations: issue_tracker=github (placeholder, see `docs/config/issue-tracking.yaml`), doc_tracker=local, design=none, vcs=github, ci=github-actions

## Consequences

- Positive: stack recorded in `harness.yaml` and matches the existing code.
- Negative: no dependency manifest or lint config yet, so the commands and CI gates cannot run end to end.
- Reversible? Yes — changing the stack means editing `harness.yaml` and superseding this ADR.
