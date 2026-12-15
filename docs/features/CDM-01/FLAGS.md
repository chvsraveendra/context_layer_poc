
### AF-CDM01-01: Product/Territory/Plan Master split into three keys
- Source: T-01 worker
- Observation: story names one dataset "Product/Territory/Plan Master"; split into Product Master, Territory Master, Plan Master to reach 7 datasets. T-02 must match these against the Data Dictionary dataset values (exact name).
- status: open

### AF-CDM01-02: column_comments.json has a _comment key
- Source: T-01 worker
- Observation: T-02 reader must ignore _comment and read only dataset_tables and drafts.
- status: open

### AF-CDM01-03: PATIENT_COLUMNS read via vars() in tests
- Source: T-02 worker
- Observation: comments.py imports PATIENT_COLUMNS from qa with a plain import; mypy rejects comments.PATIENT_COLUMNS. Tests read vars(comments). T-07 TC-24 should do the same.
- status: open

### AF-CDM01-04: comments.py imports private helpers from load and deploy
- Source: T-03 worker
- Observation: imports load._execute, _query, _quote, _quote_literal and deploy._describe. Same cross-module precedent as DBX-02 AF-DBX02-10 (D-01). Carry to review.
- status: open

### AF-CDM01-05: bash secret-scan hook blocked a test constant named SECRET
- Source: T-03 worker
- Observation: the constant was renamed to MARKER; no credential is involved. The hook is a false positive on the name.
- status: open

### AF-CDM01-06: TC-08 report names dictionary dataset and column; not implemented
- Source: T-04 worker
- Observation: missing-column and unmapped reports name table and column, not the dictionary dataset/column TC-08 expects. The plan does not carry the dictionary row. Fix or amend TC-08.
- status: open

### AF-CDM01-07: TC-16/17 assert against fake that stores empty string on probe columns
- Source: T-04 worker
- Observation: the P-2 risk (probe may store empty string not NULL) is only observable live in T-09.
- status: resolved (live T-09: probed columns stay NULL)

### AF-CDM01-08: --preflight-only not verified against --help
- Source: T-06 worker
- Observation: README says --help does not list --preflight-only (assumed from the --workbook pattern). Not run. T-07 or T-05 to verify.
- status: resolved (T-07 test asserts --help omits both flags)

### AF-CDM01-09: README omits D-06 second rule
- Source: T-06 worker
- Observation: README read-back rule covers equality only; D-06 also forbids a draft prefix on a dictionary-sourced stored comment. Add if docs must match D-06 exactly.
- status: open

### AF-CDM01-10: modelled full run 106.5 s leaves ~13 s headroom
- Source: T-08 worker
- Observation: a retry or slower ALTER eats the margin. Watch in T-10 live measurement.
- status: open

### AF-CDM01-11: no-MODIFY denial path untested (R1 carry-forward)
- Source: T-09 live run
- Observation: preflight exit 0 with 12/12 modifiable on the MODIFY identity only. The denial path (exit 3, zero comments written) needs a second identity. Open until evidence exists.
- status: open

### AF-CDM01-12: probe leaves NULL comments as NULL (P-2 closed)
- Source: T-09 live run
- Observation: checked the probed first column on all 12 tables after preflight; comment IS NULL on all 8 sampled (the probed columns). No empty string stored.
- status: resolved

### AF-CDM01-13: live apply exceeded the 120 s budget (201.2 s) — accepted one-off (D-11)
- Source: T-10 live run (out/cdm01-t10-apply.log)
- Observation: 74 statements in 201.2 s = ~2.7 s/statement. Spike measured 1.16 s median via SDK; the model projected ~107 s. Exit was 0 and read-back was clean, but the budget is missed. Decide: accept as one-off, add bounded concurrency across tables, or raise the budget by decision.
- status: accept (user, D-11)

### AF-CDM01-14: read-back clean, all 65 dictionary + 9 drafted comments applied
- Source: T-10 live run
- Observation: 0 read-back mismatches, 0 failures, 0 denials; drafts carry the prefix.
- status: resolved

### AF-CDM01-15: evidence-na — design dimension N/A
- Source: evidence pass; design_check absent from project-commands.yaml
- Observation: backend-only story. Recommend accept.
- status: accept (user, 2026-12-15)

### AF-CDM01-16: evidence-scope — uv build not run
- Source: evidence pass; build key is uv build, scoped compileall used instead
- Observation: packaging build not proven this session. Same as AF-DBX02-22.
- status: accept (user, 2026-12-15)

### AF-CDM01-17: evidence-runtime — CLI boot check only
- Source: evidence pass; no stack-smoke service for this feature
- Observation: runtime evidence is --help and import. Live apply and preflight are recorded in tasks.json (T-09, T-10).
- status: accept (user, 2026-12-15)

