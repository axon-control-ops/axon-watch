"""Sol spec phase 1: schema-versioning migration runner, empty/baseline/provisional DBs."""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
WATCH_ROOT = str(ROOT / "services" / "axon-watch")


def _isolate(service_root: str) -> dict[str, object]:
    saved = {n: m for n, m in sys.modules.items() if n == "app" or n.startswith("app.")}
    for name in saved:
        del sys.modules[name]
    while service_root in sys.path:
        sys.path.remove(service_root)
    sys.path.insert(0, service_root)
    return saved


def _restore(service_root: str, saved: dict[str, object]) -> None:
    for name in [n for n in sys.modules if n == "app" or n.startswith("app.")]:
        del sys.modules[name]
    while service_root in sys.path:
        sys.path.remove(service_root)
    sys.modules.update(saved)


class SchemaMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = _isolate(WATCH_ROOT)
        from app.persistence import migrations, watch_store_sqlite

        self.migrations, self.watch_store_sqlite = migrations, watch_store_sqlite
        self._dir = tempfile.TemporaryDirectory()
        self._db_path = str(Path(self._dir.name) / "w.sqlite3")
        self._env = patch.dict(os.environ, {"AXON_WATCH_WATCH_SERVICE_DB": self._db_path})
        self._env.start()

    def tearDown(self) -> None:
        _restore(WATCH_ROOT, self._saved)
        self._env.stop()
        self._dir.cleanup()

    def test_migration_runs_on_empty_database(self) -> None:
        with closing(self.watch_store_sqlite.connect(self._db_path)) as connection:
            tables = {
                row["name"]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            self.assertTrue(
                {
                    "watch_monitor_state",
                    "watch_monitor_snapshots",
                    "watch_signals",
                    "watch_alert_outbox",
                    "watch_delivery_attempts",
                }.issubset(tables)
            )
            self.assertIn("workspace_monitor_snapshots", tables)
            self.assertIn("schema_migrations", tables)
            self.assertEqual(self.migrations.applied_versions(connection), {1, 2})

            migration_rows = connection.execute(
                "SELECT version, description FROM schema_migrations ORDER BY version"
            ).fetchall()
            self.assertEqual([row["version"] for row in migration_rows], [1, 2])
            self.assertEqual(
                migration_rows[0]["description"],
                "add workspace-scoped monitor snapshot table",
            )
            self.assertEqual(
                migration_rows[1]["description"],
                "add scoped monitor shadow-state and incident tables",
            )

    def test_migration_rerun_is_idempotent(self) -> None:
        with closing(self.watch_store_sqlite.connect(self._db_path)) as connection:
            first_run = self.migrations.apply_migrations(connection)
            second_run = self.migrations.apply_migrations(connection)
            self.assertEqual(first_run, [])  # connect() already applied it once
            self.assertEqual(second_run, [])
            rows = connection.execute("SELECT COUNT(*) AS n FROM schema_migrations").fetchone()
            self.assertEqual(rows["n"], 2)
            self.assertEqual(self.migrations.applied_versions(connection), {1, 2})

    def test_migration_on_baseline_populated_database(self) -> None:
        with closing(self.watch_store_sqlite.connect(self._db_path)) as connection:
            connection.execute(
                "INSERT INTO watch_events (event_id, sequence, occurred_at, record_json)"
                " VALUES ('e1', 1, '2026-12-02T00:00:00Z', '{}')"
            )
            connection.commit()

        with closing(self.watch_store_sqlite.connect(self._db_path)) as reconnected:
            self.assertEqual(
                reconnected.execute("SELECT COUNT(*) AS n FROM watch_events").fetchone()["n"], 1
            )
            self.assertEqual(self.migrations.applied_versions(reconnected), {1, 2})

    def test_migration_on_provisional_schema_database_preserves_legacy_table(self) -> None:
        with closing(sqlite3.connect(self._db_path)) as raw:
            raw.executescript(
                """
                CREATE TABLE monitor_snapshots (
                    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    check_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    record_json TEXT NOT NULL
                );
                INSERT INTO monitor_snapshots (check_id, status, observed_at, record_json)
                VALUES ('dashpro_sentry_recent_issues', 'ok', '2026-12-01T00:00:00Z', '{}');
                """
            )
            raw.commit()

        with closing(self.watch_store_sqlite.connect(self._db_path)) as connection:
            legacy_rows = connection.execute("SELECT COUNT(*) AS n FROM monitor_snapshots").fetchone()
            self.assertEqual(legacy_rows["n"], 1, "pre-existing provisional rows must not be touched")
            new_rows = connection.execute(
                "SELECT COUNT(*) AS n FROM workspace_monitor_snapshots"
            ).fetchone()
            self.assertEqual(new_rows["n"], 0, "new table starts empty; no assumed workspace backfill")
            self.assertEqual(self.migrations.applied_versions(connection), {1, 2})
            for table_name in (
                "watch_monitor_state",
                "watch_monitor_snapshots",
                "watch_signals",
                "watch_alert_outbox",
                "watch_delivery_attempts",
            ):
                self.assertEqual(
                    connection.execute(f"SELECT COUNT(*) AS n FROM {table_name}").fetchone()["n"],
                    0,
                    f"{table_name} must start empty; no legacy backfill is permitted",
                )

    def test_count_unscoped_legacy_snapshots_is_read_only_and_accurate(self) -> None:
        from app.monitors import snapshot_store

        with closing(self.watch_store_sqlite.connect(self._db_path)) as connection:
            connection.execute(
                "INSERT INTO monitor_snapshots (check_id, status, observed_at, record_json)"
                " VALUES ('dashpro_sentry_recent_issues', 'ok', '2026-12-01T00:00:00Z', '{}')"
            )
            connection.execute(
                "INSERT INTO monitor_snapshots (check_id, status, observed_at, record_json)"
                " VALUES ('dashpro_sentry_recent_issues', 'critical', '2026-12-02T00:00:00Z', '{}')"
            )
            connection.execute(
                "INSERT INTO monitor_snapshots (check_id, status, observed_at, record_json)"
                " VALUES ('axon_x_public_origin_health', 'ok', '2026-12-02T00:00:00Z', '{}')"
            )
            connection.commit()

        counts = snapshot_store.count_unscoped_legacy_snapshots()
        self.assertEqual(counts["dashpro_sentry_recent_issues"], 2)
        self.assertEqual(counts["axon_x_public_origin_health"], 1)

        with closing(self.watch_store_sqlite.connect(self._db_path)) as connection:
            unchanged = connection.execute("SELECT COUNT(*) AS n FROM monitor_snapshots").fetchone()
            self.assertEqual(unchanged["n"], 3, "counting must not mutate or delete legacy rows")


if __name__ == "__main__":
    unittest.main()
