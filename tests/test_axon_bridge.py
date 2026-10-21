from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.support.control_plane_db import isolate_control_plane_db

CONTROL_PLANE_ROOT = Path(__file__).resolve().parents[1] / "services" / "control-plane"
sys.path.insert(0, str(CONTROL_PLANE_ROOT))

from app.bridge import store  # noqa: E402
from app.persistence import run_store, run_store_sqlite, task_store  # noqa: E402
from tests.support.control_plane_app_loader import load_control_plane_app  # noqa: E402


class AxonBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        isolate_control_plane_db(self, run_store)
        self.env = patch.dict(
            os.environ,
            {
                "AXON_WATCH_BRIDGE_ENABLED": "1",
                "AXON_WATCH_BRIDGE_WORKSPACE_IDS": "workspace_axon_watch",
                "AXON_WATCH_AUTH_MODE": "local_token",
                "AXON_WATCH_OPERATOR_TOKEN": "bridge-test-token",
                "AXON_WATCH_REMOTELY_REACHABLE": "0",
            },
            clear=False,
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(load_control_plane_app())
        self.addCleanup(self.client.close)
        self.headers = {"Authorization": "Bearer bridge-test-token"}
        self.base = "/api/bridge/v1/workspaces/workspace_axon_watch"
        # Success-path tests must prove the same runtime and MCP evidence that
        # production dispatch now requires.  Tests for fail-closed readiness
        # intentionally override these patches below.
        self.runtime_evidence = patch(
            "app.bridge.projections.runtime_status_snapshot",
            return_value={
                "updated_at": "2099-01-01T00:00:00Z",
                "local": [
                    {
                        "id": "claude_local",
                        "family": "claude",
                        "available": True,
                        "ready": True,
                        "auth": {"message": "authenticated"},
                    },
                    {
                        "id": "codex_local",
                        "family": "codex",
                        "available": True,
                        "ready": True,
                        "auth": {"message": "authenticated"},
                    },
                ],
                "cloud": [],
            },
        )
        self.mcp_evidence = patch(
            "app.bridge.projections.mcp_tools_for_composer_mode",
            return_value={
                "items": [
                    {"id": "workspace_files.read"},
                    {"id": "runtime.status"},
                ]
            },
        )
        self.runtime_evidence.start()
        self.mcp_evidence.start()
        self.addCleanup(self.runtime_evidence.stop)
        self.addCleanup(self.mcp_evidence.stop)

    def _dispatch(self, **overrides):
        # A dispatch target must be an Axon-managed slot, not an incidental
        # presence record.  Bind the fixture slot explicitly for happy paths.
        self.client.post(
            self.base + "/participants",
            json={"provider": "claude"},
            headers=self.headers,
        )
        payload = {
            "body": "Ask Claude to inspect the bridge runtime.",
            "idempotency_key": "bridge-test-key-001",
            "target_class": "axon_managed_claude",
        }
        payload.update(overrides)
        return self.client.post(self.base + "/dispatch", json=payload, headers=self.headers)

    def test_bridge_requires_authentication_on_reads_and_mutations(self) -> None:
        self.assertEqual(401, self.client.get(self.base).status_code)
        self.assertEqual(
            401,
            self.client.get("/api/bridge/v1/workspaces/workspace_dashpro").status_code,
        )
        self.assertEqual(401, self.client.get(self.base + "/health").status_code)
        self.assertEqual(
            401,
            self.client.get(self.base + "/deliveries/bridge_message_missing").status_code,
        )
        self.assertEqual(
            401,
            self.client.post(
                self.base + "/dispatch",
                json={"body": "hello", "idempotency_key": "bridge-anon-001"},
            ).status_code,
        )

    def test_anonymous_cannot_probe_which_workspace_is_bound(self) -> None:
        own = self.client.get(self.base)
        other = self.client.get("/api/bridge/v1/workspaces/workspace_dashpro")
        self.assertEqual(401, own.status_code)
        self.assertEqual(own.status_code, other.status_code)

    def test_whitespace_body_is_rejected_without_persistence(self) -> None:
        with patch("app.bridge.service.generate_lane_b_result") as runtime:
            response = self._dispatch(body="   \n\t")
        self.assertEqual(422, response.status_code)
        runtime.assert_not_called()
        snapshot = self.client.get(self.base, headers=self.headers)
        self.assertEqual([], snapshot.json()["deliveries"])

    def test_whitespace_idempotency_key_is_rejected_without_persistence(self) -> None:
        with patch("app.bridge.service.generate_lane_b_result") as runtime:
            response = self._dispatch(idempotency_key="        ")
        self.assertEqual(422, response.status_code)
        runtime.assert_not_called()
        snapshot = self.client.get(self.base, headers=self.headers)
        self.assertEqual([], snapshot.json()["deliveries"])

    def test_loopback_compatibility_bypass_does_not_authorize_bridge(self) -> None:
        with patch.dict(
            os.environ,
            {
                "AXON_WATCH_AUTH_MODE": "off",
                "AXON_WATCH_AUTH_ALLOW_LOOPBACK": "1",
                "AXON_WATCH_OPERATOR_TOKEN": "",
            },
        ):
            response = self.client.get(self.base)
        self.assertEqual(401, response.status_code)

    def test_disabled_remote_and_unbound_workspaces_are_denied(self) -> None:
        with patch.dict(os.environ, {"AXON_WATCH_BRIDGE_ENABLED": "0"}):
            self.assertEqual(503, self.client.get(self.base, headers=self.headers).status_code)
        with patch.dict(os.environ, {"AXON_WATCH_REMOTELY_REACHABLE": "1"}):
            self.assertEqual(503, self.client.get(self.base, headers=self.headers).status_code)
        other = "/api/bridge/v1/workspaces/workspace_dashpro"
        self.assertEqual(404, self.client.get(other, headers=self.headers).status_code)

    def test_dispatch_rejects_forged_target_class(self) -> None:
        response = self._dispatch(target_class="existing_ide_claude")
        self.assertEqual(422, response.status_code)

    def test_idempotency_reuses_one_offer_and_conflicts_on_changed_request(self) -> None:
        result = {"dispatched": False, "reason": "runtime_unavailable"}
        with patch("app.bridge.service.generate_lane_b_result", return_value=result):
            first = self._dispatch()
            second = self._dispatch()
            conflict = self._dispatch(body="A different request")
        self.assertEqual(200, first.status_code)
        self.assertEqual(200, second.status_code)
        self.assertEqual(first.json()["message_id"], second.json()["message_id"])
        self.assertEqual(1, second.json()["attempt_count"])
        self.assertEqual(409, conflict.status_code)

    def test_response_is_responded_without_agent_acknowledgement(self) -> None:
        result = {
            "dispatched": True,
            "runtime_id": "claude_local",
            "runtime_label": "Claude local",
            "content": "The bridge runtime is available.",
        }
        with patch("app.bridge.service.generate_lane_b_result", return_value=result):
            response = self._dispatch()
        self.assertEqual(200, response.status_code)
        payload = response.json()
        self.assertEqual("responded", payload["status"])
        self.assertEqual("The bridge runtime is available.", payload["response_content"])
        snapshot = self.client.get(self.base, headers=self.headers)
        self.assertEqual(200, snapshot.status_code)
        event_types = {event["event_type"] for event in snapshot.json()["events"]}
        self.assertIn("agent_responded", event_types)
        self.assertNotIn("agent_acknowledged", event_types)

        delivery = self.client.get(
            self.base + "/deliveries/" + payload["message_id"], headers=self.headers
        )
        self.assertEqual(200, delivery.status_code)
        self.assertEqual("responded", delivery.json()["status"])

    def test_runtime_exception_becomes_acknowledgement_unknown(self) -> None:
        with patch(
            "app.bridge.service.generate_lane_b_result",
            side_effect=RuntimeError("provider stopped"),
        ):
            response = self._dispatch()
        self.assertEqual(200, response.status_code)
        self.assertEqual("acknowledgement_unknown", response.json()["status"])
        self.assertEqual("runtime_exception_after_offer", response.json()["error_class"])

    def test_cross_workspace_task_link_is_rejected_without_a_bridge_row(self) -> None:
        task = task_store.create_task(
            workspace_id="workspace_dashpro", goal="private task from another workspace"
        )
        response = self._dispatch(task_id=task["task_id"])
        self.assertEqual(404, response.status_code)
        snapshot = self.client.get(self.base, headers=self.headers).json()
        self.assertEqual([], snapshot["deliveries"])
        self.assertEqual([], snapshot["tasks"])

    def test_snapshot_reads_only_its_workspace_tasks(self) -> None:
        own = task_store.create_task(
            workspace_id="workspace_axon_watch", goal="Review Bridge receipts"
        )
        task_store.create_task(
            workspace_id="workspace_dashpro", goal="Private DashPro task"
        )
        response = self.client.get(self.base, headers=self.headers)
        self.assertEqual(200, response.status_code)
        tasks = response.json()["tasks"]
        self.assertEqual([own["task_id"]], [task["task_id"] for task in tasks])
        self.assertEqual("Review Bridge receipts", tasks[0]["goal"])

    def test_delivery_claim_is_single_winner(self) -> None:
        queued = store.queue_claude_delivery(
            workspace_id="workspace_axon_watch",
            body="claim this once",
            idempotency_key="claim-test-key-001",
            actor="operator",
        )
        delivery_id = str(queued["delivery_id"])
        self.assertTrue(store.claim_delivery(workspace_id="workspace_axon_watch", delivery_id=delivery_id))
        self.assertFalse(store.claim_delivery(workspace_id="workspace_axon_watch", delivery_id=delivery_id))

    def test_expired_offer_becomes_unknown_and_updates_agent_event(self) -> None:
        queued = store.queue_claude_delivery(
            workspace_id="workspace_axon_watch",
            body="expire this offer",
            idempotency_key="expired-offer-key-001",
            actor="operator",
        )
        delivery_id = str(queued["delivery_id"])
        self.assertTrue(store.claim_delivery(workspace_id="workspace_axon_watch", delivery_id=delivery_id))
        connection = run_store_sqlite.connect(os.environ["AXON_WATCH_CONTROL_PLANE_DB"])
        try:
            connection.execute(
                "UPDATE bridge_deliveries SET lease_expires_at = '2000-01-01T00:00:00Z' WHERE delivery_id = ?",
                (delivery_id,),
            )
            connection.commit()
        finally:
            connection.close()
        snapshot = store.workspace_snapshot("workspace_axon_watch")
        delivery = next(item for item in snapshot["deliveries"] if item["delivery_id"] == delivery_id)
        self.assertEqual("acknowledgement_unknown", delivery["status"])
        agent = next(item for item in snapshot["connections"] if item["agent_instance_id"] == queued["agent_instance_id"])
        self.assertEqual("acknowledgement_unknown", agent["state"])
        self.assertIn("delivery_acknowledgement_unknown", {event["event_type"] for event in snapshot["events"]})

    def test_snapshot_survives_new_client_and_workspace_scope_is_preserved(self) -> None:
        result = {"dispatched": False, "reason": "runtime_unavailable"}
        with patch("app.bridge.service.generate_lane_b_result", return_value=result):
            created = self._dispatch().json()
        restarted = TestClient(load_control_plane_app())
        self.addCleanup(restarted.close)
        snapshot = restarted.get(self.base, headers=self.headers)
        self.assertEqual(200, snapshot.status_code)
        self.assertEqual("workspace_axon_watch", snapshot.json()["workspace_id"])
        self.assertEqual(created["message_id"], snapshot.json()["deliveries"][0]["message_id"])
        self.assertEqual(404, restarted.get("/api/bridge/v1/workspaces/workspace_dashpro", headers=self.headers).status_code)


if __name__ == "__main__":
    unittest.main()
