"""The committed gold type map matches build.project() over the workbook (ADR-0004)."""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from context_layer.commercial import build, ontology, workbook
from context_layer.commercial.gold_types import GOLD_TYPES
from context_layer.commercial.ontology import Entity
from context_layer.commercial.workbook import Sheets

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONFIG = ROOT / "ontology" / "commercial"

ALLOWED = {"STRING", "BIGINT", "DOUBLE"}


def _gold_entities() -> list[Entity]:
    return [e for e in ontology.load(CONFIG).entities.values() if e.gold_table is not None]


def _columns(rows: list[dict[str, Any]]) -> list[str]:
    """Column order as the CSV writer derives it: first appearance across rows."""
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    return columns


def _fits(sql_type: str, value: Any) -> bool:
    if value is None:
        return True
    if sql_type == "STRING":
        return isinstance(value, str)
    if isinstance(value, bool):
        return False
    if sql_type == "BIGINT":
        return isinstance(value, int)
    if sql_type == "DOUBLE":
        return isinstance(value, (int, float))
    return False


class GoldTypesTest(unittest.TestCase):
    sheets: Sheets
    entities: list[Entity]

    @classmethod
    def setUpClass(cls) -> None:
        cls.sheets = workbook.read_all(WORKBOOK)
        cls.entities = _gold_entities()

    def test_map_covers_exactly_the_gold_tables_in_order(self) -> None:
        names = [e.gold_table for e in self.entities]
        self.assertEqual(len(names), 12)
        self.assertEqual(set(GOLD_TYPES), set(names))

    def test_columns_match_project_output_in_name_and_order(self) -> None:
        for entity in self.entities:
            table = build.project(entity, self.sheets)
            with self.subTest(table=table.name):
                self.assertEqual(list(GOLD_TYPES[table.name]), _columns(table.rows))

    def test_types_are_allowed_and_consistent_with_observed_values(self) -> None:
        for entity in self.entities:
            table = build.project(entity, self.sheets)
            for column, sql_type in GOLD_TYPES[table.name].items():
                with self.subTest(table=table.name, column=column):
                    self.assertIn(sql_type, ALLOWED)
                    for row in table.rows:
                        self.assertTrue(
                            _fits(sql_type, row.get(column)),
                            f"{sql_type} does not fit {row.get(column)!r}",
                        )


if __name__ == "__main__":
    unittest.main()
