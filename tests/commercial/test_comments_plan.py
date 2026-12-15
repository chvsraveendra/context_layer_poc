"""Pure comment plan: dictionary match, drafts, patient guard, unmapped, length guard, report."""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from context_layer.commercial import comments, ontology, qa, workbook
from context_layer.commercial.comments import (
    DRAFT_PREFIX,
    MAX_COMMENT_CHARS,
    CommentsConfig,
    Draft,
    build_plan,
    read_config,
    render_report,
)
from context_layer.commercial.deploy import ConfigError

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONFIG = ROOT / "ontology" / "commercial"


def _row(dataset: str, column: str, definition: Any = "Defined") -> dict[str, Any]:
    return {"Dataset": dataset, "Column": column, "Business Definition": definition}


class _PlanCase(unittest.TestCase):
    onto = ontology.load(CONFIG)

    def plan(
        self,
        rows: list[dict[str, Any]],
        drafts: tuple[Draft, ...] = (),
        dataset_tables: dict[str, tuple[str, ...]] | None = None,
    ) -> comments.CommentPlan:
        tables = dataset_tables or {"Product Master": ("commercial_product",)}
        return build_plan(self.onto, {"Data Dictionary": rows}, CommentsConfig(tables, drafts))


class RealWorkbookTest(unittest.TestCase):
    def test_counts_match_the_requirement(self) -> None:
        onto = ontology.load(CONFIG)
        plan = build_plan(onto, workbook.read_all(WORKBOOK), read_config(CONFIG))
        sources = [c.source for c in plan.comments]
        self.assertEqual(len(plan.comments), 74)
        self.assertEqual(sources.count(comments.SOURCE_DICTIONARY), 65)
        self.assertEqual(sources.count(comments.SOURCE_DRAFT), 9)
        self.assertTrue(plan.ok, render_report(plan))
        self.assertEqual(plan.skipped_patient, ())

    def test_dictionary_texts_are_verbatim_and_unprefixed(self) -> None:
        onto = ontology.load(CONFIG)
        sheets = workbook.read_all(WORKBOOK)
        plan = build_plan(onto, sheets, read_config(CONFIG))
        by_key = {(c.table, c.column): c for c in plan.comments}
        rebate = by_key[("commercial_rebate_fact", "rebate_amount_usd")]
        self.assertEqual(rebate.text, "Invented rebate amount; not actual contract economics")
        for c in plan.comments:
            if c.source == comments.SOURCE_DICTIONARY:
                self.assertFalse(c.text.startswith(DRAFT_PREFIX))
            else:
                self.assertTrue(c.text.startswith(DRAFT_PREFIX))

    def test_caremark_rows_reach_both_tables(self) -> None:
        onto = ontology.load(CONFIG)
        plan = build_plan(onto, workbook.read_all(WORKBOOK), read_config(CONFIG))
        by_key = {(c.table, c.column): c.text for c in plan.comments}
        self.assertEqual(
            by_key[("commercial_coverage_fact", "plan_id")],
            by_key[("commercial_utilization_fact", "plan_id")],
        )


class ConfigTest(unittest.TestCase):
    def test_read_config_ignores_comment_key(self) -> None:
        config = read_config(CONFIG)
        self.assertEqual(len(config.dataset_tables), 7)
        self.assertEqual(len(config.drafts), 9)
        self.assertFalse(any(d.text.startswith(DRAFT_PREFIX) for d in config.drafts))

    def test_missing_file_is_config_error(self) -> None:
        with self.assertRaises(ConfigError):
            read_config(ROOT / "no_such_dir")

    def test_patient_guard_is_the_qa_set(self) -> None:
        self.assertIs(vars(comments)["PATIENT_COLUMNS"], qa.PATIENT_COLUMNS)

    def test_limit_constant(self) -> None:
        self.assertEqual(MAX_COMMENT_CHARS, 64_000)


