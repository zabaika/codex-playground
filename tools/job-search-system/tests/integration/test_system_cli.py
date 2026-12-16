from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PLAYGROUND_ROOT = PROJECT_ROOT.parents[1]
MIGRATIONS = PROJECT_ROOT / "src/job_search/infrastructure/migrations"
for path in (PROJECT_ROOT / "src", PLAYGROUND_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from job_search.infrastructure.db.schema_version import apply_migrations  # noqa: E402


class SystemCliIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.config_path = self.root / "config" / "runtime.local.toml"
        self.workspace_path = self.root / "config" / "workspace.local.toml"
        self.db_path = self.root / "data" / "job_search.sqlite"
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            "\n".join(
                [
                    "[paths]",
                    f"db_path = '{self.root / 'data' / 'job_search.sqlite'}'",
                    f"artifact_root = '{self.root / 'data' / 'artifacts'}'",
                    f"sqlite_config_path = '{PLAYGROUND_ROOT / 'common' / 'config' / 'sqlite.toml'}'",
                    "",
                    "[runtime]",
                    "default_locale = 'en'",
                    "enable_ai_extraction = false",
                    "api_max_body_bytes = 1048576",
                    "api_allow_local_file_sources = false",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_system_version_and_doctor_run_outside_repo_root(self) -> None:
        version = self._json_stdout(self._run_system_cli("version"))
        self.assertEqual(version["package_version"], "0.1.0")
        self.assertEqual(version["api_contract_version"], "2026-06-05.1")
        self.assertEqual(version["schema_contract_version"], "2026-06-01.2")

        doctor = self._json_stdout(self._run_system_cli("doctor"))
        self.assertEqual(doctor["summary"]["fail"], 0)
        self.assertIn("database", {check["name"] for check in doctor["checks"]})
        self.assertEqual(doctor["schemas"]["schema_contract_version"], "2026-06-01.2")
        self.assertFalse(self.db_path.exists())

        observability = self._json_stdout(self._run_system_cli("observability"))
        self.assertEqual(observability["counts"], {})
        self.assertEqual(observability["recent_audit_events"], [])
        self.assertEqual(observability["recent_board_action_idempotency_keys"], [])

        strategy = self._json_stdout(self._run_system_cli("strategy-report"))
        self.assertEqual(strategy["summary"], {})
        self.assertEqual(strategy["resume_effectiveness"], [])

    def test_doctor_rejects_legacy_schema_without_applying_pending_migrations(self) -> None:
        legacy = self.root / "legacy-migrations"
        legacy.mkdir()
        files = sorted(MIGRATIONS.glob("*.sql"))
        for path in files[:11]:
            (legacy / path.name).write_text(path.read_text())
        self._initialize_database(legacy)
        before = self._migration_rows()

        result = self._run_system_cli("doctor", check=False)

        self.assertEqual(result.returncode, 1, result.stderr)
        check = self._schema_check(result)
        self.assertEqual(check["status"], "fail")
        for path in files[11:]:
            self.assertIn(path.stem, check["message"])
        self.assertEqual(self._migration_rows(), before)
        with closing(sqlite3.connect(self.db_path)) as conn:
            self.assertIsNone(conn.execute(
                "SELECT name FROM sqlite_master WHERE name = 'approval_records'"
            ).fetchone())

    def test_doctor_accepts_current_migration_catalog(self) -> None:
        self._initialize_database(MIGRATIONS)
        before = self._migration_rows()

        result = self._run_system_cli("doctor")

        self.assertEqual(self._schema_check(result)["status"], "ok")
        self.assertEqual(self._migration_rows(), before)

    def test_doctor_rejects_missing_migration_metadata_without_creating_it(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute("CREATE TABLE fixture_data(value TEXT)")
            conn.execute("INSERT INTO fixture_data VALUES ('preserve me')")
            conn.commit()

        result = self._run_system_cli("doctor", check=False)

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(self._schema_check(result)["status"], "fail")
        with closing(sqlite3.connect(self.db_path)) as conn:
            self.assertIsNone(conn.execute(
                "SELECT name FROM sqlite_master WHERE name = 'schema_migrations'"
            ).fetchone())
            self.assertEqual(conn.execute("SELECT value FROM fixture_data").fetchall(), [("preserve me",)])

    def test_doctor_rejects_unknown_applied_migration(self) -> None:
        self._initialize_database(MIGRATIONS)
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute(
                "INSERT INTO schema_migrations VALUES (?, ?)",
                ("9999_future_fixture", "2026-01-01"),
            )
            conn.commit()
        before = self._migration_rows()

        result = self._run_system_cli("doctor", check=False)

        self.assertEqual(result.returncode, 1, result.stderr)
        check = self._schema_check(result)
        self.assertEqual(check["status"], "fail")
        self.assertIn("9999_future_fixture", check["message"])
        self.assertEqual(self._migration_rows(), before)

    def _initialize_database(self, migrations_dir: Path) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as conn:
            apply_migrations(conn, migrations_dir)

    def _migration_rows(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            return conn.execute("SELECT * FROM schema_migrations ORDER BY version").fetchall()

    def _schema_check(self, result):
        return next(check for check in json.loads(result.stdout)["checks"] if check["name"] == "database_schema")

    def _run_system_cli(self, command: str, *, check: bool = True) -> subprocess.CompletedProcess[str]:
        env = {
            "PYTHONPATH": f"{PROJECT_ROOT / 'src'}:{PLAYGROUND_ROOT}",
        }
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "job_search.interfaces.cli.system_cli",
                "--config-path",
                str(self.config_path),
                "--workspace-path",
                str(self.workspace_path),
                command,
            ],
            cwd=self.root,
            env=env,
            check=check,
            capture_output=True,
            text=True,
        )

    def _json_stdout(self, result: subprocess.CompletedProcess[str]) -> dict[str, object]:
        return json.loads(result.stdout)


if __name__ == "__main__":
    unittest.main()
