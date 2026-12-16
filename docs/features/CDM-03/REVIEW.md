# Code Review — feature/CDM-03 (gate round 3, final)

- Date: 2026-12-16
- Mode: branch (gate, report-only; working tree vs main, anchor d11fbb17b3aa)
- Files reviewed: pages.py, 6 test files, workbook.py (call path), api-surface.md, README.md, data.md, ADR-0007, pyproject.toml, 12 page JSON
- Verdict: PASS

## Executive summary

Round-2 F-1 and F-2 are closed. `_READ_ERRORS` now covers every exception the `workbook.read_all` path raises; probing the real reader with the corrupt-workbook files in the repo root gave no escape. The four `test_f1_*` tests drive the real reader and each would fail on the old tuple. The api-surface row matches the table format. No CRITICAL or HIGH issues on the branch. Open: the unrelated settings edit (F-3) and stray probe files in the repo root (F-6), both commit-hygiene.

## Findings summary

| Severity | Count | Category distribution |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 0 | — |
| MEDIUM | 2 | scope-creep (2) |
| LOW | 3 | integration (1), testability (2) |

## Round-2 verification

### F-1 — closed
- Call path: `workbook.read_all` = `openpyxl.load_workbook` + `iter_rows`; failures come from `zipfile` open/member read, openpyxl, and the XML parser.
- Tuple (`pages.py:94-105`): `OSError` (missing file, bzip2 corrupt, bad IO), `ValueError`, `KeyError` (missing member), `BadZipFile` (bad zip, CRC, overlap, truncation), `InvalidFileException` (extension), `ParseError` (XML), `zlib.error` (deflate), `LZMAError`, `NotImplementedError` (unknown method), `RuntimeError` (encrypted).
- Empirical: ran `read_all` on 13 corrupt fixtures (deflate x3, lzma, bzip2, encrypted, unsupported method, truncated, EOF). Each raised a type in the tuple or read cleanly. `EOFError` did not reproduce; the stated reasoning for omitting it (truncation caught as `BadZipFile` first) holds on this Python.
- Residual (LOW, F-4): `EOFError` is still reachable in theory from `zipfile` on a file cut mid-read. Not reproducible here and documented in the code comment.
- Tests (`test_pages_cli.py:311-329`): `main()` is called with the default `read_sheets=workbook.read_all` on bytes written to a real file, so the real reader runs. Each asserts exit 1, one ERROR record with `cannot read workbook: <Class>`, no `exc_info`, no sentinel, nothing written. Old tuple lacked `zlib.error`, `LZMAError`, `NotImplementedError`, `RuntimeError`, so each of the four would have escaped as a traceback.
- Weak spot (LOW, F-5): the deflate test asserts the substring `"error"`, which matches any class ending in `error`. It would not distinguish `zlib.error` from `BadZipFile`... but `BadZipFile` does not contain `error`, so it does discriminate; tighten to `zlib.error` is optional.

### F-2 — closed
`docs/specs/python/api-surface.md:15` adds `| cli | context-layer-pages (...) | src/context_layer/commercial/pages.py:main | — |`. Same four columns and `—` contract cell as the three sibling `cli` rows.

## Detailed findings

### MEDIUM

#### F-3 — scope-creep: unrelated settings edit in the tree (open since round 1)
- Path: `.claude/settings.json`
- Source: tasks.json `file_plan` (file absent); `rules/surgical-changes.md`
- Description: Modified; no CDM-03 task touches it.
- Suggested fix: do not stage it in the CDM-03 commit.

#### F-6 — scope-creep: probe artefacts untracked in repo root
- Path: `bzip2.xlsx c12.xlsx c14.xlsx deflate_*.xlsx encrypted.xlsx eof.xlsx lzma.xlsx trunc_*.xlsx unsupported.xlsx`, `data/~$Pharma_...xlsx` (Excel lock file)
- Source: tasks.json `file_plan` (absent); `rules/surgical-changes.md`; `.gitignore` has no pattern for them
- Description: Corrupt-zip probes from the F-1 investigation; `.xlsx` at root is not ignored, so `git add -A` would commit them. Tests generate their own fixtures and do not use these.
- Suggested fix: delete them and the lock file; stage by explicit path.

### LOW

#### F-4 — integration: `EOFError` not in `_READ_ERRORS`
- Path: `src/context_layer/commercial/pages.py:94`
- Source: AF-07 (cover what `read_all` raises)
- Description: Not reproducible with any fixture tried; documented omission. Fail mode is a traceback with nothing written.
- Suggested fix: none required; add the type if it ever reproduces.

#### F-5 — testability: loose class-name assertion
- Path: `tests/commercial/test_pages_cli.py:314`
- Source: `rules/surgical-changes.md` n/a; test quality
- Description: asserts `"error"` rather than `zlib.error`.
- Suggested fix: optional, assert `cannot read workbook: error`.

#### F-7 — testability: real-workbook tests depend on an uncommitted file (carried)
- Path: `tests/commercial/test_pages_cli.py:92`, `tests/commercial/test_pages_perf.py:24`
- Source: D-04, D-05
- Description: Two skips seen locally; guards keep CI green.
- Suggested fix: none.

## Whole-branch check

No new CRITICAL or HIGH. ADR-0007 and D-01..D-05 honored; no literal domain name; atomic per-page writes after in-memory plan; messages carry field and Rule ID, never cell values; no new dependency; contract `data.md#business-page` matches behavior.

## Recommendation

PASS. Before merge: remove the probe files (F-6), do not stage `.claude/settings.json` (F-3), record the workbook full sha256 in the PR body (D-04), list F-4/F-7 in the PR `## Carry-forward`.
