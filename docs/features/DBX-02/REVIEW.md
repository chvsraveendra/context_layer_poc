# Code Review — DBX-02 (feature/DBX-02, working tree vs baseline f377e87)

- Date: 2026-12-15
- Mode: story
- Files reviewed: 26 changed or new (DBX-02 scope: 17; DBX-01 carry-over: 9). No `main` ref exists locally; diffed against HEAD.
- Verdict: PASS

Context loaded. Rules active: 8 (concise-output, context-economy, performance-baseline, project-standards, reusability-baseline, surgical-changes, pattern-consistency, security-baseline). Story id DBX-02. PRD/Plan/tasks/DECISIONS/DATA-DESIGN/research found. PR body n/a. Specs: python, databricks.

| Category | Files |
|---|---|
| Services | `load.py`, `ontology.py` (modified) |
| Config | `offline_columns.json`, `pyproject.toml`, `project-commands.yaml` |
| Tests | 7 `tests/commercial/test_load*.py` + `load_fakes.py` |
| Docs | `README.md`, `data.md`, DECISIONS/PLAN |
| DBX-01 carry-over (out of scope) | `deploy.py`, `gold_types.py`, `test_deploy.py`, `test_gold_*`, truststore dep |

## Executive summary

`load.py` gates (settings, ontology, QA, offline mapping, join-key uniqueness) before any connection, then runs a per-table TRUNCATE and batched INSERT with one `information_schema` column pre-check and one UNION ALL reconciliation (D-08). It reuses the DBX-01 seam, retry, settings and exit constants instead of duplicating them. SQL values are escaped literals and identifiers are validated and quoted. Offline values are attached after `project()` dedup with duplicate keys failing closed, as ADR-0006 requires. Verified now: mypy clean (23 files), ruff clean, 174 tests pass. No blocker. Three MEDIUM items are documentation and contract drift left behind by the D-08 optimisation.

strengths: gate order, seam reuse, escaping, fail-closed joins | warnings: 3 medium, 9 low | blockers: none

## Findings summary

| Severity | Count | Category distribution |
|----------|-------|-----------------------|
| CRITICAL | 0 | — |
| HIGH | 0 | — |
| MEDIUM | 3 | adr-violation (1), contract-drift (1), docs/testability-adjacent module truthfulness (1) |
| LOW | 9 | module-structure (3), design-patterns (1), testability (2), scope-creep (1), integration (1), docs (1) |

Scoped totals: scope-creep 1, adr-violation 1, contract-drift 1.

## Detailed findings

### MEDIUM

#### F-1 — adr-violation: ADR-0005 not amended after D-08
- Path: `docs/adr/0005-full-refresh-truncate-then-insert.md` Decision; code `src/context_layer/commercial/load.py:376-462`
- Source: ADR-0005 (per-table `SELECT COUNT(*)`; DESCRIBE of every table; "mismatch reported for every table") vs DECISIONS.md D-08 (`adr:—`)
- Description: D-08 replaced per-table COUNT with one UNION ALL after the last table and DESCRIBE with one information_schema query. ADR-0005 still states the old shape and D-08 neither amends nor supersedes it. Behaviour intent (full refresh, pre-checks before TRUNCATE, all mismatches reported) is preserved, so this is stale record, not broken behaviour.
- Suggested fix: Amend ADR-0005 Decision to the D-08 shape and set D-08 `adr: ADR-0005` (or add a superseding ADR).

#### F-2 — docs: README and PLAN describe the pre-D-08 flow
- Path: `README.md:99-105`, `docs/features/DBX-02/PLAN.md:7,36`
- Source: review-assessment Docs (truthful claims); D-08
- Description: README says per-table `COUNT(*)` and "`DESCRIBE TABLE` on every target table"; exit 3 row says "Stops at the first failure" though reconciliation mismatches are reported for all tables. PLAN §1/§3 still says 48 statements and "DESCRIBE all 12". Users reading the README get the wrong statement set (matters for grants: the load now needs `information_schema` read).
- Suggested fix: Update README to "one `information_schema.columns` check" and "one UNION ALL COUNT after the last table"; correct the exit 3 wording; add a one-line D-08 pointer in PLAN §1.

