# context-layer

Build context-layer using harness leveraging Databricks Genie Onotology given a data model along with synthesized data.

@docs/config/project-commands.yaml

## Tech stack

- **databricks** v19
- **python** v3.12


## Integrations

- Document tracker: `local`
- Issue tracker: `github`
- VCS: `github`
- CI: `github-actions`

## SDLC

State machine: `docs/state/features.json` (index, pre-plan) + `docs/features/<id>/state.json` (per-feature, post-plan). See `docs/state/SCHEMA.md` for the two-tier shape. Gated by `phase-preconditions` skill.

Greenfield: `/arh-init` → `/arh-scaffold` → `/arh-intake` → `/arh-validate-story` → `/arh-research` → `/arh-plan-requirements` → `/arh-plan-implementation` → `/arh-implement` → `/arh-validate-feature` → `/arh-review` → `/arh-security-review`.

Brownfield: `/arh-init` → `/arh-import --jira-jql "..."` → continue per feature.

Step-by-step: `/arh-develop-feature <id>` — code + commit + **always-draft** PR, no gate; then `/arh-validate-feature` → `/arh-review` → `/arh-security-review` on the branch, one command at a time, and a human marks the PR ready and merges. `/arh-implement` remains the all-in-one command (gate before commit).

Helpers: `/arh-trace`, `/arh-explain <id>`, `/arh-sync`, `harness carry-forward {list|resolve|defer}`.

## Where to look

| What | Where |
|---|---|
| Build / test / dev commands | `docs/config/project-commands.yaml` (auto-imported above) |
| Stack idioms + anti-patterns + design tokens | `docs/specs/` — index `docs/specs/specs.json`, one `docs/specs/<framework>/` per declared stack |
| Where code lives / existing API surface | `docs/specs/<framework>/project-structure.md`, `api-surface.md` |
| Cross-cutting rules (security, a11y, perf, reusability) | `.claude/rules/*-baseline.md` (auto-loaded, path-scoped) |
| Architectural decisions | `docs/adr/<NNNN>-<slug>.md` |
| Per-feature artefacts (story → research → PRD → PLAN → review) | `docs/features/<id>/` |
| Tracker config | `docs/config/{issue-tracking,doc-tracker}.yaml` |

<!-- Harness scaffold — sections below filled by /arh-init Phase 4 (bootstrap-agent) -->

## Conventions

- Follow `docs/specs/python/conventions.md` and `docs/specs/databricks/conventions.md`; do not copy rules here.
- Ontology config lives in `ontology/commercial/*.json`; transforms never hard-code it.
- QA checks Q01-Q08 return a list of Failure records; empty list = pass.
- Tests use stdlib `unittest` under `tests/`.
- Synthetic data only; keep the patient-identifier column guard (`qa.py` `PATIENT_COLUMNS`).

## Personas

- Commercial analytics lead: gets governed answers on Rx, claims, rebate and formulary questions.
- Data engineer: builds and maintains the bronze/silver/gold pipeline and ontology config.
- Data steward / QA reviewer: runs QA checks Q01-Q08 and signs off data quality.
- Genie end user: asks natural-language questions of the Genie space over gold objects.

## Domain glossary

- Genie space: Databricks natural-language interface that consumes gold tables and metric views only.
- Ontology: versioned JSON (entities, relations, rules, qa_checks) under `ontology/commercial/`.
- Gold / silver / bronze: pipeline layers; consumers read gold only.
- Measure family: Rx estimates, claims, rebate units, utilization, coverage; never summed across (R01).
- QA checks Q01-Q08: data-quality checks defined in `ontology/commercial/qa_checks.json`.
- Full term list: `docs/specs/databricks/commercial/glossary.md`.

## Target platforms

- Databricks workspace (Linux runtime), Python 3.12.
- Local dev on Windows, Python 3.12.
