# ADR-0005: Gold load is a per-table full refresh, TRUNCATE then batched INSERT

- Status: Accepted
- Date: 2026-12-14
- Deciders: project owner (story DBX-02 decision log; plan DBX-02 D-02)

## Context

DBX-02 loads 12 managed Delta tables that Genie reads. Reruns must give identical content and counts (AC 3), and a QA or config failure must write nothing (AC 2). Inserts are batched at 500 rows per statement, and an empty projection is a legal result, so a single atomic `INSERT OVERWRITE ... VALUES` cannot cover every case. No cross-table transaction exists in Delta.

## Decision

All pre-write checks (ontology, QA, join keys, one `information_schema.columns` query for every target table) finish before the first TRUNCATE. Then, per table in ontology order (dimensions first): `TRUNCATE TABLE`, then one `INSERT INTO ... VALUES` per batch of up to 500 rows. After all tables load, one `UNION ALL` `COUNT(*)` query reconciles every table. The load never issues DROP, ALTER, CREATE, GRANT or DELETE. A statement failure after retries stops the run (exit 3). A reconciliation mismatch is reported for every table, then exits 3. For 12 tables this is 26 statements (D-08).

## Consequences

- Positive: rerun is the recovery path; idempotent by construction; no key-based merge logic; least-privilege statement set.
- Negative: not atomic. A failure after TRUNCATE leaves that table empty or partly filled until the next successful run, and Genie can read it meanwhile. No cross-table consistency; concurrent loads are not serialised.
- Reversible? Yes, mechanically: switch to `INSERT OVERWRITE` for the first batch or to `MERGE` on the gold key. No data migration, because tables are always rewritten in full.
