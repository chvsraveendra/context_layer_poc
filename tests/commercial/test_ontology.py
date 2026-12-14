"""Ontology config is valid against the Commercial workbook."""

from __future__ import annotations

import unittest
from pathlib import Path

from context_layer.commercial import ontology, workbook
from context_layer.commercial.workbook import Sheets

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "ontology" / "commercial"
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"


class OntologyValidationTest(unittest.TestCase):
    sheets: Sheets
    onto: ontology.Ontology
    report: ontology.Report

    @classmethod
    def setUpClass(cls) -> None:
        cls.sheets = workbook.read_all(WORKBOOK)
        cls.onto = ontology.load(CONFIG)
        cls.report = ontology.validate(cls.onto, cls.sheets)

    def test_no_validation_errors(self) -> None:
        self.assertEqual(self.report.errors, (), "\n".join(self.report.errors))

    def test_every_fact_has_a_grain_and_key(self) -> None:
        for e in self.onto.entities.values():
            if e.kind == "fact":
                self.assertIsNotNone(e.grain, e.name)
                self.assertIsNotNone(e.key, e.name)

    def test_unmapped_fields_are_the_known_open_items(self) -> None:
        # Fields no entity covers. Each must be an intentional gap, not an oversight.
        self.assertEqual(
            set(self.report.unmapped),
            {
                # Redundant with Product Master (Brand_Name, Synthetic_NDC), or derivable.
                "IQVIA Rx Sample.Brand_Name",
                "ESI Ascent Sample.Brand_Name",
                "Optum Claims Sample.Synthetic_NDC",
                "Caremark Sample.Synthetic_NDC",
                "Optum Claims Sample.Paid_Rate",
                # No target in the workbook's Source Mapping; kept in silver until decided.
                "Optum Claims Sample.Allowed_Amount_USD",
                "Optum Claims Sample.Patient_OOP_USD",
                "Caremark Sample.Illustrative_Rebate_USD",
                "Caremark Sample.PA_Required",
            },
        )


class OntologyNegativeTest(unittest.TestCase):
    def test_unknown_source_column_is_an_error(self) -> None:
        sheets = {"Product Master": [{"Product_ID": "PRD001"}]}
        bad = ontology.Ontology(
            entities={
                "Product": ontology.Entity(
                    "Product",
                    "dim",
                    "commercial_product",
                    "Product_ID",
                    None,
                    ("Product Master.Missing",),
                    (),
                ),
            },
            relations=(),
        )
        report = ontology.validate(bad, sheets)
        self.assertFalse(report.ok)
        self.assertIn("unknown source column Product Master.Missing", report.errors[0])

    def test_relation_endpoint_must_be_an_entity(self) -> None:
        bad = ontology.Ontology(
            entities={},
            relations=(ontology.Relation("Ghost", "forPlan", "Plan"),),
        )
        report = ontology.validate(bad, {})
        self.assertEqual(len(report.errors), 2)


if __name__ == "__main__":
    unittest.main()
