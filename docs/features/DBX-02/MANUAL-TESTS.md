# Manual tests — DBX-02

## T-01 — cold start (DBX-01 T-10 / TC-45, TC-46)

Warehouse `cef56055e0d1f730` (Serverless Starter Warehouse, Small), profile `lifesciences`. Warehouse set to STOPPED before each run. Command: `context-layer-deploy --profile lifesciences --warehouse-id cef56055e0d1f730` with `CONTEXT_LAYER_STARTUP_TIMEOUT_S=60`.

| Run | Start-up (log `startup_ms`) | Exit | Wall time | Deploy result |
|---|---|---|---|---|
| 1 (cold) | 3170 ms | 0 | ~50 s | created=0 existing=12 |
| 2 (cold) | 2984 ms | 0 | ~48 s | created=0 existing=12 |

- Start-up is measured from the adapter's `ensure_running` call to RUNNING. The ~45 s of wall time outside that span is not measured here.
- Cold start is well under the provisional 300 s default and the 60 s limit. The default in `deploy.py` stays unchanged; any change belongs to DBX-01 T-10.
- Logs: `out/t01-cold-run1.log`, `out/t01-cold-run2.log`.
- Status: TC-45 and TC-46 executed with measured values; the provisional 300 s default is confirmed as an upper bound, not tuned.

## T-13 — manual load on lifesciences (TC-47, TC-48, TC-49)

Target `pharma.commercial`, warehouse `cef56055e0d1f730`, workbook `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx`, `CONTEXT_LAYER_STARTUP_TIMEOUT_S=60`.

| Run | Warehouse before | Exit | Wall time | Start-up (ms) | Per-table time, sum (s) | Result |
|---|---|---|---|---|---|---|
| 1 | STOPPED (cold) | 0 | 160 s | 3187 | ~109 | 12 tables, 542 rows, reconciliation ok |
| 2 | RUNNING (warm) | 0 | 145 s | 358 | ~103 | 12 tables, 542 rows, reconciliation ok |

- **TC-47 (two runs, exit 0, identical counts, no host or token):** PASS. Per-table counts identical across runs. Logs carry no host, token or `dbc-`/`dapi` strings (grep count 0).
- **TC-48 (load time on a RUNNING warehouse under 120 s):** FAIL. Per-table work is ~103 s, but wall time is 145 s, over budget. About 40 s sits outside the per-table work (uv run and client setup, not yet broken down). D-07 fallback applies: one `information_schema` query plus a UNION ALL count (about 26 statements), or a configurable poll interval. Not yet chosen.
- **TC-49 (scratch schema: first run exit 1 on a missing column, then column add, second run exit 0):** NOT RUN. Needs a scratch schema in the workspace, which is an additional write.

Logs: `out/t13-load-run1.log`, `out/t13-load-run2.log`.

## T-13 — re-run after D-08 (26-statement fallback)

| Run | Target | Warehouse before | Exit | Wall time | Result |
|---|---|---|---|---|---|
| 3 | pharma.commercial | RUNNING | 0 | 81 s | 12 tables, 542 rows, per-table counts match run 2 |

- **TC-48 (under 120 s on a RUNNING warehouse):** PASS at 81 s wall (was 145 s on 48 statements). Start-up 750 ms.
- **TC-49 (scratch schema):** PASS. Scratch schema `pharma.dbx02_scratch` created with 12 empty tables (deploy). First load exit 1 naming all 10 missing offline columns. After the manual ADD COLUMNS (10 STRING columns over 4 tables), second load exit 0, 542 rows. Scratch schema dropped afterwards.
- Logs: `out/t13-load-run3-fallback.log`, `out/t13-tc49-run1.log`, `out/t13-tc49-run2.log`.
