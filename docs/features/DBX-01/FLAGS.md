# Agent flags — DBX-01

### AF-01: `context-layer-deploy` script will not resolve until T-05..T-07
- Source: T-02 worker
- Observation: `pyproject.toml` registers `context_layer.commercial.deploy:main`, which does not exist yet. The entry point fails until T-05..T-07 land. Expected.
- status: open

### AF-02: `docs/activity/activity.jsonl` modified outside task scope
- Source: T-02 worker (git status)
- Observation: git shows the file modified, but no task touched it. Likely the harness activity log.
- status: open

### AF-03: 13 transitive packages added to `uv.lock`
- Source: T-02 worker
- Observation: databricks-sdk pulls in certifi, cffi, charset-normalizer, cryptography, google-auth, idna, protobuf, pyasn1, pyasn1-modules, pycparser, requests, urllib3. ADR-0003 already records this.
- status: open

### AF-04: TC-03 / TC-04 not tagged in the test names
- Source: T-03 worker
- Observation: test_gold_types.py does not name TC-03 or TC-04. tasks.json does not define the mapping.
- status: open

### AF-05: Type check skips all-null workbook columns
- Source: T-03 worker
- Observation: a column that is entirely null in the workbook passes any declared type. The map is only checked against observed values.
- status: open

### AF-06: TC-05 derives expected columns from the ontology, not the workbook
- Source: T-05 worker
- Observation: create_table_sql checks columns against ontology entities (lowercased source columns, measures, source_sheet for facts). It errors on any column GOLD_TYPES lacks. Column order comes from GOLD_TYPES.
- status: open

### AF-07: Extra columns and column order are not checked in deploy.py
- Source: T-05 worker
- Observation: only missing columns raise. Extra columns in the map, or a different order, pass deploy.py. test_gold_types.py pins order to project().
- status: open

### AF-08: T-07 must map ConfigError to EXIT_CONFIG
- Source: T-05 worker
- Observation: resolve_settings and build_statements raise ConfigError. main() in T-07 must map it to EXIT_CONFIG, or the exit code is wrong.
- status: open

### AF-09: main() default connect is a placeholder until T-07
- Source: T-06 worker
- Observation: _default_connect raises ConfigError (exit 1). T-07 must replace it with the SDK adapter.
- status: open

### AF-10: T-07 adapter must keep secrets and hosts out of error messages
- Source: T-06 worker
- Observation: TransientError and PermanentError messages are logged verbatim. Unknown exception types are logged by class name only.
- status: open

### AF-11: Broad except at three boundaries in run_deploy
- Source: T-06 worker
- Observation: start-up, statement and listing catch Exception so raw SDK errors exit 2 or 3 instead of a traceback. Deliberate; review may question it.
- status: open

### AF-12: list_tables failure exit code not specified in PLAN
- Source: T-06 worker
- Observation: a list_tables failure exits 3. PLAN does not say which code it should use.
- status: open

### AF-13: SECURITY-OK comment added in test_deploy.py
- Source: T-07 worker
- Observation: the pre-write secret scan blocked a fake leak marker in the test. A SECURITY-OK comment was added on that one line. Test-only. Review it.
- status: open

### AF-14: DatabricksError imported from databricks.sdk.errors.base
- Source: T-07 worker
- Observation: mypy strict rejects the re-export from databricks.sdk.errors. An SDK upgrade that moves the class breaks the import.
- status: open

### AF-15: README Status table has no deploy row
- Source: T-09 worker
- Observation: "Databricks bronze/silver/gold pipeline | Not built" is still listed. Out of scope; carry-forward to the PR body.
- status: open

### AF-16: README Layout table omits deploy.py and gold_types.py
- Source: T-09 worker
- Observation: out of scope for T-09; carry-forward to the PR body.
- status: open

### AF-17: Host metadata fetch timed out for 5 minutes before the deploy
- Source: T-10 run (lifesciences profile, 17:10 to 17:15 local)
- Observation: the SDK tried https://dbc-d8ff717d-de76.cloud.databricks.com/.well-known/databricks-config, timed out after 0:05:00, then fell back to the profile config. This time is outside the warehouse start-up and must not count toward the cold-start measurement.
- status: open

### AF-18: T-10 first run failed at warehouse start-up; no tables created
- Source: T-10 run (out/t10-deploy.log)
- Observation: "warehouse start failed (TimeoutError)" at 17:15:52, ~30 s after the metadata fallback. Warehouse cef56055e0d1f730 is still STOPPED. Failure came before the first statement, so no pharma objects were created. Exit code not captured (the shell echo was lost when the command was backgrounded); the log says StartupError, which maps to exit 2.
- status: open

### AF-19: Metadata probe capped at 30 s, from 5 min
- Source: deploy.py `_default_connect` (Config retry_timeout_seconds=30, http_timeout_seconds=10)
- Observation: probe now fails after 30 s, then falls back to the profile. Tradeoff: the same caps apply to SDK retries on warehouse calls, which our bounded retry also covers. Skipping the probe entirely needs an SDK change and is not done.
- status: open

### AF-20: 60 s start-up limit still fails on lifesciences warehouse
- Source: out/t10-deploy-60s-capped.log, exit 2, 70 s total
- Observation: "warehouse start failed (TimeoutError)" within the 60 s limit. Warehouse cef56055e0d1f730 stays STOPPED. No pharma objects created. Start cause not yet diagnosed.
- status: open

### AF-21: SDK HTTP client times out where urllib and the CLI succeed
- Source: diagnosis of run 3 (warehouse cef56055e0d1f730 RUNNING, deploy still fails with TimeoutError)
- Observation: plain urllib GET of https://<host>/.well-known/databricks-config returns 200 in 0.35 s. The databricks CLI answers in 1.3 s. The SDK's _BaseClient with retry 30 s / http 10 s raises TimeoutError after 30 s. Config() takes ~37 s. Warehouse get then fails with builtin TimeoutError after ~33 s. Auth (cfg.authenticate) is instant.
- Implication: the adapter's startup failure is the SDK HTTP path, not the warehouse. The 30 s / 10 s caps (AF-19) also cap real warehouse calls, so the caps should be reverted or revisited once the cause is known.
- status: open

### AF-22: Root cause of SDK stall: TLS trust store
- Source: diagnosis after AF-21
- Observation: requests (certifi) fails with CERTIFICATE_VERIFY_FAILED (unable to get local issuer certificate). The SDK treats it as retryable and loops until its timeout. urllib and the CLI use the OS store and succeed.
- Fix: truststore>=0.10.5 added to pyproject (uv.lock regenerated); deploy._default_connect calls truststore.inject_into_ssl() before WorkspaceClient(profile=...). AF-19 caps reverted.
- Verified: deploy exit 0, 12 gold tables created (pharma.commercial), 46 s elapsed; warehouse already running (startup 608 ms).
- status: open (needs review: new dependency; process-wide SSL change)

### AF-23: Cold start not measured
- Source: run 4 (warehouse already RUNNING)
- Observation: T-10 needs the cold-start time from a STOPPED warehouse. Warehouse cef56055e0d1f730 is now running and auto-stops after 10 min, so a fresh cold-start measurement needs a stop first. Not done.
- status: open

### AF-24: Earlier run flags superseded
- AF-17 (5 min probe) and AF-20 (60 s start-up failure) were caused by AF-22, not the warehouse or the probe timeout.
- status: open
