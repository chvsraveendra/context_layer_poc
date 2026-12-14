# python verified facts

<!-- BEGIN VERIFIED FACTS -->
<!-- Owned by skill `deep-scan-verification` (/arh-init Phase 6) — `harness fill` never -->
<!-- edits between these markers. Empty until a brownfield deep scan approves facts here. -->
<!-- Each bullet ends in (see file:line); the file it cites is this fact's proof. -->
<!-- Each bullet is followed by a one-line read-only proof command (grep, ls) that re-proves it. -->
<!-- Kept byte-for-byte by `harness fill`. -->

- `DATA_SHEETS` is a frozenset of 7 sheets: 4 feeds, 3 masters (see src/context_layer/commercial/ontology.py:14)
<!-- proof: grep -n "^DATA_SHEETS = frozenset" src/context_layer/commercial/ontology.py -->
- `REBATE_TOLERANCE_USD = 0.02` (see src/context_layer/commercial/qa.py:16)
<!-- proof: grep -n "^REBATE_TOLERANCE_USD = 0.02" src/context_layer/commercial/qa.py -->
- `TIERS = frozenset({1, 2, 3, 4})` (see src/context_layer/commercial/qa.py:17)
<!-- proof: grep -n "^TIERS = frozenset({1, 2, 3, 4})" src/context_layer/commercial/qa.py -->
- Q02 is exact: paid + rejected == submitted (see src/context_layer/commercial/qa.py:44)
<!-- proof: grep -n "paid+rejected" src/context_layer/commercial/qa.py -->
- `CHECKS` tuple registers Q01-Q08; `run_all` returns Failure records; an empty list means pass (see src/context_layer/commercial/qa.py:111)
<!-- proof: grep -n "^CHECKS: tuple" src/context_layer/commercial/qa.py -->
- Q08 skips sheets not in `DATA_SHEETS` (see src/context_layer/commercial/qa.py:103)
<!-- proof: grep -n "sheet not in DATA_SHEETS" src/context_layer/commercial/qa.py -->
- `ontology.py` imports only stdlib (see src/context_layer/commercial/ontology.py:6-11)
<!-- proof: grep -n "^import\|^from" src/context_layer/commercial/ontology.py -->
- `qa.py` imports only `ontology.DATA_SHEETS` from the package (see src/context_layer/commercial/qa.py:12)
<!-- proof: grep -rn "^from context_layer\|^import context_layer" src -->
- `openpyxl` is imported only in `workbook.py` (see src/context_layer/commercial/workbook.py:7)
<!-- proof: grep -rn "^import openpyxl" src -->
- The workbook opens with `read_only=True, data_only=True` (see src/context_layer/commercial/workbook.py:12)
<!-- proof: grep -n "openpyxl.load_workbook(path, read_only=True, data_only=True)" src/context_layer/commercial/workbook.py -->
- No logging or `print` under `src` (see src/context_layer/commercial/; expect no match)
<!-- proof: grep -rn "logging\|print(" src -->
- `entities.json` has 13 entities: 7 dim, 5 fact, 1 meta (see ontology/commercial/entities.json)
<!-- proof: grep -c '"kind":' ontology/commercial/entities.json -->
- 12 entities map to `commercial_*` gold tables; `AllFacts` has `gold_table` null (see ontology/commercial/entities.json:56)
<!-- proof: grep -c '"gold_table": "commercial_' ontology/commercial/entities.json -->
- `FormularyCoverage` and `UtilizationAgg` share key `Coverage_Record_ID` with different grains (see ontology/commercial/entities.json:46, :52)
<!-- proof: grep -n '"key": "Coverage_Record_ID"' ontology/commercial/entities.json -->
- `relations.json` has 14 relations (see ontology/commercial/relations.json)
<!-- proof: grep -c '"subject":' ontology/commercial/relations.json -->
- `qa_checks.json` carries ids Q01-Q08 (see ontology/commercial/qa_checks.json)
<!-- proof: grep -c '"id": "Q0' ontology/commercial/qa_checks.json -->
- `rules.json` has 12 rules (see ontology/commercial/rules.json)
<!-- proof: grep -c '"id"' ontology/commercial/rules.json -->
- The seed script writes only `rules.json` and `qa_checks.json`; `entities.json` and `relations.json` are hand-authored (see scripts/seed_commercial_ontology.py:46-47)
<!-- proof: grep -n "_write(CONFIG_DIR" scripts/seed_commercial_ontology.py -->
- Tests use stdlib `unittest`, no pytest; run with `PYTHONPATH=src` (see tests/commercial/test_ontology.py:5)
<!-- proof: grep -rn "^import unittest" tests -->
- `tests/` and `tests/commercial/` have no `__init__.py`, so `discover -s tests` finds 0 tests (see tests/)
<!-- proof: ls tests/__init__.py tests/commercial/__init__.py -->
- `test_ontology.py` pins 9 intentionally unmapped columns (see tests/commercial/test_ontology.py:31)
<!-- proof: grep -n "def test_unmapped_fields_are_the_known_open_items" tests/commercial/test_ontology.py -->
- The seed script inserts `src` into `sys.path` itself (see scripts/seed_commercial_ontology.py:16)
<!-- proof: grep -n "sys.path.insert(0" scripts/seed_commercial_ontology.py -->
<!-- END VERIFIED FACTS -->
