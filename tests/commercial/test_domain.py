"""Main-level tests: apply, read-back gate, exit codes, logs (CDM-02 T-05).

Covers TC-01..06, 12, 13, 18..23 on a fake warehouse; no live call.
"""

from __future__ import annotations

import contextlib
import io
import re
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from context_layer.commercial import domain, ontology
from context_layer.commercial.deploy import (
    EXIT_CONFIG,
    EXIT_OK,
    EXIT_STATEMENT,
    EXIT_WAREHOUSE,
    StartupError,
    TransientError,
    table_names,
)
from tests.commercial.domain_fakes import SCHEMA_OBJECT, FakeDomainWarehouse

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "ontology" / "commercial"
DEFINITION = ROOT / "domains" / "commercial.json"
MEMBERS = table_names(ontology.load(CONFIG))
ARGV = ["--config", str(CONFIG), "--definition", str(DEFINITION)]
ENV = {"DATABRICKS_CONFIG_PROFILE": "p", "CONTEXT_LAYER_WAREHOUSE_ID": "w"}
LOGGER = "context_layer.commercial.domain"
SET_TAGS = "ALTER {kind} {target} SET TAGS ('domain' = 'Commercial')"
ALLOWED = ("ALTER SCHEMA", "ALTER TABLE", "SELECT", "SHOW GRANTS")
FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|OPTIMIZE|CREATE|DROP|GRANT|GENIE)\b", re.IGNORECASE
)


def schema_stmt(catalog: str = "pharma", schema: str = "commercial") -> str:
    return SET_TAGS.format(kind="SCHEMA", target=f"`{catalog}`.`{schema}`")


def table_stmt(table: str, catalog: str = "pharma", schema: str = "commercial") -> str:
    return SET_TAGS.format(kind="TABLE", target=f"`{catalog}`.`{schema}`.`{table}`")


@dataclass
class Run:
    code: int
    out: str
    logs: list[str]
    sleeps: list[float]
    connected: bool


class MainCase(unittest.TestCase):
    def run_main(
        self,
        fake: FakeDomainWarehouse | None = None,
        argv: list[str] | None = None,
        env: dict[str, str] | None = None,
    ) -> Run:
        wh = fake or FakeDomainWarehouse(list(MEMBERS))
        out = io.StringIO()
        sleeps: list[float] = []
        connected: list[bool] = []

        def connect(_settings: object) -> FakeDomainWarehouse:
            connected.append(True)
            return wh

        with self.assertLogs(LOGGER, "INFO") as logs, contextlib.redirect_stdout(out):
            code = domain.main(
                ARGV if argv is None else argv,
                ENV if env is None else env,
                connect=connect,
                sleep=sleeps.append,
                rng=lambda _lo, hi: hi,
                clock=wh.clock,
            )
        return Run(code, out.getvalue(), logs.output, sleeps, bool(connected))


