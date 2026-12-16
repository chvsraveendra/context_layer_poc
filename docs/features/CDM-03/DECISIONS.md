# CDM-03 — Decisions

Decision log for CDM-03 (12 business pages R01-R12). PLAN.md §1 points here. Story decisions (Q1 skip-and-report, Q2 12 pages, duplicate IDs fail closed, domain from `domains/commercial.json`, atomic write, serialization) are in `docs/stories/CDM-03.md` and REQUIREMENTS.md and are not repeated.

### D-01: New `pages.py` with a pure plan step and an I/O step; paths and sources are `main()` keyword arguments, not CLI flags · blast:feature · rev:mechanical · adr:—

**Context**: Tests need a temp output directory, a fake workbook and a fake definition. The requirement gives only one CLI flag (`--workbook`). `workbook.read_all` and `domain.read_definition` must not change signature, and `read_definition` needs an `Ontology` to validate `member_tables`.

**Decision**: `src/context_layer/commercial/pages.py` follows `domain.py`: constants and pure functions first (`select_rows`, `build_page`, `render`, `decide`), then I/O (`write_pages`, `main`). `main(argv, *, out_dir=PAGES_DIR, definition_path=DEFINITION_PATH, config_dir=DEFAULT_CONFIG, read_sheets=workbook.read_all)` exposes the only CLI flag `--workbook`; the rest are test seams, so no config switches reach users. The ontology is loaded with `ontology.load(config_dir)` (as `domain._prepare` does) and passed to `read_definition`; a load or definition failure exits 1. Limit: no `--out` flag; add one if a second output location is ever needed.

### D-02: Page file location, frozen schema and never-overwrite rule · blast:data · rev:medium · adr:ADR-0007

**Context**: CDM-04 writes certification records into these files and consumes `data.md#business-page`. The schema, directory and overwrite rule outlive CDM-03, and a later change migrates human-edited files.

**Decision**: `business-pages/commercial/<page_id>.json`, committed; `schema_version = 1`, 10 keys; skip rules per FR-4. Full text in ADR-0007; the concrete shape is filled in `docs/requirements/data.md#business-page` at plan time.

### D-03: Atomicity is per page (temp file in the output directory, then `os.replace`), not a directory swap · blast:feature · rev:mechanical · adr:—

**Context**: FR-5 requires no partial page and an exit-3 list of pages written. A directory-level swap would also replace certified pages' siblings and break the "0 bytes changed" rule for skipped pages.

**Decision**: Render and decide all 12 in memory, then per page write `<id>.json.tmp` in the output directory and `os.replace` it; unchanged and skipped pages are never opened for writing. On `OSError`, remove the temp file, stop, exit 3, log the page ids already written. Limit: a failure mid-run leaves a mix of new and old pages, each complete; a rerun converges. Switch to a staging directory only if all-or-nothing across files is ever required.

### D-04: The workbook is not committed by this story; its sha256 is the reproducibility record · blast:feature · rev:mechanical · adr:—

**Context**: The workbook has uncommitted changes (40 rules); research risk 9. R01-R12 text equals HEAD, so committing it is not needed to reproduce the 12 pages, and the file also carries unrelated edits.

**Decision**: CDM-03 does not stage `data/*.xlsx`. The run report prints the sha256 prefix (FR-6); the implementation PR body records the full hash of the workbook used to generate the committed pages.

### D-05: Test layers use stdlib `unittest` files, following the CDM-02 split · blast:feature · rev:mechanical · adr:—

**Context**: Test-case layers are integration, performance, security and contract, but the project has no separate runner (`pytest` discovers `unittest` classes). CDM-02 already splits `test_domain.py`, `_contract`, `_perf`, `_security`.

**Decision**: `test_pages.py` (plan and validation), `test_pages_cli.py` (I/O and exit codes), `test_pages_security.py`, `test_pages_contract.py`, `test_pages_perf.py`, with `pages_fakes.py` for in-memory sheets. No new runner, so no runner-setup task. The performance test measures the real workbook and skips with a reason when the file is absent.
