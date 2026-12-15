"""main()-level integration tests for the comment apply, TC-01..TC-20 (CDM-01 T-04)."""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

from context_layer.commercial import comments, ontology, workbook
from context_layer.commercial.comments import DRAFT_PREFIX, main, target_columns
from context_layer.commercial.deploy import (
    EXIT_CONFIG,
    EXIT_OK,
    EXIT_STATEMENT,
    EXIT_WAREHOUSE,
    TransientError,
)
from context_layer.commercial.qa import PATIENT_COLUMNS
from tests.commercial.comments_fakes import FakeCommentsWarehouse

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONFIG = ROOT / "ontology" / "commercial"
ARGV = ["--profile", "p", "--warehouse-id", "w"]
ONTO = ontology.load(CONFIG)
TABLES = target_columns(ONTO)
SHEETS = workbook.read_all(WORKBOOK)
DICTIONARY = "Data Dictionary"


def _no_sleep(_: float) -> None:
    return None


def _fake(**kwargs: object) -> FakeCommentsWarehouse:
    tables = {t: list(c) for t, c in TABLES.items()}
    return FakeCommentsWarehouse(tables, **kwargs)  # type: ignore[arg-type]


class Run:
    """One main() call with captured stdout and log lines."""

    def __init__(
        self,
        fake: FakeCommentsWarehouse,
        argv: list[str] | None = None,
        env: dict[str, str] | None = None,
        sheets: dict[str, list[dict[str, Any]]] | None = None,
        sleep: object = _no_sleep,
    ) -> None:
        self.fake = fake
        out = io.StringIO()
        patch = (
            mock.patch.object(workbook, "read_all", return_value=sheets)
            if sheets is not None
            else contextlib.nullcontext()
        )
        with (
            patch,
            contextlib.redirect_stdout(out),
            self._logs() as logs,
        ):
            self.code = main(
                ARGV + (argv or []),
                env or {},
                lambda _s: fake,
                sleep,  # type: ignore[arg-type]
                lambda _low, high: high,
            )
        self.stdout = out.getvalue()
        self.logs = logs

    @staticmethod
    @contextlib.contextmanager
    def _logs() -> Iterator[list[str]]:
        # assertLogs needs one record; main always logs at least one line.
        with (
            mock.patch.object(comments.log, "handlers", []),
            unittest.TestCase().assertLogs(comments.log, level="INFO") as captured,
        ):
            yield captured.output


def _comment_of(fake: FakeCommentsWarehouse, table: str, column: str) -> str | None:
    return fake.comments.get((table, column))


def _drafted(fake: FakeCommentsWarehouse) -> int:
    return len([v for v in fake.comments.values() if v.startswith(DRAFT_PREFIX)])


