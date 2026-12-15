# CDM-01 — Data Design

State & data management. Each concern is specified or marked `N/A — <reason>`.

## 1. Data model

```mermaid
flowchart LR
  DD["Data Dictionary sheet\n(Dataset, Column, Business Definition)"] --> P[comment plan, in memory]
  CC["column_comments.json\n(dataset_tables, drafts)"] --> P
  GT["GOLD_TYPES + offline_columns.json\n(target columns)"] --> P
  P -->|ALTER ... COMMENT x74| UC["UC column comments\npharma.commercial.*"]
  UC -->|information_schema.columns| RB[read-back gate]
```

### column comment (Unity Catalog column metadata, Delta)
| Field | Type | Key/Constraint | Class | Notes |
|---|---|---|---|---|
| table_name | STRING | one of 12 gold tables | — | from `deploy.table_names(onto)` |
| column_name | STRING | PK with table_name; not in `qa.PATIENT_COLUMNS` | — | `GOLD_TYPES` columns (64) + offline columns (10) |
| comment | STRING | at most 64,000 chars (D-02) | — | dictionary `Business Definition` verbatim, or `[DRAFT - needs review] ` + draft text |

### column_comments.json (config, new)
| Field | Type | Key/Constraint | Class | Notes |
|---|---|---|---|---|
| dataset_tables | map dataset -> list of table | 7 datasets; Caremark Sample -> coverage + utilization facts | — | story Decision log mapping |
| drafts[].table, .column | STRING | must exist in the target set | — | 9 entries |
| drafts[].text | STRING | no prefix stored | — | code adds `DRAFT_PREFIX` |

Dictionary rows are read-only input (`Data Dictionary` sheet via `workbook.read_all`); `Data Type`, `Caution`, `Data Provenance` are not used.

## 2. Migrations
N/A — metadata only; no table, column or type change (PRD constraint). Forward-only: backout is a rerun with corrected text or `ALTER COLUMN ... COMMENT` with the prior value. Comments are lost on DROP or CREATE OR REPLACE and survive TRUNCATE (ADR-0005); rerun apply after a rebuild (FR-6).

## 3. Ownership & tenancy
Resource: comments on the 12 `<catalog>.<schema>` tables. Enforcement: Unity Catalog privilege (MODIFY or ownership) of the apply identity, verified by the per-table no-op probe before any planned write (D-04); fail closed with exit 3. Single tenant; no per-user scoping.

## 4. Data classification & retention
Synthetic data only. `qa.PATIENT_COLUMNS` columns are never commented (import, not copy). No row is read or written. Definition text appears only in the stdout report, never in logs. Auth is a profile name only. No retention concern: comments persist until the table is rebuilt.

## 5. Consistency & concurrency
No transaction: 74 independent statements, stopped at the first failure after 3 attempts, so a failed run can leave some comments set. Safe to rerun (identical statements, idempotent). The read-back gate (D-06) confirms the final stored state. Concurrent `context-layer-load` is safe: TRUNCATE keeps comments. Two concurrent applies are not serialized; not expected.

## 6. Caching
N/A — no cache; nothing is stored between runs.

## 7. Ephemeral / session state
In-process only: the comment plan and report are built per run and discarded. No session or client state.

## 8. Query-path & access-path performance
Reads: two `information_schema.columns` queries per run (column check, read-back), each one statement for all 12 tables, so no per-table or per-column read loop. Writes: 12 probes + 74 ALTERs, one statement each (multi-clause unsupported), about 107 s projected against the 120 s budget (D-03). Result sets are at most 74 rows. No pagination needed; timeouts 60 s per statement, 300 s start-up, 3 attempts.

## 9. Contract (API / interface)
Consumer of `gold-delta-schema` (DBX-01) and `offline-added-columns` (DBX-02) in `docs/requirements/data.md`; CDM-01 produces no registered contract, so no shared-registry fill is needed. Interface is the CLI `context-layer-comments`: flags `--profile`, `--warehouse-id`, `--catalog`, `--schema`, `--startup-timeout`, `--statement-timeout`, `--config`, `--workbook`, `--preflight-only`; env vars as in `deploy.py`; exit codes 0, 1, 3, 4.

## 10. Async & messaging
N/A — synchronous CLI, no queue or event.
