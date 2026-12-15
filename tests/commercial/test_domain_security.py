"""Security tests: injection and credential leakage, TC-24..TC-27 (CDM-02 T-07)."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from context_layer.commercial.deploy import EXIT_CONFIG, EXIT_OK, EXIT_STATEMENT
from tests.commercial.domain_fakes import SCHEMA_OBJECT, FakeDomainWarehouse
from tests.commercial.test_domain import (
    ARGV,
    DEFINITION,
    ENV,
    MEMBERS,
    MainCase,
    Run,
    schema_stmt,
    table_stmt,
)

TOKEN = "SENTINEL_TOKEN_9f3a"
HOST = "https://sentinel-host-9f3a.example.invalid"
OTHER = "someone.else@example.com"
# Token-shaped literals: Databricks personal access token prefix, bearer header.
CREDENTIAL_SHAPES = re.compile(r"dapi[0-9a-f]{8,}|Bearer\s+\S+", re.IGNORECASE)


class DefinitionCase(MainCase):
    """Runs main against a temp definition derived from the real one."""

    def run_definition(self, fake: FakeDomainWarehouse, **overrides: object) -> Run:
        raw = {**json.loads(DEFINITION.read_text(encoding="utf-8")), **overrides}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "definition.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            return self.run_main(fake, argv=[*ARGV[:2], "--definition", str(path)])


class NameInjectionTest(DefinitionCase):
    def test_tc24_payload_names_exit_1_with_zero_sql(self) -> None:
        for payload in (
            "Commercial'); DROP TABLE pharma.commercial.x; --",
            "Commercial' = 'x', 'owner' = 'y",
            "Commercial\\'",
        ):
            with self.subTest(payload=payload):
                fake = FakeDomainWarehouse(list(MEMBERS))
                run = self.run_definition(fake, name=payload)
                self.assertEqual(run.code, EXIT_CONFIG)
                self.assertFalse(run.connected)
                self.assertEqual(fake.sql, [])
                self.assertNotIn(payload, run.out + "\n".join(run.logs))

    def test_tc24_positive_control_yields_exact_clause(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        run = self.run_definition(fake, name="Commercial")
        self.assertEqual(run.code, EXIT_OK)
        self.assertEqual(fake.tag_statements(), [schema_stmt(), *(table_stmt(t) for t in MEMBERS)])

    def test_tc24_owner_and_description_payloads_never_reach_sql(self) -> None:
        payload = "x'); DROP TABLE pharma.commercial.x; --"
        fake = FakeDomainWarehouse(list(MEMBERS))
        run = self.run_definition(fake, owner=payload, description=payload)
        self.assertEqual(run.code, EXIT_OK)
        self.assertFalse([s for s in fake.sql if "DROP" in s])


class OverrideInjectionTest(MainCase):
    CATALOGS = ("pharma; DROP CATALOG pharma", "ph`arma", "a.b")
    SCHEMAS = ("commercial' OR '1'='1", "x--y")

    def test_tc25_flag_and_env_payloads_exit_1_with_zero_sql(self) -> None:
        cases = [("catalog", p) for p in self.CATALOGS] + [("schema", p) for p in self.SCHEMAS]
        for kind, payload in cases:
            with self.subTest(via="flag", kind=kind, payload=payload):
                fake = FakeDomainWarehouse(list(MEMBERS))
                run = self.run_main(fake, argv=[*ARGV, f"--{kind}={payload}"])
                self.assertEqual(run.code, EXIT_CONFIG)
                self.assertEqual(fake.sql, [])
            with self.subTest(via="env", kind=kind, payload=payload):
                fake = FakeDomainWarehouse(list(MEMBERS))
                run = self.run_main(fake, env={**ENV, f"CONTEXT_LAYER_{kind.upper()}": payload})
                self.assertEqual(run.code, EXIT_CONFIG)
                self.assertEqual(fake.sql, [])

    def test_tc25_positive_control_accepted(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS))
        run = self.run_main(fake, argv=[*ARGV, "--catalog=pharma", "--schema=commercial"])
        self.assertEqual(run.code, EXIT_OK)


class MemberInjectionTest(DefinitionCase):
    def test_tc26_tampered_member_exits_1_with_zero_sql(self) -> None:
        payload = "dim_x; DROP TABLE pharma.commercial.dim_y"
        fake = FakeDomainWarehouse(list(MEMBERS))
        run = self.run_definition(fake, member_tables=[*MEMBERS[:-1], payload])
        self.assertEqual(run.code, EXIT_CONFIG)
        self.assertFalse(run.connected)
        self.assertEqual(fake.sql, [])
        self.assertNotIn(payload, run.out)
        self.assertFalse([line for line in run.logs if "ALTER" in line])


class CredentialLeakTest(MainCase):
    """TC-27: sentinels in the environment and in error text never reach any output."""

    ENV = {**ENV, "DATABRICKS_TOKEN": TOKEN, "DATABRICKS_HOST": HOST}

    def scan(self, fake: FakeDomainWarehouse) -> tuple[int, str]:
        run = self.run_main(fake, env=self.ENV)
        text = run.out + "\n".join(run.logs)
        self.assertNotIn(TOKEN, text)
        self.assertNotIn(HOST, text)
        self.assertNotIn("sentinel-host", text)
        self.assertIsNone(CREDENTIAL_SHAPES.search(text))
        return run.code, text

    def test_tc27_success(self) -> None:
        self.assertEqual(self.scan(FakeDomainWarehouse(list(MEMBERS)))[0], EXIT_OK)

    def test_tc27_conflict_shows_value_but_no_credential(self) -> None:
        fake = FakeDomainWarehouse(list(MEMBERS), tags={(SCHEMA_OBJECT, "domain"): "Finance"})
        code, text = self.scan(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn("'Finance'", text)

    def test_tc27_denial(self) -> None:
        code, text = self.scan(FakeDomainWarehouse(list(MEMBERS), owner=OTHER))
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn("denied", text)

    def test_tc27_persistent_write_failure_logs_class_only(self) -> None:
        leak = RuntimeError(f"auth failed token={TOKEN} host={HOST}")
        fake = FakeDomainWarehouse(list(MEMBERS), fail={"ALTER TABLE": [leak] * 10})
        code, text = self.scan(fake)
        self.assertEqual(code, EXIT_STATEMENT)
        self.assertIn("error=RuntimeError", text)

    def test_tc27_preflight_and_readback_failures_log_class_only(self) -> None:
        for prefix in ("SELECT current_user", "SELECT tag_name"):
            with self.subTest(prefix=prefix):
                leak = RuntimeError(f"token={TOKEN} host={HOST}")
                fake = FakeDomainWarehouse(list(MEMBERS), fail={prefix: [leak] * 10})
                self.assertEqual(self.scan(fake)[0], EXIT_STATEMENT)


if __name__ == "__main__":
    unittest.main()
