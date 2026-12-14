"""Commercial QA checks Q01-Q08 as pure functions over {sheet: rows}.

Each check returns Failure records. An empty list means the check passed.
Q04 compares at cent precision: the workbook states the rebate equals units x rate exactly,
and money is held to the cent.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from context_layer.commercial.ontology import DATA_SHEETS
from context_layer.commercial.workbook import Row, Sheets

TIERS = frozenset({1, 2, 3, 4})
# Column names that would identify a person. Matched exactly, lower-cased.
PATIENT_COLUMNS = frozenset(
    {"patient_id", "patient_name", "patient_dob", "date_of_birth", "npi", "ssn"}
)


@dataclass(frozen=True)
class Failure:
    check: str
    sheet: str
    row: str
    detail: str


def _id(row: Row, key: str) -> str:
    return str(row.get(key))


def q01_trx_ge_nrx(sheets: Sheets) -> list[Failure]:
    return [
        Failure(
            "Q01",
            "IQVIA Rx Sample",
            _id(r, "Record_ID"),
            f"TRx_Est={r['TRx_Est']} < NRx_Est={r['NRx_Est']}",
        )
        for r in sheets["IQVIA Rx Sample"]
        if r["TRx_Est"] < r["NRx_Est"]
    ]


def q02_claims_balance(sheets: Sheets) -> list[Failure]:
    return [
        Failure(
            "Q02",
            "Optum Claims Sample",
            _id(r, "Aggregate_ID"),
            f"paid+rejected={r['Paid_Claims'] + r['Rejected_Claims']} "
            f"!= submitted={r['Submitted_Claims']}",
        )
        for r in sheets["Optum Claims Sample"]
        if r["Paid_Claims"] + r["Rejected_Claims"] != r["Submitted_Claims"]
    ]


def q03_paid_rate_bounds(sheets: Sheets) -> list[Failure]:
    return [
        Failure(
            "Q03",
            "Optum Claims Sample",
            _id(r, "Aggregate_ID"),
            f"Paid_Rate={r['Paid_Rate']} outside [0,1]",
        )
        for r in sheets["Optum Claims Sample"]
        if not 0 <= r["Paid_Rate"] <= 1
    ]


def q04_rebate_arithmetic(sheets: Sheets) -> list[Failure]:
    out: list[Failure] = []
    for r in sheets["ESI Ascent Sample"]:
        expected = round(r["Eligible_Units"] * r["Rebate_Per_Unit_USD"], 2)
        actual = round(r["Illustrative_Rebate_USD"], 2)
        if expected != actual:
            out.append(
                Failure(
                    "Q04",
                    "ESI Ascent Sample",
                    _id(r, "Settlement_ID"),
                    f"rebate={actual} != units*rate={expected}",
                )
            )
    return out


def _fk_failures(
    check: str, sheet: str, rows: list[Row], key: str, key_id: str, valid: frozenset[object]
) -> list[Failure]:
    return [
        Failure(check, sheet, _id(r, key_id), f"{key}={r[key]} not in master")
        for r in rows
        if r[key] not in valid
    ]


def q05_product_fk(sheets: Sheets) -> list[Failure]:
    valid: frozenset[object] = frozenset(r["Product_ID"] for r in sheets["Product Master"])
    out: list[Failure] = []
    for sheet, id_col in (
        ("IQVIA Rx Sample", "Record_ID"),
        ("ESI Ascent Sample", "Settlement_ID"),
        ("Optum Claims Sample", "Aggregate_ID"),
        ("Caremark Sample", "Coverage_Record_ID"),
    ):
        out += _fk_failures("Q05", sheet, sheets[sheet], "Product_ID", id_col, valid)
    return out


def q06_plan_fk(sheets: Sheets) -> list[Failure]:
    valid: frozenset[object] = frozenset(r["Plan_ID"] for r in sheets["Plan Master"])
    out: list[Failure] = []
    for sheet, id_col in (
        ("ESI Ascent Sample", "Settlement_ID"),
        ("Optum Claims Sample", "Aggregate_ID"),
        ("Caremark Sample", "Coverage_Record_ID"),
    ):
        out += _fk_failures("Q06", sheet, sheets[sheet], "Plan_ID", id_col, valid)
    return out


def q07_tier_range(sheets: Sheets) -> list[Failure]:
    return [
        Failure(
            "Q07",
            "Caremark Sample",
            _id(r, "Coverage_Record_ID"),
            f"Formulary_Tier={r['Formulary_Tier']}",
        )
        for r in sheets["Caremark Sample"]
        if r["Formulary_Tier"] not in TIERS
    ]


def q08_no_patient_columns(sheets: Sheets) -> list[Failure]:
    out: list[Failure] = []
    for sheet, rows in sheets.items():
        if not rows or sheet not in DATA_SHEETS:
            continue
        for col in rows[0]:
            if str(col).lower() in PATIENT_COLUMNS:
                out.append(Failure("Q08", sheet, "-", f"patient-identifier column {col}"))
    return out


CHECKS: tuple[Callable[[Sheets], list[Failure]], ...] = (
    q01_trx_ge_nrx,
    q02_claims_balance,
    q03_paid_rate_bounds,
    q04_rebate_arithmetic,
    q05_product_fk,
    q06_plan_fk,
    q07_tier_range,
    q08_no_patient_columns,
)


def run_all(sheets: Sheets) -> list[Failure]:
    return [f for check in CHECKS for f in check(sheets)]