class HappyPathTest(MainCase):
    def test_tc01_tc12_tc14_tags_schema_and_12_tables_in_pharma_commercial(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        with contextlib.chdir(ROOT):  # default definition and config paths, no flags
            run = self.run_main(fake, argv=[])
        self.assertEqual(run.code, EXIT_OK)
        self.assertEqual(len(fake.tags), 13)
        self.assertEqual(set(fake.tags.values()), {"Commercial"})
        self.assertEqual({t for t, _ in fake.tags} - {SCHEMA_OBJECT}, set(MEMBERS))
        self.assertTrue(all("`pharma`.`commercial`" in s for s in fake.tag_statements()))

    def test_tc02_one_statement_per_object_schema_first_definition_order(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        self.assertEqual(self.run_main(fake).code, EXIT_OK)
        self.assertEqual(fake.tag_statements(), [schema_stmt(), *(table_stmt(t) for t in MEMBERS)])

    def test_tc03_report_and_summary(self) -> None:
        run = self.run_main()
        self.assertEqual(run.code, EXIT_OK)
        self.assertIn("tagged 13 of 13", run.out)
        self.assertEqual(run.out.count("  ok "), 13)
        self.assertIn("schema pharma.commercial", run.out)
        for table in MEMBERS:
            self.assertIn(f"table pharma.commercial.{table}", run.out)
        self.assertTrue(any("tagged 13 of 13" in line for line in run.logs))

    def test_tc05_read_back_is_one_query_per_view_after_last_write(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        self.run_main(fake)
        last = max(i for i, s in enumerate(fake.sql) if "SET TAGS" in s)
        tail = fake.sql[last + 1 :]
        self.assertEqual(len(tail), 2)
        self.assertEqual(len([s for s in tail if "information_schema.schema_tags" in s]), 1)
        self.assertEqual(len([s for s in tail if "information_schema.table_tags" in s]), 1)
        self.assertTrue(all("'domain'" in s for s in tail))

    def test_tc06_second_run_is_idempotent(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        self.assertEqual(self.run_main(fake).code, EXIT_OK)
        first = dict(fake.tags)
        second = self.run_main(fake)
        self.assertEqual(second.code, EXIT_OK)
        self.assertEqual(fake.tags, first)
        self.assertIn("tagged 13 of 13", second.out)
        self.assertEqual(len(fake.tag_statements()), 26)  # reissued, no skip logic (D-06)


class GateTest(MainCase):
    def test_tc04_dropped_tag_found_by_read_back(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), drop={MEMBERS[3]})
        run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_STATEMENT)
        self.assertIn("tagged 12 of 13", run.out)
        self.assertIn(f"MISSING    table pharma.commercial.{MEMBERS[3]}", run.out)
        self.assertTrue(any(MEMBERS[3] in line and "missing" in line for line in run.logs))

    def test_different_value_after_write_exits_3_naming_value(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        original = fake.execute

        def execute(sql: str, timeout_s: int) -> None:
            original(sql, timeout_s)
            if MEMBERS[1] in sql:  # changed by someone else after the write
                fake.tags[(MEMBERS[1], "domain")] = "Finance"

        with mock.patch.object(fake, "execute", side_effect=execute):
            run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_STATEMENT)
        self.assertIn(
            f"DIFFERENT  table pharma.commercial.{MEMBERS[1]} (stored 'Finance')", run.out
        )
        self.assertIn("tagged 12 of 13", run.out)

    def test_read_back_query_failure_exits_3(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        real = fake.query

        def query(sql: str, timeout_s: int) -> list[list[str | None]]:
            if "table_tags" in sql and any("SET TAGS" in s for s in fake.sql):
                raise RuntimeError("boom https://host.example.net token-abc")
            return real(sql, timeout_s)

        with mock.patch.object(fake, "query", side_effect=query):
            run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_STATEMENT)
        joined = "\n".join(run.logs) + run.out
        self.assertIn("RuntimeError", joined)
        self.assertNotIn("token-abc", joined)

    def test_failed_statement_stops_the_run(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), deny={MEMBERS[2]})
        run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_STATEMENT)
        self.assertEqual(len(fake.tag_statements()), 4)  # schema, tables 0..2; nothing after
        joined = "\n".join(run.logs)
        self.assertIn(f"table pharma.commercial.{MEMBERS[2]}", joined)
        self.assertNotIn("Traceback", joined + run.out)
        self.assertEqual(run.sleeps, [])  # permanent: not retried


class RetryTest(MainCase):
    def test_tc18_transient_error_retried_then_succeeds(self) -> None:
        prefix = table_stmt(MEMBERS[4])
        fake = FakeDomainWarehouse(
            list(MEMBERS), fail={prefix: [TransientError("busy"), TransientError("busy")]}
        )
        run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_OK)
        self.assertEqual(len([s for s in fake.sql if s == prefix]), 3)
        self.assertEqual(len(run.sleeps), 2)
        for n, delay in enumerate(run.sleeps, start=1):
            self.assertTrue(0 <= delay <= min(8, 2 ** (n - 1)))
        self.assertIn("tagged 13 of 13", run.out)

    def test_tc19_persistent_transient_error_stops_after_three_attempts(self) -> None:
        prefix = table_stmt(MEMBERS[4])
        fake = FakeDomainWarehouse(list(MEMBERS), fail={prefix: [TransientError("busy")] * 9})
        run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_STATEMENT)
        self.assertEqual(len([s for s in fake.sql if s == prefix]), 3)
        self.assertTrue(any(MEMBERS[4] in line and "TransientError" in line for line in run.logs))
        self.assertEqual(len(fake.tag_statements()), 8)  # schema, 4 tables, 3 tries

    def test_tc20_startup_failure_exits_4_nothing_written(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        with mock.patch.object(fake, "ensure_running", side_effect=StartupError("timeout")):
            run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_WAREHOUSE)
        self.assertEqual(fake.tag_statements(), [])


