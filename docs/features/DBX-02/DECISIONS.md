# DBX-02 — Decisions

Decision log for DBX-02 (load workbook data into Delta tables). PLAN.md §1 points here. Story-level decisions made by the user are in `docs/stories/DBX-02.md` § Decision log and are not repeated.

### D-01: Gate order, exit codes, gate logic duplicated from build.py · blast:feature · rev:mechanical · adr:—

**Context**: AC 2 needs build's exit codes for ontology and QA failures, and TC-03/TC-04 need zero warehouse contact on those paths. `build.build()` mixes gating with CSV writing, and `build.py` must not change behaviour.

**Decision**: `main` runs in this order, each step stopping the run: settings (exit 1) → read workbook and `ontology.load` (1) → `ontology.validate` (1, same as build) → `qa.run_all` (2) → offline mapping validation and join-key uniqueness (1) → build table plans → `connect` and `ensure_running` (4) → DESCRIBE every table (1 if a column is missing) → refresh loop (3 on statement failure) → reconciliation (3 on mismatch, after all tables are reported). Load exit constants reference `build`/`deploy` constants, so one value has one meaning. The ~10 lines of validate-then-QA gating are repeated in `load.py` instead of refactoring `build.py`; limit: two callers. Extract a shared `gate()` if a third caller appears.

### D-02: Full refresh as TRUNCATE then batched INSERT, non-atomic · blast:data · rev:mechanical · adr:ADR-0005

**Context**: AC 3 needs identical reruns. Batches of 500 rows and a possibly empty projection (TC-20) rule out a single `INSERT OVERWRITE` statement. Delta has no multi-table transaction.

**Decision**: Per table `TRUNCATE TABLE`, `INSERT INTO ... VALUES` batches of at most 500 rows, `SELECT COUNT(*)`. Every pre-write check completes before the first TRUNCATE. Failure after TRUNCATE leaves that table empty or partial until a rerun succeeds; accepted and documented in the README. See ADR-0005.

### D-03: Offline columns outside the type map, attached by gold key after dedup · blast:data · rev:medium · adr:ADR-0006

**Context**: 10 workspace-only STRING columns must be loaded without touching `project()`, `gold_types.py` or the DBX-01 DDL (story clarifications a, b, c). `ontology.load()` reads named files only.

**Decision**: `offline_columns.json` is read by a named read inside `ontology.load()` into a new `Ontology.offline_columns` field (default `()`, so existing constructors keep working). Values attach by gold key and the row's `source_sheet`; no match gives NULL; duplicate key fails closed. The file is required: a missing or malformed file is a config error (exit 1). Same effect on `build` and `deploy`: they fail only if the committed file is deleted. See ADR-0006.

### D-04: Escaped SQL literals instead of bind parameters for row values · blast:feature · rev:mechanical · adr:—

**Context**: `security-baseline` says no string-built SQL; FR-2 (approved) says values are rendered as escaped literals. A 500-row batch of up to 13 columns is up to 6,500 values in one statement, which statement-parameter binding is not built for, and the `Warehouse` seam takes only SQL text.

**Decision**: One `sql_literal(value, type)` renders every value: NULL for `None`; BIGINT via `int`; DOUBLE via `float` repr; STRING single-quoted with backslash, single quote, newline and carriage return escaped. Identifiers are the DBX-01 pattern: validated by `deploy.validate_identifier` and backtick-quoted; column names come from committed code and config, never from workbook cells. TC-39 pins the hostile-value case. Limit: literals, not binds; switch to bound parameters or a staged file load if row volume grows past what one statement text can carry.

### D-05: Warehouse seam gains `query` through a sub-protocol, not a change to `deploy.Warehouse` · blast:service · rev:mechanical · adr:—

**Context**: `Warehouse.execute` returns nothing, but DESCRIBE and `COUNT(*)` need result rows. Adding `query` to `deploy.Warehouse` would force every DBX-01 test fake to change.

**Decision**: `load.LoadWarehouse(Warehouse, Protocol)` adds `query(sql, timeout_s) -> list[list[str | None]]`. `SdkWarehouse` gains `query` by returning the final response of its existing submit-poll-cancel loop (extracted into one private method that `execute` also calls, behaviour unchanged) and reading `result.data_array`. Limit: first result chunk only, enough for DESCRIBE and one-row counts. `deploy._default_connect` is annotated to return `SdkWarehouse` so `load` can use it without a cast. TRUNCATE and INSERT use `execute`; DESCRIBE and COUNT use `query`. The `deploy.py` docstring that still says exit codes 0/1/2/3 is corrected to 0/1/3/4 in the same task (FR-1).

### D-06: `--workbook` parsed by load, everything else by `deploy.resolve_settings` · blast:feature · rev:mechanical · adr:—

**Context**: FR-5 and TC-32 require reusing `deploy.resolve_settings`, whose parser rejects unknown flags, but the load also needs a workbook path.

**Decision**: `load.main` parses `--workbook` (default `build.DEFAULT_WORKBOOK`) with its own `allow_abbrev=False`, `add_help=False` parser whose errors raise `ConfigError` (argparse's default exit 2 would collide with `EXIT_QA`), using `parse_known_args`. The remainder goes to `deploy.resolve_settings` unchanged (flag > env > default; `--config` is its ontology directory). Limit: `--help` prints the deploy parser's help, which does not list `--workbook`; the README documents it.

### D-07: 120 s budget re-checked: 48 statements, floor about 96 s, no optimisation before measuring · blast:feature · rev:mechanical · adr:—

**Context**: Research counted 14 statements; the real count is higher. Real data (checked at plan time): 542 gold rows across 12 tables, not ~380, every table at most 100 rows, so one INSERT per table. Statements per run: 12 DESCRIBE + 12 TRUNCATE + 12 INSERT + 12 COUNT = 48. `SdkWarehouse.execute` sleeps `POLL_INTERVAL_S` = 2 s after submit before its first poll, so each statement costs at least about 2 s: floor about 96 s of 120 s before network round trips. Headroom is thin and unmeasured. `performance-baseline` says not to optimise without a measurement, and TC-27/TC-35/TC-38 fix the per-table DESCRIBE and COUNT shape.

**Decision**: Keep the per-table statement shape and the existing poll interval. T-13 measures the real load time (TC-48). If it exceeds 120 s, upgrade in this order: (1) one `information_schema.columns` query for all DESCRIBE checks and one `UNION ALL` count query, about 26 statements; (2) a `poll_interval_s` parameter on `SdkWarehouse`. Either change needs a new decision and TC updates. Start-up wait stays outside the budget.

### D-08: Cut statements 48 to 26: one information_schema column check, one UNION ALL reconciliation · blast:feature · rev:mechanical · adr:—

**Context**: Manual run T-13 measured 145 s on a warm warehouse, over the 120 s budget (TC-48). D-07 named this upgrade as the first fallback. ADR-0005 still requires per-table full refresh.

**Decision**: One `information_schema.columns` SELECT replaces 12 DESCRIBEs; one `UNION ALL` COUNT replaces 12 per-table counts; TRUNCATE and INSERT stay per table. Total 1 + 24 + 1 = 26 for the 12-table plan. Reconciliation now runs after the last table, so a count mismatch (exit 3) is reported for all tables after every table has been written, not at the first bad table. Retry, timeouts and exit codes are unchanged. Next fallback if still over budget: `poll_interval_s` on `SdkWarehouse`.
