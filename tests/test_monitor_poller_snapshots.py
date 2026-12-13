"""Monitor poller, snapshot history, and the watch->control-plane `items` contract."""

from __future__ import annotations

import os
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
    for root in (WATCH_ROOT,):
        while root in sys.path:
            sys.path.remove(root)
    sys.path.insert(0, service_root)
    return saved


def _restore(service_root: str, saved: dict[str, object]) -> None:
    for name in [n for n in sys.modules if n == "app" or n.startswith("app.")]:
        del sys.modules[name]
    while service_root in sys.path:
        sys.path.remove(service_root)
    sys.modules.update(saved)


class MonitorSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = _isolate(WATCH_ROOT)
        from app.monitors import poller, snapshot_store

        self.poller, self.snapshot_store = poller, snapshot_store
        self._dir = tempfile.TemporaryDirectory()
        self._env = patch.dict(
            os.environ, {"AXON_WATCH_WATCH_SERVICE_DB": str(Path(self._dir.name) / "w.sqlite3")}
        )
        self._env.start()

    def tearDown(self) -> None:
        _restore(WATCH_ROOT, self._saved)
        self._env.stop()
        self._dir.cleanup()

    def test_snapshots_track_last_healthy_and_flaps(self) -> None:
        for status in ("ok", "critical", "ok", "critical"):
            self.snapshot_store.record_snapshots([{"check_id": "site", "status": status}])
        (summary,) = self.snapshot_store.summarize_checks()
        self.assertEqual(summary["status"], "critical")
        self.assertEqual(summary["flap_count"], 3)
        self.assertIsNotNone(summary["last_healthy_at"])

    def test_history_is_trimmed_per_check(self) -> None:
        with patch.object(self.snapshot_store, "MAX_SNAPSHOTS_PER_CHECK", 3):
            for _ in range(6):
                self.snapshot_store.record_snapshots([{"check_id": "a", "status": "ok"}])
        (summary,) = self.snapshot_store.summarize_checks(window=50)
        self.assertEqual(summary["samples"], 3)

    def test_poll_once_persists_probe_records(self) -> None:
        configured_slices = [
            {
                "enabled": True,
                "workspace_id": "workspace_alpha",
                "checks": [{"id": "x"}],
            }
        ]
        with patch(
            "app.monitors.dashpro_monitor.refresh_monitor_records",
            return_value=[
                {
                    "check_id": "x",
                    "status": "warning",
                    "workspace_id": "forged_workspace",
                    "record_json": "sensitive provider payload",
                }
            ],
        ), patch.object(
            self.snapshot_store, "load_monitor_slices", return_value=configured_slices
        ):
            self.assertEqual(self.poller.poll_once(), 1)

        from app.persistence import watch_store_sqlite

        with closing(
            watch_store_sqlite.connect(os.environ["AXON_WATCH_WATCH_SERVICE_DB"])
        ) as connection:
            row = connection.execute(
                "SELECT workspace_id, check_id, status, record_json "
                "FROM workspace_monitor_snapshots"
            ).fetchone()
        self.assertEqual(row["workspace_id"], "workspace_alpha")
        self.assertEqual(row["check_id"], "x")
        self.assertEqual(row["status"], "warning")
        self.assertNotIn("forged_workspace", row["record_json"])
        self.assertNotIn("sensitive provider payload", row["record_json"])

    def test_poll_once_does_not_run_delivery_pass_for_unhealthy_records(self) -> None:
        configured_slices = [
            {
                "enabled": True,
                "workspace_id": "workspace_alpha",
                "checks": [{"id": "x"}],
            }
        ]
        records = [{"check_id": "x", "status": "critical", "service": "Site", "detail": "down"}]
        with patch("app.monitors.dashpro_monitor.refresh_monitor_records", return_value=records), patch.object(
            self.snapshot_store, "load_monitor_slices", return_value=configured_slices
        ), patch("app.delivery.service.enrich_inbox_with_delivery") as deliver:
            self.assertEqual(self.poller.poll_once(), 1)
        deliver.assert_not_called()

    def test_background_snapshots_derive_workspace_and_skip_unknown_checks(self) -> None:
        configured_slices = [
            {
                "enabled": True,
                "workspace_id": "workspace_alpha",
                "checks": [{"id": "known"}],
            }
        ]
        records = [
            {
                "check_id": "known",
                "status": "ok",
                "workspace_id": "forged_workspace",
            },
            {"check_id": "known", "status": "not-a-canonical-status"},
            {"check_id": "unknown", "status": "critical", "workspace_id": "workspace_alpha"},
        ]
        with patch.object(
            self.snapshot_store, "load_monitor_slices", return_value=configured_slices
        ):
            self.assertEqual(self.snapshot_store.record_background_snapshots(records), 2)

        from app.persistence import watch_store_sqlite

        with closing(
            watch_store_sqlite.connect(os.environ["AXON_WATCH_WATCH_SERVICE_DB"])
        ) as connection:
            rows = connection.execute(
                "SELECT workspace_id, check_id, status, record_json "
                "FROM workspace_monitor_snapshots ORDER BY snapshot_id"
            ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["workspace_id"], "workspace_alpha")
        self.assertEqual(rows[0]["check_id"], "known")
        self.assertEqual(rows[0]["status"], "ok")
        self.assertNotIn("forged_workspace", rows[0]["record_json"])
        self.assertEqual(rows[1]["status"], "unavailable")

    def test_history_is_bounded_and_excludes_raw_record_json(self) -> None:
        configured_slices = [
            {
                "enabled": True,
                "workspace_id": "workspace_alpha",
                "checks": [{"id": "known"}],
            }
        ]
        records = [
            {"check_id": "known", "status": status, "detail": f"secret-{status}"}
            for status in ("ok", "warning", "critical")
        ]
        with patch.object(
            self.snapshot_store, "load_monitor_slices", return_value=configured_slices
        ):
            self.assertEqual(self.snapshot_store.record_background_snapshots(records), 3)
            history = self.snapshot_store.list_history(
                workspace_id="workspace_alpha", monitor_id="known", limit=1
            )

        self.assertEqual(history["workspace_id"], "workspace_alpha")
        self.assertEqual(history["count"], 1)
        self.assertTrue(history["has_more"])
        self.assertIsNotNone(history["next_before_snapshot_id"])
        self.assertNotIn("record_json", history["items"][0])
        self.assertNotIn("secret-", str(history["items"][0]))

    def test_backoff_and_jitter(self) -> None:
        self.assertEqual(self.poller.next_delay(60, 0, lambda: 0.0), 60)
        self.assertEqual(self.poller.next_delay(60, 2, lambda: 0.0), 240)
        self.assertEqual(self.poller.next_delay(60, 9, lambda: 0.0), 480)
        self.assertAlmostEqual(self.poller.next_delay(60, 0, lambda: 1.0), 66)


if __name__ == "__main__":
    unittest.main()