def _dictionary_with(extra: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    sheets = {name: list(rows) for name, rows in SHEETS.items()}
    sheets[DICTIONARY] = sheets[DICTIONARY] + extra
    return sheets


class ApplyHappyPathTest(unittest.TestCase):
    run_: Run

    @classmethod
    def setUpClass(cls) -> None:
        cls.run_ = Run(_fake())

    def test_tc01_dictionary_definition_verbatim_on_mapped_table(self) -> None:
        self.assertEqual(self.run_.code, EXIT_OK)
        rx = {
            str(r["Column"]).lower(): str(r["Business Definition"])
            for r in SHEETS[DICTIONARY]
            if r["Dataset"] == "IQVIA Rx Sample"
        }
        got = self.run_.fake.comments
        self.assertEqual(got[("commercial_rx_fact", "record_id")], rx["record_id"])
        for stmt in self.run_.fake.alters():
            self.assertIn("`pharma`.`commercial`.", stmt)

    def test_tc02_offline_columns_commented(self) -> None:
        pairs = [(o.table, o.column) for o in ONTO.offline_columns]
        self.assertEqual(len(pairs), 10)
        for pair in pairs:
            self.assertTrue(self.run_.fake.comments.get(pair), pair)
        self.assertTrue(self.run_.fake.comments[("commercial_claims_fact", "patient_oop_usd")])

    def test_tc03_dimension_drafts_prefixed(self) -> None:
        for table, column in [
            ("commercial_formulary", "formulary_id"),
            ("commercial_pbm_contract", "synthetic_contract_id"),
            ("commercial_hcp", "synthetic_hcp_id"),
            ("commercial_reporting_period", "report_month"),
        ]:
            self.assertTrue(self.run_.fake.comments[(table, column)].startswith(DRAFT_PREFIX))

    def test_tc04_source_sheet_and_counts(self) -> None:
        got = self.run_.fake.comments
        for table in (
            "commercial_rx_fact",
            "commercial_rebate_fact",
            "commercial_claims_fact",
            "commercial_coverage_fact",
            "commercial_utilization_fact",
        ):
            self.assertEqual(
                got[(table, "source_sheet")],
                DRAFT_PREFIX
                + "Workbook sheet the row was loaded from (lineage column added by DBX-01)",
            )
        self.assertEqual(len(got), 74)
        self.assertEqual(_drafted(self.run_.fake), 9)

    def test_tc05_no_dictionary_comment_prefixed(self) -> None:
        plan_drafts = _drafted(self.run_.fake)
        self.assertEqual(plan_drafts, 9)
        self.assertEqual(len(self.run_.fake.comments) - plan_drafts, 65)

    def test_tc06_report_separates_drafted_from_dictionary(self) -> None:
        out = self.run_.stdout
        drafted = out.split("Drafted comments (needs steward review) (9)")[1].split("\n\n")[0]
        dictionary = out.split("Dictionary-sourced comments (65)")[1].split("\n\n")[0]
        self.assertEqual(drafted.count(DRAFT_PREFIX), 9)
        self.assertNotIn(DRAFT_PREFIX, dictionary)
        for title in ("Skipped patient columns", "Unmapped columns", "Missing columns"):
            self.assertIn(title, out)

    def test_tc14_only_comment_statements_written(self) -> None:
        shape = re.compile(r"^ALTER TABLE `[^`]+`\.`[^`]+`\.`[^`]+` ALTER COLUMN `[^`]+` COMMENT '")
        alters = self.run_.fake.alters()
        self.assertEqual(len(alters), 74 + 12)
        self.assertTrue(all(shape.match(s) for s in alters))
        others = [s for s in self.run_.fake.sql if not s.startswith("ALTER")]
        self.assertTrue(all("information_schema.columns" in s for s in others))
        for s in alters:
            head = s.split(" COMMENT ")[0]
            self.assertFalse(
                re.search(r"ADD COLUMN|TYPE|INSERT|UPDATE|DELETE|TRUNCATE|DROP|CREATE", head)
            )

    def test_tc17_preflight_precedes_first_apply(self) -> None:
        alters = self.run_.fake.alters()
        self.assertEqual(len(alters), 86)
        # the 12 probes are the first 12 statements and re-set current (empty) comments
        self.assertTrue(all(s.endswith("COMMENT ''") for s in alters[:12]))
        self.assertFalse(alters[12].endswith("COMMENT ''"))

    def test_tc20_one_log_line_per_table(self) -> None:
        lines = [m for m in self.run_.logs if "comments table=" in m]
        self.assertEqual(len(lines), 12)

        def total(key: str) -> int:
            found = [re.search(rf"{key}=(\d+)", m) for m in lines]
            return sum(int(f.group(1)) for f in found if f is not None)

        self.assertEqual((total("commented"), total("drafted"), total("failed")), (74, 9, 0))
        self.assertFalse(any("Business" in m for m in self.run_.logs))


class RerunTest(unittest.TestCase):
    def test_tc09_second_run_changes_nothing(self) -> None:
        fake = _fake()
        first = Run(fake)
        snapshot = dict(fake.comments)
        types = {t: list(c) for t, c in fake.tables.items()}
        second = Run(fake)
        self.assertEqual((first.code, second.code), (EXIT_OK, EXIT_OK))
        self.assertEqual(fake.comments, snapshot)
        self.assertEqual(fake.tables, types)
        self.assertFalse([s for s in fake.sql if re.match(r"(INSERT|TRUNCATE|DROP|CREATE)", s)])


class SettingsTest(unittest.TestCase):
    def test_tc10_flag_over_env_over_default(self) -> None:
        self.assertIn("`pharma`.`commercial`.", Run(_fake()).fake.alters()[0])
        env = {"CONTEXT_LAYER_CATALOG": "env_cat", "CONTEXT_LAYER_SCHEMA": "env_sch"}
        self.assertIn("`env_cat`.`env_sch`.", Run(_fake(), env=env).fake.alters()[0])
        flags = ["--catalog", "flag_cat", "--schema", "flag_sch"]
        self.assertIn("`flag_cat`.`flag_sch`.", Run(_fake(), flags, env).fake.alters()[0])
        bad = Run(_fake(), ["--catalog", "bad cat;"])
        self.assertEqual(bad.code, EXIT_CONFIG)
        self.assertEqual(bad.fake.sql, [])


class PlanGateTest(unittest.TestCase):
    def test_tc07_unmapped_column_exits_1_nothing_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "cfg"
            shutil.copytree(CONFIG, config)
            raw = json.loads((config / "column_comments.json").read_text(encoding="utf-8"))
            raw["drafts"] = [d for d in raw["drafts"] if d["column"] != "source_sheet"]
            (config / "column_comments.json").write_text(json.dumps(raw), encoding="utf-8")
            run = Run(_fake(), ["--config", str(config)])
        self.assertEqual(run.code, EXIT_CONFIG)
        self.assertIn("commercial_rx_fact.source_sheet", run.stdout)
        self.assertEqual(run.fake.sql, [])

    def test_tc08_missing_column_exits_1_nothing_written(self) -> None:
        tables = {
            t: [c for c in cols if (t, c) != ("commercial_rx_fact", "brand_name")]
            for t, cols in TABLES.items()
        }
        fake = FakeCommentsWarehouse(tables)
        run = Run(fake)
        self.assertEqual(run.code, EXIT_CONFIG)
        section = run.stdout.split("Missing columns")[1].split("\n\n")[0]
        self.assertIn("commercial_rx_fact.brand_name (dataset IQVIA Rx Sample)", section)
        self.assertEqual(fake.alters(), [])

    def test_tc15_patient_rows_skipped_never_altered(self) -> None:
        extra = [
            {"Dataset": "IQVIA Rx Sample", "Column": "Patient_ID", "Business Definition": "x"},
            {"Dataset": "IQVIA Rx Sample", "Column": "NPI", "Business Definition": "y"},
        ]
        fake = _fake()
        fake.tables["commercial_rx_fact"] += ["patient_id", "npi"]
        run = Run(fake, sheets=_dictionary_with(extra))
        self.assertEqual(run.code, EXIT_OK)
        self.assertFalse([s for s in fake.alters() if "patient_id" in s or "`npi`" in s])
        skipped = run.stdout.split("Skipped patient columns")[1].split("\n\n")[0]
        self.assertIn("Patient_ID", skipped)
        self.assertIn("NPI", skipped)
        self.assertIs(vars(comments)["PATIENT_COLUMNS"], PATIENT_COLUMNS)


class StatementFailureTest(unittest.TestCase):
    def test_tc11_retries_three_times_with_backoff_then_exit_3(self) -> None:
        prefix = (
            "ALTER TABLE `pharma`.`commercial`.`commercial_claims_fact` ALTER COLUMN `paid_rate`"
        )
        errors = [TransientError("busy") for _ in range(20)]
        delays: list[float] = []
        fake = _fake(fail={prefix: errors})
        run = Run(fake, sleep=delays.append)
        self.assertEqual(run.code, EXIT_STATEMENT)
        attempts = [s for s in fake.sql if s.startswith(prefix)]
        # one probe attempt set is not on this column unless it is the table's first column
        self.assertIn("commercial_claims_fact.paid_rate", run.stdout)
        self.assertTrue(all(0 <= d <= 8 for d in delays))
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len(delays), 2)
        self.assertTrue(all(t == 60 for t in fake.timeouts))

    def test_tc12_startup_failure_exits_4_statement_failure_exits_3(self) -> None:
        fake = _fake()

        with mock.patch.object(fake, "ensure_running", side_effect=TransientError("down")):
            run = Run(fake)
        self.assertEqual(run.code, EXIT_WAREHOUSE)
        self.assertEqual(fake.sql, [])

    def test_tc13_special_characters_stored_verbatim(self) -> None:
        text = "Patient's \\ share\nline two"
        sheets = {name: list(rows) for name, rows in SHEETS.items()}
        sheets[DICTIONARY] = [
            {**r, "Business Definition": text}
            if (r["Dataset"], r["Column"]) == ("IQVIA Rx Sample", "Record_ID")
            else r
            for r in sheets[DICTIONARY]
        ]
        fake = _fake()
        run = Run(fake, sheets=sheets)
        self.assertEqual(run.code, EXIT_OK)
        self.assertEqual(fake.comments[("commercial_rx_fact", "record_id")], text)
        stmt = [s for s in fake.alters() if "`record_id` COMMENT 'Patient" in s][0]
        self.assertIn("\\'", stmt)
        self.assertIn("\\\\", stmt)
        self.assertIn("\\n", stmt)


