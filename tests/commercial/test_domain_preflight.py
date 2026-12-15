"""Fail-closed pre-flight: TC-07..TC-11 plus group-only grant and error paths (CDM-02 T-04)."""

from __future__ import annotations

import unittest
from pathlib import Path

from context_layer.commercial import ontology
from context_layer.commercial.deploy import (
    EXIT_OK,
    EXIT_STATEMENT,
    EXIT_WAREHOUSE,
    PermanentError,
    Settings,
    table_names,
)
from context_layer.commercial.domain import TAG_KEY, Definition, preflight
from tests.commercial.domain_fakes import DEFAULT_USER, SCHEMA_OBJECT, FakeDomainWarehouse

ROOT = Path(__file__).resolve().parents[2]
MEMBERS = table_names(ontology.load(ROOT / "ontology" / "commercial"))
DEFINITION = Definition("Commercial", "Commercial gold tables.", "Some Owner", tuple(MEMBERS))
SETTINGS = Settings("p", "w", "pharma", "commercial", 300, 45, Path("ontology"))
OTHER = "someone.else@example.com"
SENTINEL = "SENTINEL_TOKEN_123"


def _grants(privilege: str, who: str = DEFAULT_USER) -> dict[str, list[tuple[str, str]]]:
    return {obj: [(who, privilege)] for obj in [SCHEMA_OBJECT, *MEMBERS]}


def _full_grants(who: str = DEFAULT_USER) -> dict[str, list[tuple[str, str]]]:
    """APPLY TAG on every object and USE SCHEMA on the schema (the D-08 rule)."""
    grants = _grants("APPLY TAG", who)
    grants[SCHEMA_OBJECT] = [(who, "APPLY TAG"), (who, "USE SCHEMA")]
    return grants


class PreflightCase(unittest.TestCase):
    def run_preflight(self, fake: FakeDomainWarehouse) -> tuple[int, str]:
        with self.assertLogs("context_layer.commercial.domain", level="INFO") as logs:
            code = preflight(SETTINGS, DEFINITION, fake, sleep=lambda _s: None)
        return code, "\n".join(logs.output)

    def assert_nothing_written(self, fake: FakeDomainWarehouse) -> None:
        self.assertEqual(fake.tag_statements(), [])
        self.assertFalse([s for s in fake.sql if s.startswith(("ALTER", "CREATE", "INSERT"))])


class PassTest(PreflightCase):
    def test_owner_passes_read_only_with_explicit_timeouts(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        code, _ = self.run_preflight(fake)
        self.assertEqual(code, EXIT_OK)
        self.assert_nothing_written(fake)
        self.assertEqual(set(fake.timeouts), {SETTINGS.statement_timeout_s})
        self.assertLessEqual(len(fake.sql), 5)  # owner: no per-object SHOW GRANTS

    def test_explicit_apply_tag_grant_passes(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), owner=OTHER, grants=_full_grants())
        self.assertEqual(self.run_preflight(fake)[0], EXIT_OK)
        # 13 objects + schema USE SCHEMA
        self.assertEqual(len([s for s in fake.sql if s.startswith("SHOW GRANTS")]), 14)
        self.assert_nothing_written(fake)

    def test_same_tag_value_is_not_a_conflict(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), tags={(MEMBERS[0], TAG_KEY): "Commercial"})
        self.assertEqual(self.run_preflight(fake)[0], EXIT_OK)


class ConflictTest(PreflightCase):
    def test_tc07_table_conflict(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), tags={(MEMBERS[4], TAG_KEY): "Finance"})
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn(f"pharma.commercial.{MEMBERS[4]}", out)
        self.assertIn("'Finance'", out)
        self.assert_nothing_written(fake)
        self.assertEqual(fake.tags[(MEMBERS[4], TAG_KEY)], "Finance")

    def test_tc08_schema_conflict(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), tags={(SCHEMA_OBJECT, TAG_KEY): "Finance"})
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn("schema pharma.commercial", out)
        self.assertIn("'Finance'", out)
        self.assert_nothing_written(fake)

    def test_two_conflict_reads_only(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        self.run_preflight(fake)
        self.assertEqual(len([s for s in fake.sql if "_tags" in s]), 2)

    def test_conflicts_and_denials_reported_together(self) -> None:
        fake = FakeDomainWarehouse(
            list(MEMBERS),
            owner=OTHER,
            tags={(MEMBERS[1], TAG_KEY): "Finance", (SCHEMA_OBJECT, TAG_KEY): "Ops"},
        )
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn("'Finance'", out)
        self.assertIn("'Ops'", out)
        self.assertIn("denied: schema pharma.commercial", out)
        self.assertIn(f"denied: table pharma.commercial.{MEMBERS[0]}", out)
        self.assert_nothing_written(fake)


class MissingTableTest(PreflightCase):
    def test_tc09_missing_table_named(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS[:11]))
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn(f"table missing: pharma.commercial.{MEMBERS[11]}", out)
        self.assert_nothing_written(fake)
        self.assertEqual(fake.tags, {})


