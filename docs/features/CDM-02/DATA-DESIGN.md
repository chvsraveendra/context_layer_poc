# CDM-02 — Data Design

State & data management. Each concern is specified or marked `N/A — <reason>`.

## 1. Data model

```mermaid
flowchart LR
  DEF["domains/commercial.json\n(name, description, owner, member_tables)"] --> V[validate + match]
  ONT["ontology gold tables\ndeploy.table_names"] --> V
  V -->|SET TAGS x13| UC["UC tags domain=Commercial\nschema + 12 tables"]
  UC -->|information_schema.schema_tags / table_tags| RB[read-back gate]
```

### domain definition (JSON file, git)
| Field | Type | Key/Constraint | Class | Notes |
|---|---|---|---|---|
| name | STRING | regex per D-05; becomes the tag value | — | `Commercial` |
| description | STRING | non-empty | — | governance text, never in SQL |
| owner | STRING | non-empty | — | `Oleg Zabolotsky`; never in SQL |
| member_tables | list of STRING | set-equal to `deploy.table_names(ontology)` | — | 12 gold tables, definition order is apply order |

### UC tag (Unity Catalog object metadata)
| Field | Type | Key/Constraint | Class | Notes |
|---|---|---|---|---|
| object | schema or table | `pharma.commercial` + 12 tables; identifiers via `validate_identifier` | — | 13 targets |
| tag key | STRING | fixed `domain` | — | |
| tag value | STRING | equals definition `name` | — | one value per object; `SET TAGS` upserts |

## 2. Migrations
N/A — no schema, column or data change. Backout: `ALTER ... UNSET TAGS ('domain')` on the 13 objects (syntax per SPIKE.md); delete `domains/commercial.json` and the script entry.

## 3. Ownership & tenancy
N/A — single-tenant synthetic workspace. Authority is UC privilege: the apply identity needs APPLY TAG and USE SCHEMA, checked fail-closed before any write (D-03). Ownership of the domain is the `owner` field, governance metadata only.

## 4. Data classification & retention
No PII, no row data read or written. Credentials by profile name or env var only; logs carry object name, outcome, error class. Tags persist until unset; no retention rule.

## 5. Consistency & concurrency
No transaction: 13 independent statements. Idempotent by upsert; partial failure leaves a subset tagged and exits 3, and a rerun converges (D-06). Concurrent runs write the same value. Whether tags survive OPTIMIZE or overwrite is fixed by the spike (T-01) and feeds the README rerun rule.

## 6. Caching
N/A — nothing cached.

## 7. Ephemeral / session state
N/A — per-run in-memory plan only.

## 8. Query-path & access-path performance
2 read queries (`schema_tags`, `table_tags`) before writes, 13 per-object privilege checks, 13 writes, 2 read-back queries: about 28 statements, no per-row access and no N+1 (reads are per view, not per object). Budget 60 s, warning only (D-04).

## 9. Contract (API / interface)
Contract: commercial-domain → docs/requirements/data.md#commercial-domain

Upstream consumer of `gold-delta-schema` (docs/requirements/data.md): reads table names via `deploy.table_names(ontology)`. CLI `context-layer-domain`: flags are deploy's plus `--definition <path>` (D-05); exit codes 0, 1, 3, 4.

## 10. Async & messaging
N/A — synchronous CLI.