class ConfigTest(MainCase):
    def test_tc13_flag_beats_env_beats_default(self) -> None:
        env = {**ENV, "CONTEXT_LAYER_CATALOG": "env_cat", "CONTEXT_LAYER_SCHEMA": "env_sch"}
        both = FakeDomainWarehouse(list(MEMBERS))
        run = self.run_main(
            both, argv=[*ARGV, "--catalog", "flag_cat", "--schema", "flag_sch"], env=env
        )
        self.assertEqual(run.code, EXIT_OK)
        self.assertEqual(both.tag_statements()[0], schema_stmt("flag_cat", "flag_sch"))
        self.assertTrue(all("`flag_cat`.`flag_sch`" in s for s in both.tag_statements()))

        only_env = FakeDomainWarehouse(list(MEMBERS))
        self.assertEqual(self.run_main(only_env, env=env).code, EXIT_OK)
        self.assertTrue(all("`env_cat`.`env_sch`" in s for s in only_env.tag_statements()))
        self.assertFalse(any("`pharma`" in s for s in only_env.tag_statements()))

    def test_bad_definition_exits_1_before_connecting(self) -> None:
        bad = Path(self.id() + ".json")
        with mock.patch.object(Path, "read_text", return_value="{not json"):
            run = self.run_main(argv=[*ARGV[:2], "--definition", str(bad)])
        self.assertEqual(run.code, EXIT_CONFIG)
        self.assertFalse(run.connected)

    def test_missing_profile_exits_1_before_connecting(self) -> None:
        run = self.run_main(env={})
        self.assertEqual(run.code, EXIT_CONFIG)
        self.assertFalse(run.connected)

    def test_tc07_help_offers_no_override(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            domain.main(["--help"], ENV, connect=lambda _s: FakeDomainWarehouse([]))
        self.assertNotRegex(out.getvalue(), r"(?i)force|overrid|overwrit|skip")

    def test_preflight_runs_before_any_write(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), tags={(MEMBERS[4], "domain"): "Finance"})
        run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_STATEMENT)
        self.assertEqual(fake.tag_statements(), [])
        self.assertEqual(fake.tags[(MEMBERS[4], "domain")], "Finance")


class OutputTest(MainCase):
    def test_tc21_no_credentials_in_output_or_source(self) -> None:
        env = {
            "DATABRICKS_CONFIG_PROFILE": "profile-sentinel",
            "CONTEXT_LAYER_WAREHOUSE_ID": "wh-sentinel",
            "DATABRICKS_HOST": "https://host-sentinel.example.net",
            "DATABRICKS_TOKEN": "token-sentinel",
        }
        run = self.run_main(env=env)
        text = run.out + "\n".join(run.logs)
        self.assertEqual(run.code, EXIT_OK)
        for secret in env.values():
            self.assertNotIn(secret, text)
        source = Path(domain.__file__).read_text(encoding="utf-8") + DEFINITION.read_text(
            encoding="utf-8"
        )
        self.assertIsNone(re.search(r"dapi[0-9a-f]{16,}|https?://|\.cloud\.databricks\.", source))

    def test_tc22_metadata_only_statements(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        self.run_main(fake)
        self.run_main(fake)
        for sql in fake.sql:
            self.assertTrue(sql.startswith(ALLOWED), sql)
            self.assertIsNone(FORBIDDEN.search(sql.replace("SET TAGS", "")), sql)

    def test_tc23_one_log_line_per_object_and_summary(self) -> None:
        run = self.run_main()
        lines = [line for line in run.logs if "outcome=" in line]
        self.assertEqual(len(lines), 13)
        self.assertIn("schema pharma.commercial", lines[0])
        for line, table in zip(lines[1:], MEMBERS, strict=True):
            self.assertIn(f"table pharma.commercial.{table}", line)
            self.assertIn("outcome=set", line)
        self.assertTrue(any("tagged 13 of 13" in line for line in run.logs))

    def test_tc23_conflict_run_names_object_and_category(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), tags={(SCHEMA_OBJECT, "domain"): "Finance"})
        run = self.run_main(fake)
        self.assertEqual(run.code, EXIT_STATEMENT)
        joined = "\n".join(run.logs)
        self.assertIn("conflict: schema pharma.commercial", joined)
        self.assertEqual([line for line in run.logs if "outcome=" in line], [])


class BudgetTest(MainCase):
    def test_under_budget_logs_no_warning(self) -> None:
        run = self.run_main(FakeDomainWarehouse(list(MEMBERS), latency_s=1.0))
        self.assertEqual(run.code, EXIT_OK)
        self.assertFalse([line for line in run.logs if line.startswith("WARNING")])

    def test_over_budget_warns_and_keeps_exit_code(self) -> None:
        run = self.run_main(FakeDomainWarehouse(list(MEMBERS), latency_s=10.0))
        self.assertEqual(run.code, EXIT_OK)
        self.assertEqual(len([line for line in run.logs if line.startswith("WARNING")]), 1)
        self.assertIn("exceeded budget", "\n".join(run.logs))


if __name__ == "__main__":
    unittest.main()
