# CDM-01 spike results (TC-27, TC-26 partial)

Target: `lifesciences`, warehouse `cef56055e0d1f730`. Scratch schema `pharma.cdm01_spike`, dropped after the run. No gold table was altered.

## Measurements (TC-27)

| Item | Result |
|---|---|
| (a) ALTER COMMENT round-trip, SDK (n=10) | min 1.00 s, median 1.14 s, max 1.59 s, mean 1.16 s |
| (a) ALTER COMMENT round-trip, CLI `aitools query` | ~3.5 s (CLI process overhead; not the production path) |
| (b) Cold start, STOPPED → RUNNING | 4.4 s |
| (c) Multi-clause `ALTER COLUMN a COMMENT ..., ALTER COLUMN b COMMENT ...` | NOT supported (syntax error). One statement per column. |
| (c) Two single statements | Supported |
| (d) Max comment length | 64,000 chars accepted and stored in full (read back: 64000). 128,000 rejected: INVALID_PARAMETER_VALUE. Limit is between 64,000 and 128,000. |

## Apply budget (set-by-spike)

- 74 statements (64 gold + 10 offline columns) × 1.16 s mean ≈ 86 s.
- Plus 4.4 s cold start and a pre-flight check (~2 s) ≈ 92 s projected.
- Budget: **120 s** (upper bound kept). Margin ≈ 28 s. The projection is from per-statement timing; a full apply run is not yet measured.
- Consequence: one statement per column (no multi-clause). Keep the 120 s budget; re-measure after the first real apply.

## Privilege check (TC-26): PARTIAL

- Only `lifesciences` is a valid profile. The identity has MODIFY (it created and altered the scratch table).
- The no-MODIFY identity is not available, so the fail-closed path is untested.
- `SHOW GRANTS ON TABLE pharma.commercial.commercial_rx_fact` returns no explicit grants. `DESCRIBE DETAIL` returned no owner value. Ownership of the real tables is unverified.
- Open: run the pre-flight check against the real tables with a no-MODIFY identity before the first apply.
