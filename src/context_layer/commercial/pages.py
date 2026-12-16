"""Generate one draft business page per Integration Rules row R01-R12 (CDM-03).

Two steps, as in `domain.py`. The plan step is pure: select the in-scope rows, build the page
dicts, render them to text, and decide per page what to do against the existing file. The I/O step
reads the workbook and the domain definition, then writes each page atomically (temp file in the
output directory, then `os.replace`) and prints the run report. Paths and sources are `main()`
keyword arguments (test seams); the only CLI flag is `--workbook` (DECISIONS.md D-01, D-03).

Scope is R01-R12 only. The sheet may hold more rules (R13-R40 are out of scope); in-scope IDs are
selected explicitly, never inferred from the row count. The page file contract (location, 10 keys,
`schema_version` 1, never-overwrite rule) is ADR-0007 and `docs/requirements/data.md#business-page`.

Exit codes: 0 ok; 1 config/validation (nothing written); 2 usage error (bad command-line flag,
raised by argparse); 3 write failure (pages already written are logged). Messages name the field
and the Rule ID (or the row number when the ID itself is blank or malformed), never a cell value.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import logging
import lzma
import os
import re
import sys
import zipfile
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from xml.etree.ElementTree import ParseError

from openpyxl.utils.exceptions import InvalidFileException

from context_layer.commercial import ontology, workbook
from context_layer.commercial.build import DEFAULT_WORKBOOK
from context_layer.commercial.deploy import DEFAULT_CONFIG, ConfigError
from context_layer.commercial.domain import DEFINITION_PATH, read_definition
from context_layer.commercial.workbook import Row

__all__ = [
    "EXPECTED_PAGES",
    "SCHEMA_VERSION",
    "SHEET_NAME",
    "Action",
    "WriteFailure",
    "build_page",
    "decide",
    "main",
    "read_domain_name",
    "render",
    "select_rows",
    "write_pages",
]

log = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_CONFIG = 1
EXIT_WRITE = 3
PAGES_DIR = Path("business-pages") / "commercial"

SHEET_NAME = "Integration Rules"
COL_ID = "Rule ID"
COL_AREA = "Area"
COL_RULE = "Business / technical rule"
COL_RATIONALE = "Rationale"
REQUIRED_HEADERS = (COL_ID, COL_AREA, COL_RULE, COL_RATIONALE)
SCHEMA_VERSION = 1
EXPECTED_PAGES = 12
STATUS_DRAFT = "draft"
CERTIFICATION_KEYS = ("reviewer", "date", "decision", "reason")

# In scope: R01-R12 only. R13-R40 are AI-governance rules, out of scope (a separate story); they
# are well-formed IDs (ID_PATTERN) that are ignored, not errors. fullmatch only, so a trailing
# newline cannot slip past `$`, and page_id is safe to use in a path.
PAGE_ID_PATTERN = re.compile(r"R(0[1-9]|1[0-2])")
ID_PATTERN = re.compile(r"R\d{2}")


def _blank(value: Any) -> bool:
    return value is None or not str(value).strip()


# What `workbook.read_all` (openpyxl + zipfile) raises on a missing, non-workbook or corrupt
# file. Per zipfile member codec: zlib.error (deflate), lzma.LZMAError, OSError (bzip2);
# NotImplementedError (unsupported method) and RuntimeError (encrypted member) come from
# zipfile itself. EOFError is deliberately absent: zipfile raises it only when the file is
# truncated mid-read, and the central-directory overlap check turns an oversized member
# into BadZipFile first.
_READ_ERRORS = (
    OSError,
    ValueError,
    KeyError,
    zipfile.BadZipFile,
    InvalidFileException,
    ParseError,
    zlib.error,
    lzma.LZMAError,
    NotImplementedError,
    RuntimeError,
)


def _check_headers(rows: Sequence[Row]) -> None:
    present = {header for row in rows for header in row}
    missing = [h for h in REQUIRED_HEADERS if h not in present]
    if missing:
        raise ConfigError(f"{SHEET_NAME}: missing header(s): {', '.join(map(repr, missing))}")


def select_rows(rows: Sequence[Row]) -> list[Row]:
    """The 12 in-scope rows R01-R12 sorted by id; ConfigError on any violation (FR-1).

    Messages cite the Rule ID. Only a blank or malformed ID, which cannot be cited, falls back to a
    sheet-style row number (header is row 1) counted over the non-blank rows `workbook.read_all`
    returns. Messages never include a cell value.
    """
    if not rows:
        raise ConfigError(f"{SHEET_NAME}: sheet has no data rows")
    _check_headers(rows)
    selected: dict[str, Row] = {}
    for number, row in enumerate(rows, start=2):
        raw = row.get(COL_ID)
        if _blank(raw):
            raise ConfigError(f"{SHEET_NAME}: row {number}: blank {COL_ID}")
        rule_id = str(raw)
        if not ID_PATTERN.fullmatch(rule_id):
            raise ConfigError(
                f"{SHEET_NAME}: row {number}: {COL_ID} is malformed (value not shown)"
            )
        if not PAGE_ID_PATTERN.fullmatch(rule_id):
            continue
        if rule_id in selected:
            raise ConfigError(f"{SHEET_NAME}: {rule_id}: duplicate in-scope {COL_ID}")
        selected[rule_id] = row
    if len(selected) != EXPECTED_PAGES:
        raise ConfigError(
            f"{SHEET_NAME}: found {len(selected)} in-scope rows, expected {EXPECTED_PAGES}"
        )
    for rule_id, row in selected.items():
        blank = [c for c in (COL_AREA, COL_RULE, COL_RATIONALE) if _blank(row.get(c))]
        if blank:
            raise ConfigError(f"{SHEET_NAME}: {rule_id}: blank {', '.join(map(repr, blank))}")
    return [selected[rule_id] for rule_id in sorted(selected)]


def build_page(row: Row, domain_name: str) -> dict[str, Any]:
    """The 10-key page dict (FR-2). Text is cast to str, copied with no strip or normalisation."""
    page_id = str(row[COL_ID])
    return {
        "schema_version": SCHEMA_VERSION,
        "page_id": page_id,
        "rule_id": page_id,
        "area": str(row[COL_AREA]),
        "rule": str(row[COL_RULE]),
        "rationale": str(row[COL_RATIONALE]),
        "applies_to": [],
        "domain": domain_name,
        "status": STATUS_DRAFT,
        "certification": dict.fromkeys(CERTIFICATION_KEYS),
    }


def render(page: dict[str, Any]) -> str:
    """Canonical text: sorted keys, indent 2, non-ASCII kept, one trailing LF (FR-2)."""
    return json.dumps(page, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def read_domain_name(config_dir: Path, definition_path: Path = DEFINITION_PATH) -> str:
    """The domain `name` from the definition file, read at run time (FR-3); ConfigError if bad."""
    try:
        onto = ontology.load(config_dir)
    except (OSError, ValueError, KeyError) as exc:
        raise ConfigError(f"cannot read ontology config: {type(exc).__name__}") from None
    return read_definition(definition_path, onto).name


@dataclass(frozen=True)
class Action:
    """What to do with one page: write it, leave it (unchanged), or skip it with a reason."""

    kind: Literal["write", "unchanged", "skip"]
    reason: str | None = None


def _safe_status(status: Any) -> str:
    """The existing status for the skip reason: control characters replaced, at most 40 chars."""
    text = "".join(c if c.isprintable() else " " for c in str(status))
    return text[:40]


def decide(page_id: str, rendered: str, existing_bytes: bytes | None) -> Action:
    """Per-page action against the existing file, in memory only (FR-4); never touches the file.

    ConfigError on an existing page that is not a JSON object with `status` and `certification`.
    Messages carry the page id, never file content (the status value appears only in the skip
    reason, as the report requires).
    """
    if existing_bytes is None:
        return Action("write")
    try:
        existing = json.loads(existing_bytes)
    except ValueError:
        raise ConfigError(f"{page_id}: existing page is not valid JSON") from None
    if not isinstance(existing, dict):
        raise ConfigError(f"{page_id}: existing page is not a JSON object")
    missing = [k for k in ("status", "certification") if k not in existing]
    if missing:
        raise ConfigError(f"{page_id}: existing page is missing {', '.join(map(repr, missing))}")
    status = existing["status"]
    if status != STATUS_DRAFT:
        return Action("skip", f"status:{_safe_status(status)}")
    certification = existing["certification"]
    if not isinstance(certification, dict):
        raise ConfigError(f"{page_id}: existing page 'certification' is not an object")
    if any(certification.get(key) is not None for key in CERTIFICATION_KEYS):
        return Action("skip", "certification-present")
    if existing_bytes == rendered.encode("utf-8"):
        return Action("unchanged")
    return Action("write")


class WriteFailure(Exception):
    """An I/O error while writing a page; `written` holds the page ids already replaced."""

    def __init__(self, page_id: str, written: list[str]) -> None:
        super().__init__(f"write failed at {page_id}")
        self.page_id = page_id
        self.written = written


def write_pages(plan: Sequence[tuple[str, str, Action]], out_dir: Path) -> list[str]:
    """Write each `write` page via `<id>.json.tmp` then `os.replace`; return the ids written (FR-5).

    Unchanged and skipped pages are never opened. On OSError the temp file is removed and
    WriteFailure carries the ids already written (D-03).
    """
    written: list[str] = []
    for page_id, rendered, action in plan:
        if action.kind != "write":
            continue
        tmp = out_dir / f"{page_id}.json.tmp"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(rendered.encode("utf-8"))
            os.replace(tmp, out_dir / f"{page_id}.json")
        except OSError:
            # Best-effort cleanup: a failed unlink must not replace the write error (exit 3).
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
            raise WriteFailure(page_id, written) from None
        written.append(page_id)
    return written


def _setup_logging() -> None:
    log.setLevel(logging.INFO)
    if not log.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        log.addHandler(handler)


def _plan(rows: Sequence[Row], domain_name: str, out_dir: Path) -> list[tuple[str, str, Action]]:
    """Render and decide all pages in memory; nothing is written (FR-5)."""
    plan: list[tuple[str, str, Action]] = []
    for row in select_rows(rows):
        page = build_page(row, domain_name)
        page_id = page["page_id"]
        rendered = render(page)
        path = out_dir / f"{page_id}.json"
        try:
            existing = path.read_bytes() if path.exists() else None
        except OSError:
            raise ConfigError(f"{page_id}: cannot read existing page") from None
        plan.append((page_id, rendered, decide(page_id, rendered, existing)))
    return plan


def _report(
    workbook_path: Path,
    digest: str,
    plan: Sequence[tuple[str, str, Action]],
    written: Sequence[str],
) -> str:
    unchanged = [pid for pid, _, a in plan if a.kind == "unchanged"]
    skipped = [(pid, a.reason) for pid, _, a in plan if a.kind == "skip"]
    lines = [
        f"workbook: {workbook_path}",
        f"workbook sha256: {digest[:12]}",
        f"written: {len(written)} {', '.join(written)}".rstrip(),
        f"unchanged: {len(unchanged)} {', '.join(unchanged)}".rstrip(),
        f"skipped: {len(skipped)}",
    ]
    lines += [f"  {pid}: {reason}" for pid, reason in skipped]
    lines.append(f"total: {len(written) + len(unchanged) + len(skipped)}")
    return "\n".join(lines)


def main(
    argv: Sequence[str] | None = None,
    *,
    out_dir: Path = PAGES_DIR,
    definition_path: Path = DEFINITION_PATH,
    config_dir: Path = DEFAULT_CONFIG,
    read_sheets: Callable[[Path], Mapping[str, list[Row]]] = workbook.read_all,
) -> int:
    """CLI entry: read, plan all 12 pages in memory, write, report (FR-5, FR-6, FR-7).

    Exit 0 ok; 1 config/validation (nothing written; includes a missing workbook); 2 usage error
    (argparse, bad flag); 3 write failure.
    """
    _setup_logging()
    parser = argparse.ArgumentParser(prog="context-layer-pages", allow_abbrev=False)
    parser.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        try:
            digest = hashlib.sha256(args.workbook.read_bytes()).hexdigest()
        except OSError:
            raise ConfigError("cannot read workbook file") from None
        try:
            sheets = read_sheets(args.workbook)
        except _READ_ERRORS as exc:  # class name only (may carry cell content)
            raise ConfigError(f"cannot read workbook: {type(exc).__name__}") from None
        if SHEET_NAME not in sheets:
            raise ConfigError(f"workbook has no {SHEET_NAME!r} sheet")
        domain_name = read_domain_name(config_dir, definition_path)
        plan = _plan(sheets[SHEET_NAME], domain_name, out_dir)
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return EXIT_CONFIG
    try:
        written = write_pages(plan, out_dir)
    except WriteFailure as exc:
        log.error(
            "write failed at %s; pages already written: %s",
            exc.page_id,
            ", ".join(exc.written) or "none",
        )
        return EXIT_WRITE
    print(_report(args.workbook, digest, plan, written))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
