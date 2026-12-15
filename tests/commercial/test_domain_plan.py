"""Domain definition, tag SQL and report: TC-14..17, owner non-empty (CDM-02 T-03)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from context_layer.commercial import domain, ontology
from context_layer.commercial.deploy import ConfigError, PermanentError, table_names
from context_layer.commercial.domain import (
    DEFINITION_PATH,
    TAG_KEY,
    Definition,
    read_definition,
    render_report,
    tag_sql,
)
from tests.commercial.domain_fakes import SCHEMA_OBJECT, FakeDomainWarehouse

ROOT = Path(__file__).resolve().parents[2]
ONTO = ontology.load(ROOT / "ontology" / "commercial")
MEMBERS = table_names(ONTO)


def _raw(**changes: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "name": "Commercial",
        "description": "Commercial gold tables.",
        "owner": "Some Owner",
        "member_tables": list(MEMBERS),
    }
    raw.update(changes)
    return {k: v for k, v in raw.items() if v is not ...}


class _DefinitionCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def load(self, raw: Any, text: str | None = None) -> Definition:
        path = self.dir / "definition.json"
        path.write_text(text if text is not None else json.dumps(raw), encoding="utf-8")
        return read_definition(path, ONTO)

    def reject(self, raw: Any, text: str | None = None) -> str:
        with self.assertRaises(ConfigError) as ctx:
            self.load(raw, text)
        return str(ctx.exception)


class RealDefinitionTest(unittest.TestCase):
    """TC-14: members come from the ontology and agree with the committed definition."""

    def test_committed_definition_matches_ontology(self) -> None:
        definition = read_definition(ROOT / DEFINITION_PATH, ONTO)
        self.assertEqual(definition.name, "Commercial")
        self.assertEqual(set(definition.member_tables), set(MEMBERS))
        self.assertEqual(len(definition.member_tables), 12)

    def test_owner_is_a_non_empty_string(self) -> None:
        definition = read_definition(ROOT / DEFINITION_PATH, ONTO)
        self.assertTrue(definition.owner.strip())

    def test_no_gold_table_literal_in_module(self) -> None:
        source = (ROOT / "src" / "context_layer" / "commercial" / "domain.py").read_text("utf-8")
        for table in MEMBERS:
            self.assertNotIn(table, source)


class MemberMatchTest(_DefinitionCase):
    """TC-15: extra and missing tables are named; a tag rerun order is the file order."""

    def test_extra_and_missing_are_named(self) -> None:
        members = [*MEMBERS[1:], "extra_fake_table"]
        message = self.reject(_raw(member_tables=members))
        self.assertIn("extra_fake_table", message)
        self.assertIn(MEMBERS[0], message)

    def test_order_does_not_matter(self) -> None:
        definition = self.load(_raw(member_tables=list(reversed(MEMBERS))))
        self.assertEqual(definition.member_tables, tuple(reversed(MEMBERS)))

    def test_duplicate_member_rejected(self) -> None:
        self.assertIn("duplicate", self.reject(_raw(member_tables=[*MEMBERS, MEMBERS[0]])))

    def test_member_list_shape(self) -> None:
        self.assertIn("member_tables", self.reject(_raw(member_tables="a,b")))
        self.assertIn("member_tables", self.reject(_raw(member_tables=[*MEMBERS[1:], 7])))


class ShapeTest(_DefinitionCase):
    """TC-16: strict field set, parse errors."""

    def test_extra_field_named(self) -> None:
        self.assertIn("'team'", self.reject(_raw(team="x")))

    def test_missing_owner_named(self) -> None:
        self.assertIn("owner", self.reject(_raw(owner=...)))

    def test_malformed_json(self) -> None:
        self.assertIn("malformed", self.reject(None, text="{not json"))

    def test_not_an_object(self) -> None:
        self.assertIn("JSON object", self.reject(["name"]))

    def test_missing_file(self) -> None:
        with self.assertRaises(ConfigError):
            read_definition(self.dir / "absent.json", ONTO)

    def test_owner_and_description_must_be_non_empty_strings(self) -> None:
        for field in ("owner", "description"):
            for bad in ("", "   ", 5, None):
                with self.subTest(field=field, bad=bad):
                    self.assertIn(field, self.reject(_raw(**{field: bad})))


class NameRulesTest(_DefinitionCase):
    """TC-17: only identifier-style names pass."""

    def test_valid_name(self) -> None:
        self.assertEqual(self.load(_raw(name="Commercial")).name, "Commercial")
        self.assertEqual(self.load(_raw(name="Co_1")).name, "Co_1")

    def test_invalid_names(self) -> None:
        invalid = [
            "",
            " Commercial",
            "Commercial ",
            "Comm=ercial",
            "Comm,ercial",
            "Comm.ercial",
            "Comm/ercial",
            "Comm'ercial",
            'Comm"ercial',
            "Commercial\n",
            "C",
            "a" * 1001,
        ]
        for name in invalid:
            with self.subTest(name=name[:20]):
                message = self.reject(_raw(name=name))
                self.assertIn("name", message)
                self.assertNotIn("\n" + "Commercial", message)
                self.assertTrue(message.isprintable())

    def test_value_never_echoed(self) -> None:
        self.assertNotIn("Comm=ercial", self.reject(_raw(name="Comm=ercial")))


class TagSqlTest(unittest.TestCase):
    def test_schema_statement(self) -> None:
        self.assertEqual(
            tag_sql("pharma", "commercial", "schema", None, "Commercial"),
            "ALTER SCHEMA `pharma`.`commercial` SET TAGS ('domain' = 'Commercial')",
        )

    def test_table_statement(self) -> None:
        self.assertEqual(
            tag_sql("pharma", "commercial", "table", "commercial_rx_fact", "Commercial"),
            "ALTER TABLE `pharma`.`commercial`.`commercial_rx_fact` "
            "SET TAGS ('domain' = 'Commercial')",
        )

    def test_key_is_the_constant(self) -> None:
        self.assertEqual(TAG_KEY, "domain")

    def test_bad_inputs_raise_before_building(self) -> None:
        cases: list[tuple[str, str, str, str | None, str]] = [
            ("ph`arma", "commercial", "schema", None, "Commercial"),
            ("pharma", "comm;ercial", "schema", None, "Commercial"),
            ("pharma", "commercial", "table", "t` ; DROP", "Commercial"),
            ("pharma", "commercial", "table", None, "Commercial"),
            ("pharma", "commercial", "view", "t", "Commercial"),
            ("pharma", "commercial", "schema", None, "x'); DROP TABLE t; --"),
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ConfigError):
                tag_sql(*case)


class ReportTest(unittest.TestCase):
    def test_lists_schema_then_every_table(self) -> None:
        definition = read_definition(ROOT / DEFINITION_PATH, ONTO)
        lines = render_report(definition, "pharma", "commercial").splitlines()
        self.assertEqual(lines[0], "Domain tag domain=Commercial (owner: " + definition.owner + ")")
        self.assertEqual(lines[1], "Objects to tag (13)")
        self.assertEqual(lines[2], "  schema pharma.commercial")
        self.assertEqual(len([ln for ln in lines if ln.startswith("  table ")]), 12)


class ExitCodesTest(unittest.TestCase):
    def test_exit_codes_are_deploys(self) -> None:
        self.assertEqual(
            (domain.EXIT_OK, domain.EXIT_CONFIG, domain.EXIT_STATEMENT, domain.EXIT_WAREHOUSE),
            (0, 1, 3, 4),
        )
        self.assertEqual(domain.TOTAL_BUDGET_S, 60)


class FakeWarehouseTest(unittest.TestCase):
    """The fake stores what tag_sql builds and serves it back through the tag views."""

    def test_round_trip(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        fake.execute(tag_sql("pharma", "commercial", "schema", None, "Commercial"), 60)
        fake.execute(tag_sql("pharma", "commercial", "table", MEMBERS[0], "Commercial"), 60)
        self.assertEqual(
            fake.query("SELECT * FROM x.information_schema.schema_tags", 60),
            [["domain", "Commercial"]],
        )
        self.assertEqual(
            fake.query("SELECT * FROM x.information_schema.table_tags", 60),
            [[MEMBERS[0], "domain", "Commercial"]],
        )
        self.assertEqual(len(fake.tag_statements()), 2)

    def test_deny_raises_and_writes_nothing(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), deny={SCHEMA_OBJECT})
        with self.assertRaises(PermanentError):
            fake.execute(tag_sql("pharma", "commercial", "schema", None, "Commercial"), 60)
        self.assertEqual(fake.tags, {})


if __name__ == "__main__":
    unittest.main()
