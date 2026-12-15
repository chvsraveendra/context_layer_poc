"""offline_columns.json matches data.md#offline-added-columns (ADR-0006, TC-42, TC-43)."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from context_layer.commercial import build, deploy, load, ontology, workbook
from context_layer.commercial.gold_types import GOLD_TYPES
from context_layer.commercial.qa import PATIENT_COLUMNS

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "ontology" / "commercial"
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONTRACT = ROOT / "docs" / "requirements" / "data.md"

_SECTION = re.compile(r"^### offline-added-columns\s*$(.*?)(?=^### |\Z)", re.MULTILINE | re.DOTALL)
_JOIN_KEY = re.compile(r'^  ([\w ]+): "(\w+)"\s*$', re.MULTILINE)
_TABLE = re.compile(r'^  (commercial_\w+): "([^"]*)"\s*$', re.MULTILINE)
_MAPPING = re.compile(r'^  ([\w ]+ Sample): "([^"]*)"\s*$', re.MULTILINE)

OfflineKey = tuple[str, str, str, str]  # (sheet, source column, table, column)

# Gold fact each feed sheet populates; data.md source_mapping is keyed by sheet only.
_SHEET_TABLE = {
    "Optum Claims Sample": "commercial_claims_fact",
    "ESI Ascent Sample": "commercial_rebate_fact",
    "IQVIA Rx Sample": "commercial_rx_fact",
    "Caremark Sample": "commercial_coverage_fact",
}


def _section() -> str:
    match = _SECTION.search(CONTRACT.read_text(encoding="utf-8"))
    if match is None:
        raise AssertionError("offline-added-columns section not found in data.md")
    return match.group(1)


def _published() -> tuple[dict[str, str], dict[str, dict[str, str]], set[OfflineKey]]:
    """(join keys by sheet, {table: {column: type}}, {(sheet, source, table, column)})."""
    text = _section()
    join_block = text.split("join_keys:", 1)[1].split("columns:", 1)[0]
    column_block = text.split("columns:", 1)[1].split("source_mapping:", 1)[0]
    mapping_block = text.split("source_mapping:", 1)[1].split("unmapped_in_workspace:", 1)[0]

    join_keys = dict(_JOIN_KEY.findall(join_block))
    types: dict[str, dict[str, str]] = {}
    for table, spec in _TABLE.findall(column_block):
        types[table] = dict(pair.split() for pair in spec.split(","))

    entries: set[OfflineKey] = set()
    for sheet, spec in _MAPPING.findall(mapping_block):
        for pair in spec.split(","):
            source, _, column = (part.strip() for part in pair.partition("->"))
            entries.add((sheet, source, _SHEET_TABLE[sheet], column))
    return join_keys, types, entries


class OfflineColumnsContractTest(unittest.TestCase):
    onto: ontology.Ontology

    @classmethod
    def setUpClass(cls) -> None:
        cls.onto = ontology.load(CONFIG)

    def test_ten_entries_with_per_table_counts(self) -> None:
        counts: dict[str, int] = {}
        for o in self.onto.offline_columns:
            counts[o.table] = counts.get(o.table, 0) + 1
        self.assertEqual(len(self.onto.offline_columns), 10)
        self.assertEqual(
            counts,
            {
                "commercial_claims_fact": 4,
                "commercial_rebate_fact": 1,
                "commercial_rx_fact": 1,
                "commercial_coverage_fact": 4,
            },
        )

    def test_entries_equal_published_source_mapping(self) -> None:
        _, _, published = _published()
        actual = {(o.sheet, o.source_column, o.table, o.column) for o in self.onto.offline_columns}
        self.assertEqual(actual, published)

    def test_columns_and_types_equal_published(self) -> None:
        _, types, _ = _published()
        actual: dict[str, dict[str, str]] = {}
        for o in self.onto.offline_columns:
            actual.setdefault(o.table, {})[o.column] = o.type
        self.assertEqual(actual, types)
        self.assertEqual({o.type for o in self.onto.offline_columns}, {"STRING"})

    def test_join_keys_equal_published_and_the_gold_key(self) -> None:
        published, _, _ = _published()
        keys_by_table = {
            e.gold_table: e.key for e in self.onto.entities.values() if e.gold_table and e.key
        }
        for o in self.onto.offline_columns:
            with self.subTest(sheet=o.sheet, column=o.column):
                self.assertEqual(o.join_key, published[o.sheet])
                self.assertEqual(o.join_key, keys_by_table[o.table])

    def test_caremark_synthetic_ndc_targets_coverage_fact(self) -> None:
        match = [
            o
            for o in self.onto.offline_columns
            if (o.sheet, o.source_column) == ("Caremark Sample", "Synthetic_NDC")
        ]
        self.assertEqual(
            [(o.table, o.column) for o in match], [("commercial_coverage_fact", "synthetic_ndc")]
        )

    def test_targets_are_not_in_the_committed_type_map(self) -> None:
        for o in self.onto.offline_columns:
            with self.subTest(table=o.table, column=o.column):
                self.assertIn(o.table, GOLD_TYPES)
                self.assertNotIn(o.column, GOLD_TYPES[o.table])

    def test_no_patient_identifier_column_is_mapped(self) -> None:
        patient = {c.lower() for c in PATIENT_COLUMNS}
        for o in self.onto.offline_columns:
            with self.subTest(column=o.column):
                self.assertNotIn(o.source_column.lower(), patient)
                self.assertNotIn(o.column.lower(), patient)


class ExitCodeContractTest(unittest.TestCase):
    """TC-41: the exit-code set is fixed; a shared value never changes meaning (AC 2)."""

    def test_exit_code_set_matches_documented_values(self) -> None:
        actual = {
            "OK": load.EXIT_OK,
            "CONFIG": load.EXIT_CONFIG,
            "QA": load.EXIT_QA,
            "STATEMENT": load.EXIT_STATEMENT,
            "WAREHOUSE": load.EXIT_WAREHOUSE,
        }
        self.assertEqual(actual, {"OK": 0, "CONFIG": 1, "QA": 2, "STATEMENT": 3, "WAREHOUSE": 4})

    def test_qa_exit_is_builds_qa_exit(self) -> None:
        self.assertEqual(load.EXIT_QA, build.EXIT_QA)
        self.assertEqual(build.EXIT_QA, 2)

    def test_shared_values_keep_one_meaning(self) -> None:
        self.assertEqual(load.EXIT_OK, build.EXIT_OK)
        self.assertEqual(load.EXIT_CONFIG, build.EXIT_CONFIG)
        self.assertEqual(deploy.EXIT_OK, build.EXIT_OK)
        self.assertEqual(deploy.EXIT_CONFIG, build.EXIT_CONFIG)
        self.assertEqual(deploy.EXIT_WAREHOUSE, 4)
        self.assertEqual(deploy.EXIT_STATEMENT, 3)

    def test_no_value_maps_to_two_meanings(self) -> None:
        codes = [
            load.EXIT_OK,
            load.EXIT_CONFIG,
            load.EXIT_QA,
            load.EXIT_STATEMENT,
            load.EXIT_WAREHOUSE,
        ]
        self.assertEqual(len(set(codes)), len(codes))
        self.assertNotIn(deploy.EXIT_WAREHOUSE, (build.EXIT_OK, build.EXIT_CONFIG, build.EXIT_QA))
        self.assertNotIn(deploy.EXIT_STATEMENT, (build.EXIT_OK, build.EXIT_CONFIG, build.EXIT_QA))


class RequiredColumnsContractTest(unittest.TestCase):
    """TC-44: required columns = DBX-01 DDL (GOLD_TYPES) + that table's offline targets."""

    plans: list[load.TablePlan]
    onto: ontology.Ontology

    @classmethod
    def setUpClass(cls) -> None:
        cls.onto = ontology.load(CONFIG)
        cls.plans = load.plan_tables(cls.onto, workbook.read_all(WORKBOOK))

    def test_twelve_tables_checked(self) -> None:
        self.assertEqual({p.table for p in self.plans}, set(GOLD_TYPES))
        self.assertEqual(len(self.plans), 12)

    def test_ddl_columns_are_a_prefix_of_required(self) -> None:
        for plan in self.plans:
            with self.subTest(table=plan.table):
                names = [name for name, _ in plan.columns]
                self.assertEqual(names[: len(GOLD_TYPES[plan.table])], list(GOLD_TYPES[plan.table]))

    def test_required_minus_ddl_is_exactly_the_offline_targets(self) -> None:
        for plan in self.plans:
            with self.subTest(table=plan.table):
                extra = {name for name, _ in plan.columns} - set(GOLD_TYPES[plan.table])
                targets = {o.column for o in self.onto.offline_columns if o.table == plan.table}
                self.assertEqual(extra, targets)

    def test_every_offline_target_is_required_on_a_fact_in_the_ddl(self) -> None:
        _, published_types, _ = _published()
        facts = {e.gold_table for e in self.onto.entities.values() if e.kind == "fact"}
        by_table = {p.table: dict(p.columns) for p in self.plans}
        for table, columns in published_types.items():
            with self.subTest(table=table):
                self.assertIn(table, facts)
                self.assertIn(table, GOLD_TYPES)
                for column, col_type in columns.items():
                    self.assertEqual(by_table[table].get(column), col_type)


