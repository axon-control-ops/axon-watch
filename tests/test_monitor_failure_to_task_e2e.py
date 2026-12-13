"""End to end: a failing monitor probe becomes a Watch signal, then a Lead task.

Watch and the control plane are separate services that both use an `app`
package, so the Watch half runs in a subprocess. Its JSON output is exactly
what the control plane would fetch over HTTP from /internal/watch/monitors.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.support.control_plane_db import isolate_control_plane_db

ROOT = Path(__file__).resolve().parents[1]
WATCH_ROOT = ROOT / "services" / "axon-watch"
CONTROL_PLANE_ROOT = ROOT / "services" / "control-plane"
sys.path.insert(0, str(CONTROL_PLANE_ROOT))

from app.persistence import autonomous_attention_store, run_store, task_store  # noqa: E402
from app.workspace_agents.lead_team_checkin import (  # noqa: E402
    ASSIGN_GOAL_PREFIX,
    run_lead_team_checkin,
)

WORKSPACE = "workspace_dashpro"

_WATCH_SNIPPET = """
import json
from unittest.mock import patch
failing = [
    {"check_id": "dashpro_supabase_gateway", "check_type": "http_health",
     "service": "Supabase gateway", "status": "critical",
     "detail": "HTTP 503 from the Supabase gateway"},
    {"check_id": "dashpro_web_app", "check_type": "http_health",
     "service": "Vercel web app", "status": "ok", "detail": "HTTP 200"},
]
with patch("app.monitors.monitor_snapshot.probe_monitor_records", return_value=failing):
    from app.monitors.monitor_snapshot import build_monitors_response
    print(json.dumps(build_monitors_response()))
"""


def _watch_monitors_payload() -> dict:
    out = subprocess.run(
        [sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(WATCH_ROOT)!r})\n{_WATCH_SNIPPET}"],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


class MonitorFailureToTaskTests(unittest.TestCase):
    def setUp(self) -> None:
        isolate_control_plane_db(self, run_store)
        task_store.reset_store()
        autonomous_attention_store.reset_store()
        self.addCleanup(task_store.reset_store)
        self.addCleanup(autonomous_attention_store.reset_store)
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        self.state_path = Path(state_dir.name) / "checkin.json"
        for target in ("fetch_watch_monitors", "fetch_watch_connectors"):
            patcher = patch(f"app.adapters.watch_client.{target}", return_value=None)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _tick(self, payload: dict) -> dict:
        with patch(
            "app.workspace_agents.lead_team_checkin.post_lead_checkin_message",
            return_value="message_e2e",
        ):
            return run_lead_team_checkin(
                min_interval_seconds=0,
                workspace_ids=[WORKSPACE],
                state_path=self.state_path,
                monitors_payload=payload,
                connectors_payload={},
            )

    def test_failing_probe_becomes_signal_then_specialist_task(self) -> None:
        payload = _watch_monitors_payload()
        self.assertEqual(1, payload["summary"]["critical"])
        self.assertIn("items", payload)

        result = self._tick(payload)

        alerts = [f for f in result["findings"] if f["kind"] == "monitor_alert"]
        self.assertEqual(1, len(alerts), "only the critical check becomes a signal")
        self.assertIn("dashpro_supabase_gateway", alerts[0]["dedupe_key"])

        tasks = [t for t in task_store.list_tasks(workspace_id=WORKSPACE, status="open", limit=50)]
        self.assertEqual(1, len(tasks))
        self.assertTrue(tasks[0]["goal"].startswith(ASSIGN_GOAL_PREFIX))
        self.assertEqual("integrations", tasks[0]["owner_role"])
        self.assertIn("monitor:workspace_dashpro:dashpro_supabase_gateway:critical", tasks[0]["goal"])

    def test_repeat_failure_does_not_duplicate_task(self) -> None:
        payload = _watch_monitors_payload()
        self._tick(payload)
        self._tick(payload)
        tasks = task_store.list_tasks(workspace_id=WORKSPACE, status="open", limit=50)
        self.assertEqual(1, len(tasks))

    def test_healthy_probe_creates_no_task(self) -> None:
        payload = _watch_monitors_payload()
        for row in payload["items"]:
            row["status"] = "ok"
        self._tick(payload)
        self.assertEqual([], task_store.list_tasks(workspace_id=WORKSPACE, status="open", limit=50))


if __name__ == "__main__":
    unittest.main()
