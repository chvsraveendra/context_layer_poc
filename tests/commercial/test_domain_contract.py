"""Contract tests for the domain command, TC-31 to TC-35 (CDM-02 T-08)."""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
import typing
import unittest
from pathlib import Path

from context_layer.commercial import deploy, domain, load

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
DATA_MD = ROOT / "docs" / "requirements" / "data.md"
PYPROJECT = ROOT / "pyproject.toml"
DEFINITION = ROOT / domain.DEFINITION_PATH
README_SECTION = re.compile(r"^## Domain command\s*$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)
DATA_SECTION = re.compile(r"^### commercial-domain\s*$(.*?)(?=^### |\Z)", re.MULTILINE | re.DOTALL)
# Paths CDM-02 must not touch (AC 9). data.md is checked separately, section-wise.
PROTECTED_PATHS = (
    "ontology/commercial",
    "src/context_layer/commercial/gold_types.py",
    "src/context_layer/commercial/deploy.py",
    "src/context_layer/commercial/load.py",
)


def _git(*args: str) -> subprocess.CompletedProcess[str] | None:
    """Run git in the repo; None when git itself is unavailable."""
    try:
        return subprocess.run(
            ["git", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None


class DefinitionFileTest(unittest.TestCase):
    """TC-31: the definition file has exactly the contracted fields and is not left out of git."""

    definition: dict[str, typing.Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.definition = json.loads(DEFINITION.read_text(encoding="utf-8"))

    def test_tc31_exact_keys_and_types(self) -> None:
        d = self.definition
        self.assertEqual(set(d), {"name", "description", "owner", "member_tables"})
        self.assertEqual(set(d), set(domain.DEFINITION_FIELDS))
        self.assertEqual(d["name"], "Commercial")
        self.assertEqual(d["owner"], "Oleg Zabolotsky")
        self.assertIsInstance(d["description"], str)
        self.assertTrue(d["description"].strip())
        members = d["member_tables"]
        self.assertIsInstance(members, list)
        self.assertEqual(len(members), 12)
        self.assertEqual(len(set(members)), 12)
        self.assertTrue(all(isinstance(m, str) and m for m in members))

    def test_tc31_file_is_git_tracked(self) -> None:
        rel = domain.DEFINITION_PATH.as_posix()
        tracked = _git("ls-files", "--error-unmatch", rel)
        if tracked is None:
            self.skipTest("git unavailable")
        if tracked.returncode == 0:
            return
        # Before the feature commit the file is untracked; it must at least not be git-ignored,
        # otherwise it could never be committed.
        ignored = _git("check-ignore", "-q", rel)
        assert ignored is not None
        self.assertEqual(ignored.returncode, 1, f"{rel} is untracked and git-ignored")


class DataContractTest(unittest.TestCase):
    """TC-32: data.md commercial-domain stays in sync with the module constant and the file."""

    section: str

    @classmethod
    def setUpClass(cls) -> None:
        match = DATA_SECTION.search(DATA_MD.read_text(encoding="utf-8"))
        assert match is not None, "data.md has no commercial-domain contract"
        cls.section = match.group(1)

    def test_tc32_definition_file_equals_constant(self) -> None:
        match = re.search(r'^\s*definition_file:\s*"([^"]+)"', self.section, re.MULTILINE)
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.group(1), domain.DEFINITION_PATH.as_posix())

    def test_tc32_documented_fields_match_file(self) -> None:
        match = re.search(r'^\s*definition_fields:\s*"([^"]+)"', self.section, re.MULTILINE)
        self.assertIsNotNone(match)
        assert match is not None
        text = match.group(1)
        positions = [text.find(f) for f in domain.DEFINITION_FIELDS]
        self.assertNotIn(-1, positions, text)
        self.assertEqual(positions, sorted(positions))
        file_keys = tuple(json.loads(DEFINITION.read_text(encoding="utf-8")))
        self.assertEqual(file_keys, domain.DEFINITION_FIELDS)


def _strip_domain_section(text: str) -> str:
    return DATA_SECTION.sub("", text)


class ProtectedFilesTest(unittest.TestCase):
    """TC-33: nothing outside the commercial-domain section additions changed against main."""

    def _base(self) -> str:
        probe = _git("rev-parse", "--verify", "--quiet", "main")
        if probe is None or probe.returncode != 0:
            self.skipTest("git or main unavailable")
        return "main"

    def test_tc33_protected_paths_unchanged_against_main(self) -> None:
        base = self._base()
        diff = _git("diff", "--name-only", base, "--", *PROTECTED_PATHS)
        assert diff is not None
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertEqual(diff.stdout.split(), [])

    def test_tc33_requirements_only_domain_section_changed_against_main(self) -> None:
        base = self._base()
        names = _git("diff", "--name-only", base, "--", "docs/requirements")
        assert names is not None
        changed = set(names.stdout.split()) - {"docs/requirements/RTM.md"}  # intake bookkeeping
        self.assertLessEqual(changed, {"docs/requirements/data.md"})
        old = _git("show", f"{base}:docs/requirements/data.md")
        assert old is not None
        self.assertEqual(old.returncode, 0, old.stderr)
        current = DATA_MD.read_text(encoding="utf-8")
        self.assertEqual(
            _strip_domain_section(old.stdout).strip(), _strip_domain_section(current).strip()
        )

    def test_tc33_public_signatures_of_deploy_and_load_are_unchanged_by_domain(self) -> None:
        # Importers of the DBX-01/02 seam keep working: domain reuses, never redefines, them.
        self.assertIs(vars(domain)["with_retry"], deploy.with_retry)
        self.assertIs(vars(domain)["validate_identifier"], deploy.validate_identifier)
        self.assertIs(vars(domain)["table_names"], deploy.table_names)
        self.assertIs(vars(domain)["LoadWarehouse"], load.LoadWarehouse)


class EntryPointTest(unittest.TestCase):
    """TC-34: CLI interface and reuse of the existing seams."""

    def test_tc34_main_returns_int(self) -> None:
        self.assertEqual(typing.get_type_hints(domain.main)["return"], int)

    def test_tc34_exit_codes_match_deploy(self) -> None:
        exits = {n: v for n, v in vars(domain).items() if n.startswith("EXIT_")}
        self.assertEqual(exits, {n: getattr(deploy, n) for n in exits})
        self.assertEqual(sorted(exits.values()), [0, 1, 3, 4])

    def test_tc34_script_maps_to_domain_main(self) -> None:
        scripts = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["scripts"]
        self.assertEqual(scripts["context-layer-domain"], "context_layer.commercial.domain:main")
        module, _, attr = scripts["context-layer-domain"].partition(":")
        self.assertEqual(module, domain.__name__)
        self.assertIs(getattr(domain, attr), domain.main)

    def test_tc34_seam_symbols_are_reused_not_copied(self) -> None:
        self.assertIs(vars(domain)["with_retry"], deploy.with_retry)
        self.assertIs(vars(domain)["validate_identifier"], deploy.validate_identifier)
        self.assertIs(vars(domain)["table_names"], deploy.table_names)
        self.assertIs(vars(domain)["LoadWarehouse"], load.LoadWarehouse)
        self.assertNotIn("Warehouse", vars(domain))


class ReadmeTest(unittest.TestCase):
    """TC-35: the README domain section documents the operational obligations."""

    section: str

    @classmethod
    def setUpClass(cls) -> None:
        match = README_SECTION.search(README.read_text(encoding="utf-8"))
        assert match is not None, "README has no 'Domain command' section"
        cls.section = match.group(1)

    def test_tc35_required_phrases(self) -> None:
        for phrase in (
            "DROP",
            "CREATE OR REPLACE",
            "APPLY TAG",
            "USE SCHEMA",
            "domains/commercial.json",
            "context-layer-domain",
        ):
            self.assertIn(phrase, self.section)

    def test_tc35_rerun_rule(self) -> None:
        self.assertRegex(self.section, r"Rerun after any `DROP` or `CREATE OR REPLACE`")
        self.assertRegex(self.section, r"`OPTIMIZE` and overwrite keep tags")

    def test_tc35_exit_code_table(self) -> None:
        for code in (0, 1, 3, 4):
            self.assertRegex(self.section, rf"(?m)^\| {code} \|", msg=str(code))
        self.assertNotRegex(self.section, r"(?m)^\| 2 \|")


if __name__ == "__main__":
    unittest.main()
