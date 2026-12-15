"""GOLD_TYPES matches the published gold-delta-schema contract text (ADR-0004, TC-11)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from context_layer.commercial.gold_types import GOLD_TYPES

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "docs" / "requirements" / "data.md"

_SECTION = re.compile(r"^### gold-delta-schema\s*$(.*?)(?=^### |\Z)", re.MULTILINE | re.DOTALL)
_TABLE = re.compile(r'^    (commercial_\w+): "([^"]*)"\s*$', re.MULTILINE)
_RULE = re.compile(r"^  type_rules: \"([^\"]*)\"", re.MULTILINE)


def _section() -> str:
    match = _SECTION.search(CONTRACT.read_text(encoding="utf-8"))
    if match is None:
        raise AssertionError("gold-delta-schema section not found in data.md")
    return match.group(1)


def _published_types() -> dict[str, dict[str, str]]:
    """Parse `table: "col TYPE, col TYPE"` lines into {table: {column: type}} (order kept)."""
    tables: dict[str, dict[str, str]] = {}
    for table, spec in _TABLE.findall(_section()):
        columns: dict[str, str] = {}
        for pair in spec.split(","):
            name, sql_type = pair.split()
            columns[name] = sql_type
        tables[table] = columns
    return tables


def _rule_columns(label: str) -> set[str]:
    """Columns the type_rules text lists for `label` (BIGINT / DOUBLE)."""
    match = _RULE.search(_section())
    if match is None:
        raise AssertionError("type_rules not found in gold-delta-schema")
    listed = re.search(rf"{label}: ([a-z_, ]+)\.", match.group(1))
    if listed is None:
        raise AssertionError(f"type_rules has no {label} list")
    return {c.strip() for c in listed.group(1).split(",")}


class GoldSchemaContractTest(unittest.TestCase):
    published: dict[str, dict[str, str]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.published = _published_types()

    def test_published_tables_are_the_twelve_gold_tables(self) -> None:
        self.assertEqual(len(self.published), 12)
        self.assertEqual(set(self.published), set(GOLD_TYPES))

    def test_columns_and_types_match_in_name_type_and_order(self) -> None:
        for table, columns in GOLD_TYPES.items():
            with self.subTest(table=table):
                self.assertEqual(list(columns.items()), list(self.published[table].items()))

    def test_type_rules_text_agrees_with_types(self) -> None:
        for label in ("BIGINT", "DOUBLE"):
            actual = {
                column
                for columns in GOLD_TYPES.values()
                for column, sql_type in columns.items()
                if sql_type == label
            }
            with self.subTest(type=label):
                self.assertEqual(_rule_columns(label), actual)

    def test_every_other_column_is_string(self) -> None:
        for table, columns in GOLD_TYPES.items():
            for column, sql_type in columns.items():
                if sql_type not in {"BIGINT", "DOUBLE"}:
                    with self.subTest(table=table, column=column):
                        self.assertEqual(sql_type, "STRING")


if __name__ == "__main__":
    unittest.main()