class PrivilegeTest(PreflightCase):
    def test_tc10_no_apply_tag_denied_everywhere(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), owner=OTHER)
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn("APPLY TAG denied", out)
        self.assertEqual(out.count("pre-flight: denied:"), 14)  # schema: USE SCHEMA; 13 APPLY TAG
        self.assert_nothing_written(fake)

    def test_tc11_apply_tag_without_use_schema_is_denied(self) -> None:
        grants = _grants("APPLY TAG")  # APPLY TAG everywhere, no USE SCHEMA on the schema
        fake = FakeDomainWarehouse(list(MEMBERS), owner=OTHER, grants=grants)
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn("USE SCHEMA denied", out)
        self.assertEqual(out.count("pre-flight: denied:"), 1)
        self.assert_nothing_written(fake)

    def test_unrelated_grant_does_not_satisfy_use_schema(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), owner=OTHER, grants=_grants("SELECT"))
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn("USE SCHEMA denied", out)
        self.assert_nothing_written(fake)

    def test_single_unprivileged_table_is_the_only_denial(self) -> None:
        grants = _full_grants()
        del grants[MEMBERS[3]]
        fake = FakeDomainWarehouse(list(MEMBERS), owner=OTHER, grants=grants)
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertEqual(out.count("pre-flight: denied:"), 1)
        self.assertIn(f"table pharma.commercial.{MEMBERS[3]}", out)

    def test_owner_of_schema_only_still_needs_table_rights(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), table_owners={MEMBERS[2]: OTHER})
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertEqual(out.count("pre-flight: denied:"), 1)
        self.assertIn(MEMBERS[2], out)

    def test_group_only_grant_is_denied_fail_closed(self) -> None:
        """D-08 consequence: rights held only through a group are not visible, so denied."""
        fake = FakeDomainWarehouse(
            list(MEMBERS), owner=OTHER, grants=_full_grants(who="data-engineers")
        )
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertEqual(out.count("pre-flight: denied:"), 14)
        self.assert_nothing_written(fake)

    def test_grant_check_is_case_insensitive_on_principal(self) -> None:
        fake = FakeDomainWarehouse(
            list(MEMBERS), owner=OTHER, grants=_full_grants(who=DEFAULT_USER.upper())
        )
        self.assertEqual(self.run_preflight(fake)[0], EXIT_OK)


class FailureTest(PreflightCase):
    def test_grants_read_error_fails_closed_without_retry(self) -> None:
        fake = FakeDomainWarehouse(
            list(MEMBERS), owner=OTHER, fail={"SHOW GRANTS": [PermanentError("PERMISSION_DENIED")]}
        )
        code, _ = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertEqual(len([s for s in fake.sql if s.startswith("SHOW GRANTS")]), 1)
        self.assert_nothing_written(fake)

    def test_unknown_error_logs_class_only(self) -> None:
        fake = FakeDomainWarehouse(
            list(MEMBERS), fail={"SELECT current_user": [RuntimeError(SENTINEL)]}
        )
        code, out = self.run_preflight(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn("RuntimeError", out)
        self.assertNotIn(SENTINEL, out)
        self.assert_nothing_written(fake)

    def test_startup_failure_exits_4_before_any_read(self) -> None:
        class _Down(FakeDomainWarehouse):
            def ensure_running(self, timeout_s: int) -> None:
                raise PermanentError("down")

        fake = _Down(list(MEMBERS))
        code, _ = self.run_preflight(fake)
        self.assertEqual(code, EXIT_WAREHOUSE)
        self.assertEqual(fake.sql, [])


if __name__ == "__main__":
    unittest.main()
