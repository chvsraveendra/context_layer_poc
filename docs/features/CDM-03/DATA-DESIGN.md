# CDM-03 — Data Design

State & data management. Each concern is specified or marked `N/A — <reason>`.

## 1. Data model
### business page (JSON file, `business-pages/commercial/<page_id>.json`)
| Field | Type | Key/Constraint | Class | Notes |
|---|---|---|---|---|
| schema_version | int | required, `1` | — | frozen, ADR-0007 |
| page_id | str | required, unique, `R(0[1-9]|1[0-2])` | — | file name stem |
| rule_id | str | required, equals page_id | — | sheet `Rule ID` |
| area | str | required, non-blank | — | sheet `Area`, verbatim |
| rule | str | required, non-blank | — | sheet `Business / technical rule`, verbatim |
| rationale | str | required, non-blank | — | sheet `Rationale`, verbatim |
| applies_to | list | required, `[]` | — | CDM-04 or later fills |
| domain | str | required | — | `Definition.name` from `domains/commercial.json` |
| status | str | required, `draft` at generation | — | `certified` set only by CDM-04 |
| certification | object | required; keys reviewer, date, decision, reason | — | all null at generation; steward-owned afterwards |

## 2. Migrations
Forward-only. First run creates 12 files; no backfill. A `schema_version` change needs a migration of all existing pages (ADR-0007).

## 3. Ownership & tenancy
N/A — single-tenant synthetic data in the repo. Protection of steward records is the overwrite rule (FR-4): pages with any certification value or `status != draft` are never opened for writing.

## 4. Data classification & retention
No PII or sensitive fields; synthetic text copied from the workbook, no patient columns (`qa.PATIENT_COLUMNS` untouched). Retention: git history; pages are never deleted by the generator.

## 5. Consistency & concurrency
All pages are rendered and decided in memory before the first write. Per page: temp file + `os.replace` (D-03). Reruns are idempotent; unchanged bytes are not rewritten. Concurrent runs are not supported (single-user CLI); the last `os.replace` wins per page.

## 6. Caching
N/A — no cache.

## 7. Ephemeral / session state
N/A — one-shot CLI; temp files exist only during a page write.

## 8. Query-path & access-path performance
One sheet read of the 17-sheet workbook, 12 small file writes. Budget < 10 s (measured by TC-31). Fallback if over budget: read only `Integration Rules` (research risk 13).

## 9. Contract (API / interface)
Contract: business-page → docs/requirements/data.md#business-page

CLI `context-layer-pages [--workbook PATH]` (default `data/Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx`); exit 0 ok, 1 config/validation, 3 write failure. Consumer of `commercial-domain` (`docs/requirements/data.md#commercial-domain`).

## 10. Async & messaging
N/A — synchronous.
