# DBX-01 — Decisions

Decision log for DBX-01 (deploy UC catalog, schema and Delta tables). PLAN.md §1 points here.

### D-01: Use databricks-sdk as the single Databricks client (not databricks-sql-connector) · blast:system · rev:mechanical · adr:ADR-0003

**Context**: REQUIREMENTS C-3 names `databricks-sql-connector`, but FR-2 needs profile-only auth and FR-3 needs warehouse state/start. The connector has neither, so it would force a second client. Research risk 3 (HIGH) allows the SDK.

**Decision**: Add `databricks-sdk` pinned `==` to the version uv resolves in T-02; import only in `deploy.py`. Deviation from C-3's example client is flagged for plan review; C-3's intent (one pinned client, one import site, lockfile updated) holds. See ADR-0003.

### D-02: Type map committed in its own module, frozen by IF NOT EXISTS · blast:data · rev:medium · adr:ADR-0004

**Context**: Types are fixed on first CREATE and consumed by DBX-02. Workbook types are mixed; deploy must not read the workbook (REQUIREMENTS C-1).

**Decision**: `gold_types.py` holds an ordered `{table: {column: type}}`; DDL is generated from it (names/order/types). `build.project()` is not called at deploy time; AC-5 "reuse project()" is met by a test that pins the map to `project()` output. Published verbatim in `docs/requirements/data.md#gold-delta-schema` (done at plan time, C-2) and pinned by a contract test. See ADR-0004.

### D-03: Setting names and precedence · blast:feature · rev:mechanical · adr:—

**Context**: Story fixed only catalog/schema names; warehouse id and timeout names were open (TC-07, TC-19).

**Decision**: flag > env > default for all. `--catalog`/`CONTEXT_LAYER_CATALOG` (default `pharma`); `--schema`/`CONTEXT_LAYER_SCHEMA` (`commercial`); `--profile`/`DATABRICKS_CONFIG_PROFILE` (no default, required); `--warehouse-id`/`CONTEXT_LAYER_WAREHOUSE_ID` (no default, required, never hardcoded); `--startup-timeout`/`CONTEXT_LAYER_STARTUP_TIMEOUT_S` (default 300); `--statement-timeout`/`CONTEXT_LAYER_STATEMENT_TIMEOUT_S` (default 60); `--config` ontology dir (default `ontology/commercial`, as build.py). Exit codes: 0 ok, 1 config/settings, 4 warehouse start-up failure or timeout, 3 statement failure. (Superseded 2 → 4: exit 2 is build's `EXIT_QA`, required by DBX-02 AC 2.)

### D-04: Start-up phase is separate; provisional 300 s timeout · blast:feature · rev:mechanical · adr:—

**Context**: Warehouse is STOPPED; cold start is unmeasured. C-4 demands a separate timeout and recorded cold-start time. Measuring now would start a billable warehouse during planning.

**Decision**: `ensure_running(timeout_s)` gets state, calls start if STOPPED/STOPPING-then-STOPPED, polls every 5 s until RUNNING or the start-up deadline, logs the duration once. Default 300 s is provisional (serverless typically starts in well under a minute); T-10 (TC-18) measures the cold start, records it in `MANUAL-TESTS.md`, and appends a superseding decision that sets the default to about 3x measured. Connection-level failures in this phase get the same 3-attempt retry; on exhaustion exit 2 with a start-up message that names the first statement target (so TC-08 sees `pharma`). Statement timeout/retries start only after RUNNING.

### D-05: Retry policy and error classification · blast:feature · rev:mechanical · adr:—

**Context**: FR-4 requires 3 attempts, exponential backoff with jitter, only transient errors retried (`performance-baseline`).

**Decision**: Backoff before attempt n+1 is `random.uniform(0, min(8, 1 * 2**(n-1)))` seconds (full jitter); `sleep` and `rng` injected for tests. The adapter maps outcomes to `TransientError` (connection/timeout errors, statement timeout after cancel, `TEMPORARILY_UNAVAILABLE`, `RESOURCE_EXHAUSTED`, `INTERNAL_ERROR`, HTTP 429/5xx) or `PermanentError` (syntax, `PERMISSION_DENIED`, not-found, any other). SDK-internal retry is capped (`retry_timeout_seconds` small) so the loop in `deploy.py` is the only retry layer and "3 attempts" is observable.

### D-06: Statement timeout is client-side, via async submit + poll + cancel · blast:feature · rev:mechanical · adr:—

**Context**: The Statement Execution API's `wait_timeout` is capped at 50 s, below the 60 s limit.

**Decision**: Submit with `wait_timeout="0s"`, poll `get_statement` about every 1 s until the per-statement deadline, then `cancel_execution` and raise `TransientError`. Limit: polling granularity 1 s; switch to long `wait_timeout` only if the limit is lowered under 50 s.

### D-07: Created vs already-existing is read from `tables.list`, not extra SQL · blast:feature · rev:mechanical · adr:—

**Context**: `CREATE ... IF NOT EXISTS` reports no difference; TC-15/TC-21 need counts, and TC-10/TC-21 require exactly 14 SQL statements.

**Decision**: After the schema statement succeeds, one paginated `tables.list(catalog, schema)` call (Warehouse protocol `list_tables`) yields the existing names; each table is counted existing if listed beforehand, else created when its CREATE succeeds. No extra SQL statement is sent. Accepted limit: a concurrent deploy between list and create can miscount; counts are informational only.

### D-08: Identifier validation and quoting instead of binds · blast:feature · rev:mechanical · adr:—

**Context**: DDL cannot bind identifiers; catalog/schema come from flags/env (untrusted per `security-baseline`), table names from `entities.json`.

**Decision**: Catalog, schema and each gold_table must match `^[A-Za-z_][A-Za-z0-9_]*$` or deploy exits 1 before any call; names are emitted backtick-quoted. Column names come only from the committed map (code, not input).

### D-09: Module layout and seams · blast:feature · rev:mechanical · adr:—

**Context**: Tests need a fake executor (story test mapping); `build.py` is the CLI precedent.

**Decision**: `deploy.py` (settings, table list, DDL/statement builder, retry, orchestration, SDK adapter, `main(argv) -> int`, `EXIT_*`) and `gold_types.py` (data only). A `Warehouse` Protocol (`ensure_running`, `execute`, `list_tables`) is the seam; the SDK adapter lazily imports `databricks.sdk`. Logging via stdlib `logging` to stderr, one line per statement `object=<..> outcome=<..> duration_ms=<..>`, profile name only (no host/token). Entry point `context-layer-deploy` in `pyproject.toml`; also runnable as `python -m context_layer.commercial.deploy`.
