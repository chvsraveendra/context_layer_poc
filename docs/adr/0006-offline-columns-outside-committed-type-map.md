# ADR-0006: Offline-added columns live outside the committed type map and are attached by gold key

- Status: Accepted
- Date: 2026-12-14
- Deciders: project owner (story DBX-02 clarifications a, b, c; plan DBX-02 D-03)

## Context

ADR-0004 makes `gold_types.py` the single source of DBX-01 DDL, pinned to `build.project()`. The workspace tables also carry 10 columns added by hand (`docs/requirements/data.md#offline-added-columns`): claims 4, rebate 1, Rx 1, coverage 4, all STRING. They are not produced by `project()`, and `project()` is shared with the CSV build. Loading the workbook values for them needs a mapping home, a join rule, and a type authority.

## Decision

- Mapping home: `ontology/commercial/offline_columns.json`, DBX-02-owned, read by an explicit named read in `ontology.load()` into `Ontology.offline_columns`. Per entry: sheet, source column, target table, target column, type STRING, join key.
- `project()`, `gold_types.py`, `entities.json` and the DBX-01 DDL do not change. Offline values never enter `project()` output.
- Attach after `project()` dedup, by the gold key column (claims `aggregate_id`, rebate `settlement_id`, Rx `record_id`, coverage `coverage_record_id`) against the row's own `source_sheet`. Row count stays `len(project(entity).rows)`. A gold row with no workbook match gets NULL. A join key that matches more than one workbook row fails closed before any write.
- Workspace types are authoritative: STRING, rendered with `str()` of the workbook cell. The contract BIGINT/DOUBLE applies to DBX-01 columns only.
- The load DESCRIBEs every target before the first write and requires `GOLD_TYPES` columns plus offline targets. It never creates columns; a fresh target needs the documented manual column add.

## Consequences

- Positive: no change to shared build code or the DBX-01 contract; unmatched or ambiguous data is visible, not silent.
- Negative: two column sources per table (committed map plus offline mapping) until a later story folds the 10 columns into the DDL; a fresh catalog or schema fails the pre-check until a human adds them; offline values are text, so numeric use needs a cast.
- Reversible? Medium. Folding the columns into `gold_types.py` and the DDL needs a table migration once data is loaded, and a new decision.
