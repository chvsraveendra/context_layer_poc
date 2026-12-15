
### AF-DBX02-01: T-03 changed _default_connect return type to SdkWarehouse
- Source: T-03 worker
- Observation: task title says "_default_connect annotation" without detail. The return type now returns SdkWarehouse so T-06 can call query without a cast. main()'s connect parameter still accepts it. If another change was intended, the one line is the only place to adjust.
- status: open

### AF-DBX02-02: join_key naming differs between data.md and ADR-0006
- Source: T-02 worker
- Observation: offline_columns.json stores join_key as the workbook column (Aggregate_ID). ADR-0006 names the lowercase gold column (aggregate_id). T-04 must treat join_key as the sheet key column.
- status: open

### AF-DBX02-03: mypy error seen mid-edit in deploy.py
- Source: T-02 worker
- Observation: StatementResponse undefined in deploy.py while T-03 was editing. Gone on the final run. Not from T-02 files.
- status: open

### AF-DBX02-04: TC-43 entities.json unchanged check is not a test
- Source: T-02 worker
- Observation: entities.json is untouched per git status. No git-subprocess test added.
- status: open

### AF-DBX02-05: plan_tables assumes duplicate_keys passed first
- Source: T-04 worker
- Observation: without the uniqueness check, the first workbook row per key wins. T-05 must call duplicate_keys before plan_tables.
- status: open

### AF-DBX02-06: unmapped-column logging deferred to T-05
- Source: T-04 worker
- Observation: unmapped_columns drops offline source columns; T-05 logs the result.
- status: open

### AF-DBX02-07: _quote duplicated in load.py
- Source: T-04 worker
- Observation: load.py has its own one-line _quote rather than importing private deploy._quote. Small duplication.
- status: open

### AF-DBX02-08: TC-19 tested by patching
- Source: T-04 worker
- Observation: no natural no-match case in the real workbook; TC-19 patches load._offline_index.
- status: open

### AF-DBX02-09: main() signature widened for T-06
- Source: T-06 worker
- Observation: main() gained optional connect, sleep, rng. connect defaults to deploy._default_connect at call time. T-07 reuses sleep and rng.
- status: open

### AF-DBX02-10: load.py uses private deploy._describe and deploy.with_retry
- Source: T-06 worker
- Observation: cross-module private use. Decide whether to make them public.
- status: open

### AF-DBX02-11: post-pre-check main() still raises NotImplementedError
- Source: T-06 worker
- Observation: T-07 replaces this with the refresh loop.
- status: open

### AF-DBX02-12: count-mismatch test uses type-ignore on fake.query
- Source: T-07 worker
- Observation: test_load.py patches fake.query with # type: ignore[method-assign]. Replace with a subclass or a count-offset option.
- status: open

### AF-DBX02-13: failed or unparseable COUNT exits 3, not mismatch
- Source: T-07 worker
- Observation: COUNT failure is a statement failure (exit 3), not a reconciliation mismatch. Confirm this is intended.
- status: open

### AF-DBX02-14: context-layer-load --help shows deploy parser text
- Source: T-11 worker
- Observation: load.prepare uses parse_known_args for --workbook and passes the rest to deploy's parser. --workbook is not in the help output, so users cannot discover it. Fix in T-12 README or a load-specific help.
- status: open

### AF-DBX02-15: mypy errors in test_load_offline.py (23)
- Source: T-10 worker
- Observation: tests/commercial/test_load_offline.py lines 182-224 lack class attributes sheets and onto. Not from T-10. Must be fixed before the mypy gate; owner is T-08 (it edits this file).
- status: open

### AF-DBX02-16: temp-workbook cases patch read_all and qa.run_all
- Source: T-08 worker
- Observation: TC-18 and TC-22..25 patch workbook.read_all and qa.run_all in memory. qa.run_all is patched to [] so the QA gate does not reject altered data first. Matches T-04/T-05 pattern.
- status: open

### AF-DBX02-17: no full-load test compares INSERT values to workbook cells
- Source: T-08 worker
- Observation: value-per-key coverage is at plan level only (T-04). Consider one end-to-end value check on the fake.
- status: open

### AF-DBX02-18: TC-37 scans all of README.md
- Source: T-09 worker
- Observation: the static scan covers the whole README until T-12 adds the load section. It passes now.
- status: open

### AF-DBX02-19: TC-39 tests insert_statements directly
- Source: T-09 worker
- Observation: escaping is checked at insert_statements, not through main. Same code path, lower-level check.
- status: open

### AF-DBX02-20: design dimension N/A (evidence-na)
- Source: evidence pass; project-commands.yaml has no design_check key
- Observation: backend-only story, no frontend stack. Recommend accept.
- status: accept (user, 2026-12-15)

### AF-DBX02-21: stack-smoke N/A; runtime evidence is the CLI boot check (evidence-na)
- Source: evidence pass; docs/config/stack-smoke.md has no load-CLI service
- Observation: runtime evidence is context-layer-load --help and the import. The live load is already recorded in MANUAL-TESTS.md. Recommend accept.
- status: accept (user, 2026-12-15)

### AF-DBX02-22: uv build not run (risky-pattern)
- Source: evidence pass; compile used compileall, not the canonical build key
- Observation: packaging build (uv build) is not covered by the evidence pass. Run it if packaging must be proven before merge.
- status: open
