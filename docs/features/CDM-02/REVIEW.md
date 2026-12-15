# Code Review — feature/CDM-02 (working tree, uncommitted)

- Date: 2026-12-15
- Mode: story (standalone; supersedes the gate-mode report)
- Files reviewed: 16 (domain.py, 7 test files, domains/commercial.json, pyproject.toml, project-commands.yaml, README.md, data.md, feature docs)
- Verdict: PASS

## Executive summary

`domain.py` reuses the deploy/load seams and defines no second warehouse, retry or settings. D-02 holds: the pre-flight is read-only and no `SET TAGS` is issued before it passes. D-03 holds: collect-all, exit 3, no override flag. D-08 as corrected (owner or explicit `APPLY TAG` per object, plus `USE SCHEMA` on the schema) is implemented at `domain.py:283-294` and tested (`test_domain_preflight.py:33-35,124-141`). D-09 (no narrowing, T-12 skipped) is recorded and consistent with the code. No source outside CDM-02 changed: tracked diff is README.md, project-commands.yaml, data.md, pyproject.toml plus state/activity; `ontology/`, `deploy.py` and `load.py` are untouched. A grep for hosts, tokens and profile strings over committed text, the CDM-02 docs and the live logs found none. No blockers. One Medium, four Low.

## Context loaded

Rules active: surgical-changes, reusability-baseline, security-baseline, pattern-consistency, performance-baseline, concise-output. Story CDM-02. PRD, PLAN, tasks.json, DECISIONS (D-01..D-09), DATA-DESIGN, research, `data.md` commercial-domain contract: found. PR body: n/a.

## Findings summary

| Severity | Count | Category distribution |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 0 | — |
| MEDIUM | 1 | contract-drift (1) |
| LOW | 4 | module-structure (1), safety (1), testability (1), docs (1) |

Categories: scope-creep 0, adr-violation 0, contract-drift 1.
File buckets: Services 1, Tests 7, Config 3, Docs 5+.

## Previous findings

| Id | Status | Note |
|---|---|---|
| F-1 non-owner 34 vs 28 | Accepted | D-09 records the decision and the 62.4 s measurement; budget is warn-only (D-04). Residual: no test counts the non-owner path (see F-6). |
| F-2 api-surface row | Open | See F-2 below. |
| F-3 dangling comment | Open | See F-3 below. |
| F-4 case-sensitive conflict match | Open | See F-4 below. |
| F-5 verified-facts tags | Open | See F-5 below. |

## Detailed findings

### MEDIUM

#### F-2 — contract-drift: new CLI has no api-surface row
- Category: contract-drift
- Path: `docs/specs/python/api-surface.md` (no `context-layer-domain` row); entry at `pyproject.toml:20`
- Source: review-assessment contract-drift (new surface)
- Description: New `[project.scripts]` entry with no row. `data.md` is updated, so the produced contract itself is not stale.
- Suggested fix: Append the row (cli, `context-layer-domain`, `src/context_layer/commercial/domain.py:main`, link to data.md commercial-domain).

### LOW

#### F-3 — module-structure: dangling comment
- Path: `src/context_layer/commercial/domain.py:91`
- Source: reusability-baseline
- Description: `# Privileges that satisfy the grant check (D-08).` has no constant beneath it.
- Suggested fix: Delete the comment.

#### F-4 — safety: conflict match is case-sensitive, read-back is casefolded
- Path: `src/context_layer/commercial/domain.py:248` vs `:400-405`
- Source: security-baseline (validate at boundary)
- Description: `row[0] in members` could miss a conflicting tag if UC returns another case. The write is an upsert and read-back catches the result afterwards, so impact is low.
- Suggested fix: Casefold `row[0]` and `members` in the pre-flight conflict loop.

#### F-5 — docs: verified-facts.md not updated with tag facts
- Path: `docs/specs/databricks/verified-facts.md` (plan item F-15, T-01)
- Source: tasks.json T-01 `files[]` F-15; REQUIREMENTS C-1
- Description: SET TAGS syntax, string-literal-only values, persistence over OPTIMIZE and overwrite are recorded only in SPIKE.md. F-15 was planned and not done.
- Suggested fix: Add the verified tag facts, citing SPIKE.md.

#### F-6 — testability: non-owner path and live denial unverified
- Path: `tests/commercial/test_domain_perf.py:51-60`; tasks.json T-10 (deferred)
- Source: DECISIONS D-04, D-08 (group grants unverified until T-10)
- Description: The count test covers only the owner path (20 statements). The non-owner path (34) has no count test. T-10 (live denial) is deferred by user decision, so live denial and group-inherited grants are untested; offline denial tests cover the logic. Re-open T-10 before any further gold write.
- Suggested fix: Add a grants-only count test; keep T-10 as a carry-forward (see below).

## What went well

- Pre-flight ordering and fail-closed behaviour match D-02/D-03/D-08, with tests asserting zero `domain` statements on denial.
- Definition validated before any connection; owner never reaches SQL; value inlined only after regex validation.
- Errors report class names only; no host, token or profile in any text.
- Live results (T-11, T-13, T-14) recorded honestly, including the 62.4 s overrun and the skipped UI check.

## Recommendation

PASS

Optional before merge: F-2, F-3, F-5 are trivial edits. Carry-forward for the orchestrator or human: T-10 live denial test (deferred, no second identity) and the Catalog Explorer UI check not performed in T-14. `impl` in state.json is still null and validation is `partial` (5 manual TCs pending).
