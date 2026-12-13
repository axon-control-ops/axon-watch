"""Sensitive GET routes require identity when token mode is on."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CONTROL_PLANE_ROOT = Path(__file__).resolve().parents[1] / "services" / "control-plane"
sys.path.insert(0, str(CONTROL_PLANE_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from tests.support.control_plane_app_loader import (  # noqa: E402
    load_control_plane_app,
    prepare_control_plane_imports,
)
from tests.support.watch_app_loader import load_watch_app, restore_app_modules  # noqa: E402
from tests.support.watch_db import isolate_watch_db  # noqa: E402


class VaultSensitiveGetTests(unittest.TestCase):
    def setUp(self) -> None:
        prepare_control_plane_imports()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._env = patch.dict(
            os.environ,
            {
                "AXON_WATCH_CONTROL_PLANE_DB": str(Path(self._tmpdir.name) / "cp.sqlite3"),
                "AXON_WATCH_WORKER_SCHEDULER": "0",
                "AXON_WATCH_AUTH_MODE": "local_token",
                "AXON_WATCH_OPERATOR_TOKEN": "gate2-secret-token",
                "AXON_WATCH_AUTH_ALLOW_LOOPBACK": "0",
                "AXON_WATCH_STATE_DIR": self._tmpdir.name,
            },
            clear=False,
        )
        self._env.start()
        self.addCleanup(self._env.stop)
        self.app = load_control_plane_app()
        self.client = TestClient(self.app)

    def test_anonymous_vault_secrets_denied(self) -> None:
        response = self.client.get("/api/vault/secrets")
        self.assertEqual(401, response.status_code)
        self.assertTrue(response.json().get("auth_required"))

    def test_anonymous_vault_export_csv_denied(self) -> None:
        response = self.client.get("/api/vault/export/csv")
        self.assertEqual(401, response.status_code)

    def test_bearer_token_passes_operator_identity_gate(self) -> None:
        # Keep this test at the control-plane boundary. Calling the live Watch
        # service would conflate its internal-service token with the operator
        # bearer token this test is meant to verify.
        with patch("app.routes.vault_http.list_vault_secrets", return_value=[]):
            response = self.client.get(
                "/api/vault/secrets",
                headers={"Authorization": "Bearer gate2-secret-token"},
            )
        self.assertEqual(200, response.status_code)
        self.assertEqual([], response.json())


class WatchConfidentialGetTests(unittest.TestCase):
    def setUp(self) -> None:
        isolate_watch_db(self)
        self._env = patch.dict(
            os.environ,
            {"AXON_WATCH_INTERNAL_SERVICE_TOKEN": "watch-internal-secret"},
            clear=False,
        )
        self._env.start()
        self.addCleanup(self._env.stop)
        watch_app, self._watch_modules = load_watch_app()
        self.client = TestClient(watch_app)
        self.addCleanup(self.client.close)

    def tearDown(self) -> None:
        restore_app_modules(self._watch_modules)

    def test_anonymous_vault_secrets_denied(self) -> None:
        response = self.client.get("/internal/watch/vault/secrets")
        self.assertEqual(401, response.status_code)
        self.assertTrue(response.json().get("auth_required"))

    def test_token_allows_confidential_get_past_identity_gate(self) -> None:
        response = self.client.get(
            "/internal/watch/vault/secrets",
            headers={"X-Axon-Internal-Token": "watch-internal-secret"},
        )
        self.assertNotEqual(401, response.status_code)

    def test_anonymous_monitor_history_is_denied_even_on_loopback(self) -> None:
        response = self.client.get(
            "/internal/watch/monitors/history",
            params={"workspace_id": "workspace_dashpro"},
        )
        self.assertEqual(401, response.status_code)
        self.assertTrue(response.json().get("auth_required"))

    def test_monitor_history_requires_configured_token_on_loopback(self) -> None:
        with patch.dict(os.environ, {"AXON_WATCH_INTERNAL_SERVICE_TOKEN": ""}, clear=False):
            response = self.client.get(
                "/internal/watch/monitors/history",
                params={"workspace_id": "workspace_dashpro"},
            )
        self.assertEqual(503, response.status_code)
        self.assertTrue(response.json().get("auth_required"))

    def test_token_allows_bounded_monitor_history_without_raw_record_json(self) -> None:
        from app.monitors import snapshot_store

        configured_slices = [
            {
                "enabled": True,
                "workspace_id": "workspace_dashpro",
                "checks": [{"id": "dashpro_sentry_recent_issues"}],
            }
        ]
        with patch.object(snapshot_store, "load_monitor_slices", return_value=configured_slices):
            self.assertEqual(
                snapshot_store.record_background_snapshots(
                    [{"check_id": "dashpro_sentry_recent_issues", "status": "critical"}]
                ),
                1,
            )
            response = self.client.get(
                "/internal/watch/monitors/history",
                params={
                    "workspace_id": "workspace_dashpro",
                    "monitor_id": "dashpro_sentry_recent_issues",
                    "limit": 1,
                },
                headers={"X-Axon-Internal-Token": "watch-internal-secret"},
            )

        self.assertEqual(200, response.status_code)
        payload = response.json()
        self.assertEqual("workspace_dashpro", payload["workspace_id"])
        self.assertEqual(1, payload["count"])
        self.assertNotIn("record_json", payload)
        self.assertNotIn("record_json", payload["items"][0])

    def test_token_unknown_monitor_history_workspace_is_not_found(self) -> None:
        response = self.client.get(
            "/internal/watch/monitors/history",
            params={"workspace_id": "workspace_not_configured"},
            headers={"X-Axon-Internal-Token": "watch-internal-secret"},
        )
        self.assertEqual(404, response.status_code)

    def test_health_remains_public(self) -> None:
        response = self.client.get("/internal/watch/health")
        self.assertEqual(200, response.status_code)


if __name__ == "__main__":
    unittest.main()
