# Code Review — CDM-01 (feature/CDM-01, uncommitted working tree) — re-review

- Date: 2026-12-15
- Mode: story
- Files reviewed: 19 (CDM-01 scope; `load.py` and `deploy.py` unmodified per `git status`)
- Verdict: PASS

Context loaded.
  Rules active: 7 (concise-output, context-economy, pattern-consistency, performance-baseline, reusability-baseline, surgical-changes, security-baseline)
  Story id: CDM-01
  PRD/Plan: PLAN.md, REQUIREMENTS.md, tasks.json, DECISIONS.md D-01..D-11, FLAGS.md, research, ADR-0001/0005/0006
  Contract: `docs/requirements/data.md` (CDM-01 produces none; consumes `gold-delta-schema`, `offline-added-columns`)

## Executive summary

Re-review of the plan / probe / apply / read-back CLI. F-2 and F-3 from the first review are fixed. F-1 (api-surface row) and F-4 (no-MODIFY denial path, carry-forward R1) remain open. No CRITICAL or HIGH. ADR-0005 holds (no ALTER in `load.py`), D-01 seam reuse and D-10 are implemented, D-11 is a recorded one-off, and no credential literal exists in any CDM file. `pytest tests/commercial` 253 passed, `ruff check` clean, `mypy` clean.

## Categorisation

| Category | Files |
|---|---|
| Services | `src/context_layer/commercial/comments.py` |
| Config | `ontology/commercial/column_comments.json`, `pyproject.toml`, `docs/config/project-commands.yaml` |
| Tests | `tests/commercial/test_comments*.py` (6), `comments_fakes.py` |
| Docs | `README.md`, `docs/requirements/data.md`, `docs/features/CDM-01/*`, `docs/test-cases/CDM-01/*` |

## Previous findings

| Prev | Status | Evidence |
|---|---|---|
| F-1 api-surface row | OPEN | `docs/specs/python/api-surface.md` still lists only `context-layer-load` |
| F-2 `tmp/patch.py` | RESOLVED | `tmp/` is an empty directory; `git status` shows no stray script |
| F-3 TC-08 false PASS | RESOLVED | `ColumnComment.dataset` (`comments.py:97`), `missing_columns` returns records (`:319`), `_gate_report` prints `(dataset ...)` (`:432`); `test_comments.py:251` asserts `commercial_rx_fact.brand_name (dataset IQVIA Rx Sample)` |
| F-4 denial path untested live | OPEN (R1) | TC-26 `last_run` is null; `out/cdm01-t09-preflight.log` shows only modifiable tables |
| F-5..F-9 (LOW) | OPEN, unchanged | see below |

## Findings summary

| Severity | Count | Category distribution |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 0 | — |
| MEDIUM | 2 | contract-drift (1), integration (1) |
| LOW | 7 | scope-creep (1), module-structure (1), docs (1), integration (2), testability (2) |

ADR violations: 0. Scope-creep: 1. Contract-drift: 1.

## Detailed findings

### MEDIUM

#### F-1 — contract-drift: new CLI has no api-surface row (still open)
- Path: `pyproject.toml:19`, `src/context_layer/commercial/comments.py:479`
- Source: review-assessment contract-drift (new surface); `docs/specs/python/api-surface.md`
- Description: `context-layer-comments` ships as a `[project.scripts]` entry with no inventory row. The plan's `file_plan` has no entry for `api-surface.md`, which is why it was missed.
- Fix: append `| cli | context-layer-comments ([project.scripts]) | src/context_layer/commercial/comments.py:main | — |`.

#### F-4 — integration: privilege denial path unverified live (still open, R1)
- Path: `src/context_layer/commercial/comments.py:324-354`, `docs/test-cases/CDM-01/manual.json` (TC-26)
- Source: D-04; carry-forward `R1-privilege-check-unverified`
- Description: fake-backed tests cover routing to exit 3. Live, only the MODIFY identity ran, so "denied -> exit 3, nothing written" and ownership-derived MODIFY are unproven. TC-26 is correctly left unrun, not marked PASS.
- Fix: run `--preflight-only` under a no-MODIFY identity and attach evidence, or keep R1 open and name it in the PR body.

### LOW

- F-5 scope-creep (open): `docs/requirements/data.md` adds `commercial-domain` (CDM-02) and `business-page` (CDM-03) sketches. `data.md` is not in `file_plan`. Note in the PR that these are intake artefacts.
- F-6 module-structure (open): `comments.py:39-61` imports `load._execute` and `deploy._default_connect`, beyond D-01's named private list. Add both to D-01.
- F-7 docs (open): `README.md:138-139` states equality only; D-06 also fails a dictionary-sourced comment carrying the draft prefix. Add one sentence.
- F-8 integration (open): D-03 is not annotated against D-11 (live 201.2 s vs modelled 106.5 s). Add a note that the TC-21 model understates live latency.
- F-9 testability (open): D-10 `_measure_names` is covered only through the real workbook; no synthetic-ontology unit, no check that other datasets are unaffected.
- F-10 integration (new): state `pending_carry_forward` entry `CDM-01-TC-28` says run 2 is not evidenced live, but TC-28 `last_run` (manual.json) now cites run 2 (`out/cdm01-tc28-run2.log`, before/after JSON, all exit 0). Evidence sits in `out/`, which is gitignored. Resolve the entry with the evidence or copy the logs under `docs/features/CDM-01/evidence/`.
- F-11 testability (new): TC-21 `last_run` verdict is PASS while its own `budget.budget_pass` is false (live 201.2 s). Defensible as the model test, and D-11 accepts the overrun, but the record reads as a green budget. Add a note citing D-11.

## Verified (no finding)

- ADR-0005: no `ALTER` in `load.py`; `load.py`/`deploy.py` unchanged; TC-24 pins it.
- D-01: `with_retry`, `validate_identifier`, `resolve_settings`, `sql_literal`, `PATIENT_COLUMNS` imported, not redefined; no new `EXIT_*`.
- D-10: `_measure_names` (`comments.py:140`) maps `ESI Ascent Sample.Illustrative_Rebate_USD` to `rebate_amount_usd`.
- D-11: accepted one-off; `apply_comments` warns past `APPLY_BUDGET_S`, never aborts (`:397`).
- Security: grep for token-shaped literals (`dapi`, `Bearer`, key/secret/password assignments, `ghp_`, `AKIA`) over CDM source, tests, config, README, test cases and feature docs: no matches. Identifiers go through `validate_identifier` and backticks; text only through `sql_literal`; logs carry names, counts and error classes.
- Scope: `git status` shows no untracked stray scripts; every untracked path is a CDM artefact.
- Declared mods match `file_plan`: `pyproject.toml` (F-07), `project-commands.yaml` (F-08), `README.md` (F-09).
- TC-28 verdict matches its evidence (run 2 exit 0, 74/9, before/after identical). TC-08 verdict matches the test. TC-26 null is honest. TC-21: see F-11.

## What went well

- TC-08 fix is minimal and tested at `main()` level.
- Temp script removed; tree is clean of strays.
- Live apply result recorded as D-11 with its re-measure condition.

## Recommendation

PASS

No CRITICAL or HIGH and 2 MEDIUM. Before commit, append the api-surface row (F-1). Carry R1 (F-4) into the PR body until a no-MODIFY identity runs TC-26; the merge gate still lists it. LOWs can be folded in or deferred.