class PrivilegeTest(unittest.TestCase):
    def test_tc16_denied_table_fails_closed(self) -> None:
        fake = _fake(deny_tables=["commercial_hcp"])
        run = Run(fake)
        self.assertEqual(run.code, EXIT_STATEMENT)
        self.assertIn("commercial_hcp: MODIFY", run.stdout)
        # only the 12 no-op probes ran: every stored comment is still the empty original
        self.assertTrue(all(v == "" for v in fake.comments.values()))
        self.assertEqual(len(fake.alters()), 12)

    def test_preflight_only_reports_and_applies_nothing(self) -> None:
        ok = Run(_fake(), ["--preflight-only"])
        self.assertEqual(ok.code, EXIT_OK)
        self.assertEqual(len(ok.fake.alters()), 12)
        denied = Run(_fake(deny_tables=["commercial_hcp"]), ["--preflight-only"])
        self.assertEqual(denied.code, EXIT_STATEMENT)


class ReadBackTest(unittest.TestCase):
    def test_tc18_mismatch_fails_and_is_named(self) -> None:
        fake = _fake()
        original = fake.execute

        def truncating(sql: str, timeout_s: int) -> None:
            original(sql, timeout_s)
            key = ("commercial_claims_fact", "paid_rate")
            if "`paid_rate` COMMENT" in sql and key in fake.comments:
                fake.comments[key] = fake.comments[key][:5]

        fake.execute = truncating  # type: ignore[method-assign]
        run = Run(fake)
        self.assertNotEqual(run.code, EXIT_OK)
        self.assertIn("commercial_claims_fact.paid_rate", run.stdout)
        self.assertIn("expected", run.stdout)

    def test_tc19_draft_prefix_on_dictionary_comment_fails(self) -> None:
        text = DRAFT_PREFIX + "Record ID"
        sheets = {name: list(rows) for name, rows in SHEETS.items()}
        sheets[DICTIONARY] = [
            {**r, "Business Definition": text}
            if (r["Dataset"], r["Column"]) == ("IQVIA Rx Sample", "Record_ID")
            else r
            for r in sheets[DICTIONARY]
        ]
        run = Run(_fake(), sheets=sheets)
        self.assertNotEqual(run.code, EXIT_OK)
        self.assertIn("commercial_rx_fact.record_id", run.stdout.split("Read-back mismatches")[1])


if __name__ == "__main__":
    unittest.main()