class OfflineColumnsNamedReadTest(unittest.TestCase):
    def test_load_exposes_offline_columns_by_name(self) -> None:
        onto = ontology.load(CONFIG)
        self.assertIsInstance(onto.offline_columns[0], ontology.OfflineColumn)

    def test_offline_file_is_not_an_entity_file(self) -> None:
        raw = json.loads((CONFIG / "entities.json").read_text(encoding="utf-8"))
        self.assertNotIn("offline_columns", raw)
        for e in raw["entities"]:
            self.assertNotIn("offline_columns", e)

    def test_entity_and_relation_loading_is_unchanged_by_offline_read(self) -> None:
        onto = ontology.load(CONFIG)
        names = {
            e["name"] for e in json.loads((CONFIG / "entities.json").read_text("utf-8"))["entities"]
        }
        self.assertEqual(set(onto.entities), names)

    def test_missing_offline_file_is_an_error(self) -> None:
        import shutil
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("entities.json", "relations.json"):
                shutil.copy(CONFIG / name, Path(tmp) / name)
            with self.assertRaises(OSError):
                ontology.load(Path(tmp))

    def test_ontology_constructs_without_offline_columns(self) -> None:
        self.assertEqual(ontology.Ontology(entities={}, relations=()).offline_columns, ())


if __name__ == "__main__":
    unittest.main()
