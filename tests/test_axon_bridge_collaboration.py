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

from app.persistence import run_store  # noqa: E402
from tests.support.control_plane_app_loader import load_control_plane_app  # noqa: E402


class AxonBridgeCollaborationTests(unittest.TestCase):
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
        # Keep successful collaboration tests explicit about the provider
        # proof required by the assignment guard.  Fail-closed cases use
        # targeted overrides in the operations suite.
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

    def _bind(self, provider: str):
        return self.client.post(
            self.base + "/participants",
            json={"provider": provider},
            headers=self.headers,
        )

    def test_participants_require_authentication(self) -> None:
        self.assertEqual(
            401,
            self.client.post(self.base + "/participants", json={"provider": "claude"}).status_code,
        )
        self.assertEqual(
            401,
            self.client.post(
                self.base + "/messages",
                json={
                    "from_agent_instance_id": "bridge_agent_missing1",
                    "to_agent_instance_id": "bridge_agent_missing2",
                    "body": "hello",
                    "idempotency_key": "bridge-anon-msg-001",
                },
            ).status_code,
        )

    def test_join_claude_and_codex_slots(self) -> None:
        claude = self._bind("claude")
        codex = self._bind("codex")
        self.assertEqual(200, claude.status_code)
        self.assertEqual(200, codex.status_code)
        self.assertEqual("bound", claude.json()["state"])
        self.assertEqual("codex", codex.json()["provider"])
        again = self._bind("claude")
        self.assertEqual(claude.json()["agent_instance_id"], again.json()["agent_instance_id"])
        snapshot = self.client.get(self.base, headers=self.headers)
        self.assertEqual(200, snapshot.status_code)
        providers = {item["provider"] for item in snapshot.json()["participants"]}
        self.assertEqual({"claude", "codex"}, providers)
        self.assertEqual("unconnected", snapshot.json()["ide_claude"]["state"])
        self.assertEqual("codex_runtime_only", snapshot.json()["chatgpt_class"]["state"])
        self.assertFalse(snapshot.json()["commit_gate"]["can_commit"])
        self.assertFalse(snapshot.json()["commit_gate"]["commit_now"])
        self.assertIn("bridge_does_not_commit", snapshot.json()["commit_gate"]["reasons"])

    def test_rejects_unknown_provider_and_chatgpt_gui(self) -> None:
        self.assertEqual(422, self._bind("chatgpt").status_code)
        self.assertEqual(422, self._bind("cursor").status_code)

    def test_claude_can_ask_codex_through_axon_bus(self) -> None:
        claude_id = self._bind("claude").json()["agent_instance_id"]
        codex_id = self._bind("codex").json()["agent_instance_id"]
        result = {
            "dispatched": True,
            "runtime_id": "codex_local",
            "runtime_label": "Codex local",
            "content": "Codex received the Axon handoff about store.py.",
        }
        with patch("app.bridge.service.generate_lane_b_result", return_value=result) as runtime:
            response = self.client.post(
                self.base + "/messages",
                json={
                    "from_agent_instance_id": claude_id,
                    "to_agent_instance_id": codex_id,
                    "body": "Please inspect the Bridge store receipts.",
                    "idempotency_key": "bridge-talk-001",
                    "about_path": "services/control-plane/app/bridge/store.py",
                },
                headers=self.headers,
            )
        self.assertEqual(200, response.status_code)
        payload = response.json()
        self.assertEqual("responded", payload["status"])
        self.assertEqual("codex", payload["provider"])
        self.assertEqual("claude", payload["sender_provider"])
        self.assertNotEqual("agent_acknowledged", payload["status"])
        runtime.assert_called_once()
        kwargs = runtime.call_args.kwargs
        self.assertEqual("codex_local", kwargs["runtime_target"])
        self.assertEqual("consultative", kwargs["execution_access"])
        self.assertFalse(kwargs["allow_git_dispatch"])
        self.assertIn("Do not use Claude ListAgents", kwargs["user_prompt"])
        snapshot = self.client.get(self.base, headers=self.headers).json()
        event_types = {event["event_type"] for event in snapshot["events"]}
        self.assertIn("agent_responded", event_types)
        self.assertNotIn("agent_acknowledged", event_types)
        self.assertEqual(
            "services/control-plane/app/bridge/store.py",
            snapshot["path_touches"][0]["path"],
        )
        self.assertEqual("claude", snapshot["path_touches"][0]["provider"])
        self.assertEqual("discussed", snapshot["path_touches"][0]["kind"])
        self.assertEqual("bound", snapshot["participants"][0]["state"])

    def test_unknown_agent_is_not_found_without_other_workspace_leak(self) -> None:
        claude_id = self._bind("claude").json()["agent_instance_id"]
        response = self.client.post(
            self.base + "/messages",
            json={
                "from_agent_instance_id": claude_id,
                "to_agent_instance_id": "bridge_agent_missing_target",
                "body": "should not leave the workspace",
                "idempotency_key": "bridge-missing-001",
            },
            headers=self.headers,
        )
        self.assertEqual(404, response.status_code)
        other = self.client.get(
            "/api/bridge/v1/workspaces/workspace_dashpro", headers=self.headers
        )
        self.assertEqual(404, other.status_code)

    def test_parent_path_is_rejected(self) -> None:
        claude_id = self._bind("claude").json()["agent_instance_id"]
        codex_id = self._bind("codex").json()["agent_instance_id"]
        response = self.client.post(
            self.base + "/messages",
            json={
                "from_agent_instance_id": claude_id,
                "to_agent_instance_id": codex_id,
                "body": "escape",
                "idempotency_key": "bridge-path-001",
                "about_path": "../secrets/env",
            },
            headers=self.headers,
        )
        self.assertEqual(422, response.status_code)

    def test_consultative_message_does_not_commit(self) -> None:
        claude_id = self._bind("claude").json()["agent_instance_id"]
        codex_id = self._bind("codex").json()["agent_instance_id"]
        result = {
            "dispatched": True,
            "runtime_id": "codex_local",
            "runtime_label": "Codex local",
            "content": "no commit",
        }
        with patch("app.bridge.service.generate_lane_b_result", return_value=result):
            with patch("app.chat.workspace_git.git_commit") as commit:
                response = self.client.post(
                    self.base + "/messages",
                    json={
                        "from_agent_instance_id": claude_id,
                        "to_agent_instance_id": codex_id,
                        "body": "Please commit this",
                        "idempotency_key": "bridge-nocommit-001",
                    },
                    headers=self.headers,
                )
        self.assertEqual(200, response.status_code)
        commit.assert_not_called()
        snapshot = self.client.get(self.base, headers=self.headers).json()
        self.assertFalse(snapshot["commit_gate"]["can_commit"])


if __name__ == "__main__":
    unittest.main()