#### F-3 — contract-drift: new CLI has no api-surface row
- Path: `pyproject.toml` `context-layer-load`; `docs/specs/python/api-surface.md`
- Source: review-assessment contract-drift (new surface, Medium)
- Description: The new `[project.scripts]` command has no inventory row. The file says N/A, and `build` and `deploy` also have no rows, so the gap predates this story but this diff adds a third undocumented command. No `produced_by: DBX-02` contract exists, so no High drift.
- Suggested fix: Append one `cli` row for `context-layer-load` (`load.py:465`, contract `—`), ideally with the two existing commands.

### LOW

- **F-4 module-structure — `--help` shows deploy usage and hides `--workbook`** (AF-14). `load.py:246-251`. Source: D-06 (limit recorded) and README. Misleading for a command named load, but documented and cheap. Fix: a load-specific usage string, or add `--workbook` to the shared parser's help.
- **F-5 module-structure — cross-module private use** (AF-10). `load.py:354,421,434,494` use `deploy._describe`; `load.py:484` uses `deploy._default_connect`. `with_retry` is public, so the flag overstates it. Source: reusability-baseline "public APIs are intentional". Fix: rename `_describe` to a public name in a DBX-01 follow-up.
- **F-6 module-structure — duplicated `_quote` and `_execute`** (AF-07). `load.py:96,372` repeat `deploy._quote`/`_execute`. Source: reusability-baseline DRY. Two one-liners; fix with F-5.
- **F-7 design-patterns — ADR-0006 join-key wording** (AF-02). ADR-0006 names the lowercase gold column; `offline_columns.json` stores the workbook column and code lowercases it (`load.py:172,216`). Works, and `validate_offline` guards a mismatch. Fix: one line in ADR-0006 or `OfflineColumn` docstring.
- **F-8 testability — no end-to-end INSERT value check against workbook cells** (AF-17). Attach is covered at plan level in `test_load_offline.py`, escaping at `insert_statements` (AF-19). Fix: one full-load test asserting a known row's INSERT text.
- **F-9 testability — `# type: ignore[method-assign]` in count-mismatch test** (AF-12) and patched `read_all`/`qa.run_all` (AF-16). Accepted pattern. Fix: fake option for a count offset.
- **F-10 integration — COUNT failure exits 3** (AF-13). `load.py:433-435`. Matches FR-1 (statement failure and mismatch are both 3). Accept as intended; add one sentence to the README exit row.
- **F-11 docs — `load.py` module docstring says "Part 1 (pure, no warehouse)"** (`load.py:3`), now untrue. Fix: reword.
- **F-12 scope-creep — files outside `file_plan`** — `docs/requirements/data.md` (new `offline-added-columns` section, upstream-authored, consumed by this story) and `project-commands.yaml` preflight uses import smokes instead of the planned `--help` (F-06). Source: tasks.json `file_plan`. Fix: note in PR body; no revert.

## Known-item disposition

| Flag | Rating |
|---|---|
| AF-02, 07, 10, 12, 13, 14, 16, 17, 19 | LOW (F-4 to F-10 above) |
| AF-09 `main()` signature | No finding. Same shape as `deploy.main`; `connect=None` defers the SDK import behind the gates (comment at `load.py:483`) |
| AF-18 TC-37 scans whole README | Accepted note, no finding |
| AF-11, AF-15 | Resolved: refresh loop exists; mypy clean |
| AF-22 `uv build` not run | Open, not exercised here; run before merge |
| Stale test names `test_startup_*_exits_2` (`test_deploy.py:305,317`, assert exit 4) | LOW, DBX-01 file, out-of-scope carry-forward |

## Out-of-scope carry-forward (DBX-01)

`truststore` dependency in `pyproject.toml`, `DBX-01/tasks.json` churn (350 lines), README deploy section, `gold_types.py`/`deploy.py`. No serious finding; do not block DBX-02.

## What went well

- Gates and zero warehouse contact on failure paths, plus a measured fix (145 s to 81 s) recorded as D-08 instead of a silent change.
- Reconciliation guards the non-idempotent INSERT retry: a double-applied batch shows as a count mismatch (exit 3).
- Security: no credential or host in logs, patient guard retained, offline mapping rejects patient columns and shadowed typed columns.
- `build.py` and `entities.json` untouched; `Ontology.offline_columns` defaults to `()`.

## Recommendation

PASS

Merge-ready after F-1 and F-2 (docs only) and F-3. Run `uv build` once (AF-22). Security review next.
