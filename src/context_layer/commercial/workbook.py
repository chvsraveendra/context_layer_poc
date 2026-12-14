"""Read the Commercial workbook into row dicts. I/O edge: openpyxl only."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import openpyxl

# One workbook row: {column header: cell value}. Values are untyped at this edge.
Row = dict[str, Any]
Sheets = Mapping[str, list[Row]]


def read_all(path: Path) -> dict[str, list[Row]]:
    """Return {sheet_name: rows}. Each row is {header: value}; blank rows dropped."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sheets: dict[str, list[Row]] = {}
        for name in wb.sheetnames:
            rows = wb[name].iter_rows(values_only=True)
            header = next(rows, None)
            if header is None:
                sheets[name] = []
                continue
            names = [str(h) for h in header]
            sheets[name] = [
                dict(zip(names, row, strict=False))
                for row in rows
                if any(cell is not None for cell in row)
            ]
        return sheets
    finally:
        wb.close()
