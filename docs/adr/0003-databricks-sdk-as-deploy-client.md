# ADR-0003: databricks-sdk is the single Databricks client for deploy

- Status: Accepted
- Date: 2026-12-14
- Deciders: project owner (via DBX-01 plan; confirm at plan review)

## Context

DBX-01 must (a) authenticate by named profile `lifesciences` with no implicit default (FR-2), (b) start a STOPPED warehouse and poll it to RUNNING under its own timeout (FR-3), (c) run DDL with a per-statement timeout and classify errors (FR-4), (d) list existing tables. No Databricks package is installed. `databricks-sql-connector` (named in REQUIREMENTS C-3) takes host and token only: it cannot resolve a profile and has no warehouse state or start API, so it would need a second client for (b). Research risk 3 allows "connector, or `databricks-sdk` statement API".

## Decision

Add exactly one dependency, `databricks-sdk`, pinned `==` to the version `uv` resolves at T-02 (recorded in `pyproject.toml`/`uv.lock`). It provides profile auth (`Config(profile=...)`), `warehouses.get/start`, `statement_execution.execute_statement/get_statement/cancel_execution`, and `tables.list`. Imported only inside `deploy.py`, lazily in the real adapter, so unit tests run on a fake. `databricks-sql-connector` is not added. This refines C-3's example client; its intent (one pinned client, one import site) is kept.

## Consequences

- Positive: one package covers auth, start-up wait and SQL; profile-only auth.
- Negative: statement timeout is implemented client-side (submit with `wait_timeout=0s`, poll, cancel); SDK pulls transitive deps into `uv.lock`.
- Reversible? Yes. The adapter is one class behind the `Warehouse` protocol; swapping to the connector is a rewrite of that class (hours).
