"""Performance tests: fake-clock budget, statement count, name-length boundary, TC-28..TC-30
(CDM-02 T-07). No real sleeps: the fake warehouse advances an injected clock per statement.
"""

from __future__ import annotations

from context_layer.commercial.deploy import EXIT_CONFIG, EXIT_OK
from context_layer.commercial.domain import TOTAL_BUDGET_S
from tests.commercial.domain_fakes import FakeDomainWarehouse
from tests.commercial.test_domain import MEMBERS, MainCase
from tests.commercial.test_domain_security import DefinitionCase

# Owner path: 5 pre-flight reads (2 conflict, current_user, schema owner, table owners)
# + 13 SET TAGS + 2 read-back queries. Non-owners add one SHOW GRANTS per object.
STATEMENTS = 20
MAX_STATEMENTS = 28


class BudgetTest(MainCase):
    def over_budget(self, run_logs: list[str]) -> list[str]:
        return [line for line in run_logs if line.startswith("WARNING")]

    def test_tc28_full_run_under_budget_on_fake_clock(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), latency_s=1.5)
        run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_OK)
        self.assertEqual(fake.clock.now, STATEMENTS * 1.5)
        self.assertLess(fake.clock.now, TOTAL_BUDGET_S)
        self.assertEqual(self.over_budget(run.logs), [])
        self.assertEqual(run.sleeps, [])  # no retries, no real waiting

    def test_tc30_exactly_60_s_passes_without_warning(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), latency_s=TOTAL_BUDGET_S / STATEMENTS)
        run = self.run_main(fake)
        self.assertEqual(fake.clock.now, TOTAL_BUDGET_S)
        self.assertEqual(run.code, EXIT_OK)
        self.assertEqual(self.over_budget(run.logs), [])

    def test_tc30_75_s_warns_with_values_and_exits_0(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), latency_s=75 / STATEMENTS)
        run = self.run_main(fake)
        self.assertEqual(fake.clock.now, 75)
        self.assertEqual(run.code, EXIT_OK)
        warnings = self.over_budget(run.logs)
        self.assertEqual(len(warnings), 1)
        self.assertIn("elapsed_s=75.0", warnings[0])
        self.assertIn("budget_s=60", warnings[0])
        self.assertEqual(len(fake.tags), 13)  # tag results unaffected


class StatementCountTest(MainCase):
    def test_tc29_count_bounded_with_13_writes_and_2_readbacks(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        self.assertEqual(self.run_main(fake).code, EXIT_OK)
        self.assertEqual(len(fake.sql), STATEMENTS)
        self.assertLessEqual(len(fake.sql), MAX_STATEMENTS)
        self.assertEqual(len(fake.tag_statements()), 13)
        self.assertEqual(
            len([s for s in fake.sql if "information_schema" in s]), 6
        )  # 2 conflict + 2 owner + 2 read-back

    def test_tc29_rerun_count_is_stable_and_independent_of_row_volume(self) -> None:
        # The fake holds no rows: every statement is metadata-only, so volume cannot change
        # the count. A second run over already-tagged objects issues the same statements.
        fake = FakeDomainWarehouse(list(MEMBERS))
        self.run_main(fake)
        first = len(fake.sql)
        self.run_main(fake)
        self.assertEqual(len(fake.sql) - first, first)


class NameBoundaryTest(DefinitionCase):
    def test_tc17_name_length_boundary_1_2_64_65(self) -> None:
        for length, code in ((1, EXIT_CONFIG), (2, EXIT_OK), (64, EXIT_OK), (65, EXIT_CONFIG)):
            with self.subTest(length=length):
                name = "A" * length
                fake = FakeDomainWarehouse(list(MEMBERS))
                run = self.run_definition(fake, name=name)
                self.assertEqual(run.code, code)
                if code == EXIT_OK:
                    self.assertIn(f"SET TAGS ('domain' = '{name}')", fake.tag_statements()[0])
                else:
                    self.assertEqual(fake.sql, [])
