# CDM-02 — Tag spike (T-01, TC-36, C-1)

Run 2026-12-15 on `lifesciences`, warehouse `cef56055e0d1f730`, scratch schema `pharma.cdm02_scratch` (dropped; confirmed absent). No `pharma.commercial` object was written (D-02).

## Results

| Check | Result |
|---|---|
| Syntax | `ALTER SCHEMA|TABLE <x> SET TAGS ('domain' = 'Commercial')` works. Literals only: `'a' || 'b'` → PARSE_SYNTAX_ERROR. |
| Idempotent re-set | Same tag set twice: both SUCCEEDED, no error. |
| Key / value rules | Value with space accepted. Key with `/` accepted. |
| Existing tag overwrite | Setting `domain` to a new value succeeded without error. Read-back of the new value not done in the spike; covered by T-13. |
| Tag views | `information_schema.table_tags`: `catalog_name, schema_name, table_name, tag_name, tag_value`. `information_schema.schema_tags`: `schema_name, tag_name, tag_value`. |
| Persistence | Table tag present before and after `INSERT OVERWRITE` and `OPTIMIZE`. |
| Data commit | `DESCRIBE HISTORY` stayed at version 1 across the four table/schema tag statements. Tagging adds no Delta commit. |
| Latency | SET TAGS 0.7–0.9 s per statement (warehouse warm). |
| Privilege method | Not determined. `SHOW GRANTS ON SCHEMA` on the scratch schema returned no rows (the creating identity holds it through ownership). Denial behaviour needs a second identity: T-10. |

## Open for later tasks
- Pre-flight privilege method (APPLY TAG / USE SCHEMA): not validated by this spike. Choose in T-04, verify in T-10.
- Silent overwrite of a conflicting tag: accepted by the warehouse; the pre-flight conflict read (T-04) must catch it before write (T-13 live check).

## Privilege method (read-only, run 2026-12-15, `lifesciences`, no writes)

| Query | Result on `pharma.commercial` |
|---|---|
| `SHOW GRANTS ON SCHEMA pharma.commercial` | 0 rows (creator holds it by ownership) |
| `SHOW GRANTS ON TABLE pharma.commercial.commercial_rx_fact` | 0 rows |
| `information_schema.schema_privileges` / `table_privileges` | 0 rows |
| `SHOW GRANTS ON CATALOG pharma` | `account users` BROWSE only |
| `information_schema.schemata.schema_owner` | `raveendra.kumar@apexon.com` |
| `DESCRIBE SCHEMA EXTENDED` Owner row | same owner |
| `information_schema.tables.table_owner` | same owner for all 12 tables |

Finding: grant views list explicit grants only. Ownership is the only visible source of APPLY TAG / USE SCHEMA for this identity.
Not verified: a non-owner's privileges (no such identity) and group-inherited grants.