class PlanTest(_PlanCase):
    def test_exact_lowercased_match(self) -> None:
        plan = self.plan([_row("Product Master", "Brand_Name", "Brand")])
        match = [c for c in plan.comments if c.column == "brand_name"]
        self.assertEqual(
            [(c.table, c.text, c.source) for c in match],
            [("commercial_product", "Brand", comments.SOURCE_DICTIONARY)],
        )

    def test_patient_row_skipped_and_reported(self) -> None:
        plan = self.plan([_row("Product Master", "Patient_ID", "x")])
        self.assertEqual(plan.skipped_patient, (("Product Master", "Patient_ID"),))
        self.assertEqual(plan.unmatched, ())
        self.assertFalse(any(c.column == "patient_id" for c in plan.comments))
        self.assertIn("Product Master.Patient_ID", render_report(plan))

    def test_unknown_column_is_unmatched(self) -> None:
        plan = self.plan([_row("Product Master", "Nope", "x")])
        self.assertEqual(plan.unmatched, (("Product Master", "Nope"),))
        self.assertFalse(plan.ok)

    def test_unknown_dataset_is_unmatched(self) -> None:
        plan = self.plan([_row("Mystery Sheet", "Brand_Name", "x")])
        self.assertEqual(plan.unmatched, (("Mystery Sheet", "Brand_Name"),))

    def test_blank_definition_is_unmatched(self) -> None:
        plan = self.plan([_row("Product Master", "Brand_Name", "  ")])
        self.assertEqual(plan.unmatched, (("Product Master", "Brand_Name"),))
        self.assertIn(("commercial_product", "brand_name"), plan.unmapped)

    def test_target_without_row_or_draft_is_unmapped(self) -> None:
        plan = self.plan([_row("Product Master", "Brand_Name", "Brand")])
        self.assertIn(("commercial_product", "product_id"), plan.unmapped)
        self.assertFalse(plan.ok)

    def test_draft_fills_gap_with_prefix(self) -> None:
        draft = Draft("commercial_product", "product_id", "Product key")
        plan = self.plan([], drafts=(draft,))
        got = [c for c in plan.comments if c.column == "product_id"]
        self.assertEqual(got[0].text, DRAFT_PREFIX + "Product key")
        self.assertEqual(got[0].source, comments.SOURCE_DRAFT)

    def test_dictionary_row_beats_draft(self) -> None:
        draft = Draft("commercial_product", "product_id", "Product key")
        plan = self.plan([_row("Product Master", "Product_ID", "From dictionary")], drafts=(draft,))
        got = [c for c in plan.comments if c.column == "product_id"]
        self.assertEqual(
            [(c.text, c.source) for c in got], [("From dictionary", comments.SOURCE_DICTIONARY)]
        )

    def test_draft_outside_targets_is_config_error(self) -> None:
        with self.assertRaises(ConfigError):
            self.plan([], drafts=(Draft("commercial_product", "nope", "x"),))
        with self.assertRaises(ConfigError):
            self.plan([], drafts=(Draft("no_table", "product_id", "x"),))

    def test_mapping_to_unknown_table_is_config_error(self) -> None:
        with self.assertRaises(ConfigError):
            self.plan([], dataset_tables={"Product Master": ("no_table",)})

    def test_single_quote_definition_is_kept_raw(self) -> None:
        plan = self.plan([_row("Product Master", "Brand_Name", "Brand's \\ name")])
        got = [c for c in plan.comments if c.column == "brand_name"]
        self.assertEqual(got[0].text, "Brand's \\ name")

    def test_length_guard(self) -> None:
        over = "a" * (MAX_COMMENT_CHARS + 1)
        plan = self.plan([_row("Product Master", "Brand_Name", over)])
        self.assertEqual(
            plan.too_long, (("commercial_product", "brand_name", MAX_COMMENT_CHARS + 1),)
        )
        self.assertFalse(plan.ok)
        at_limit = self.plan([_row("Product Master", "Brand_Name", "a" * MAX_COMMENT_CHARS)])
        self.assertEqual(at_limit.too_long, ())


class ReportTest(_PlanCase):
    def test_sections_separate_dictionary_from_drafts(self) -> None:
        draft = Draft("commercial_product", "product_id", "Product key")
        plan = self.plan([_row("Product Master", "Brand_Name", "Brand")], drafts=(draft,))
        report = render_report(plan)
        dict_pos = report.index("Dictionary-sourced comments (1)")
        draft_pos = report.index("Drafted comments (needs steward review) (1)")
        self.assertLess(dict_pos, draft_pos)
        self.assertIn(
            f"commercial_product.product_id: {DRAFT_PREFIX}Product key", report[draft_pos:]
        )
        self.assertNotIn(DRAFT_PREFIX, report[dict_pos:draft_pos])
        for title in ("Skipped patient columns", "Unmapped columns", "Unmatched dictionary rows"):
            self.assertIn(title, report)


if __name__ == "__main__":
    unittest.main()
