from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

CONTROL_PLANE_ROOT = Path(__file__).resolve().parents[1] / "services" / "control-plane"
sys.path.insert(0, str(CONTROL_PLANE_ROOT))

from app.bridge import projections


class AxonBridgeOperationsTests(unittest.TestCase):
    """Focused Tier-3 contract tests for the command-centre projections."""

    @staticmethod
    def _participant(provider: str, *, last_seen_at: str | None = None) -> dict[str, object]:
        return {
            "agent_instance_id": f"bridge_agent_{provider}",
            "provider": provider,
            "connection_class": "axon_managed",
            "state": "bound",
            "last_seen_at": last_seen_at,
            "is_slot": True,
        }

    @staticmethod
    def _runtime(*, claude: dict[str, object] | None = None, codex: dict[str, object] | None = None):
        records = []
        for family, record in (("claude", claude), ("codex", codex)):
            if record is not None:
                records.append({"id": f"{family}_local", "family": family, **record})
        return {"updated_at": "2099-01-01T00:00:00Z", "local": records, "cloud": []}

    def test_assignment_rejects_no_runtime_auth_or_mcp_proof(self) -> None:
        participant = self._participant("claude")
        with patch.object(projections, "runtime_status_snapshot", return_value=self._runtime()), patch.object(
            projections,
            "mcp_tools_for_composer_mode",
            return_value={"items": [{"id": "workspace_files.read"}]},
        ):
            no_runtime = projections.assignment_guard(
                provider="claude", required_capabilities=[], participants=[participant]
            )
        self.assertFalse(no_runtime["allowed"])
        self.assertIn("runtime.status", no_runtime["missing"])
        self.assertIn("workspace_files.read", no_runtime["missing"])

        with patch.object(
            projections,
            "runtime_status_snapshot",
            return_value=self._runtime(
                claude={"available": True, "ready": False, "auth": {"message": "sign in"}}
            ),
        ), patch.object(
            projections,
            "mcp_tools_for_composer_mode",
            return_value={"items": [{"id": "workspace_files.read"}, {"id": "runtime.status"}]},
        ):
            missing_auth = projections.assignment_guard(
                provider="claude", required_capabilities=[], participants=[participant]
            )
        self.assertFalse(missing_auth["allowed"])
        self.assertTrue(missing_auth["missing"])

        with patch.object(
            projections,
            "runtime_status_snapshot",
            return_value=self._runtime(
                claude={"available": True, "ready": True, "auth": {"message": "ok"}}
            ),
        ), patch.object(
            projections, "mcp_tools_for_composer_mode", return_value={"items": []}
        ):
            missing_mcp = projections.assignment_guard(
                provider="claude", required_capabilities=[], participants=[participant]
            )
        self.assertFalse(missing_mcp["allowed"])
        self.assertIn("workspace_files.read", missing_mcp["missing"])
        self.assertIn("runtime.status", missing_mcp["missing"])

    def test_capable_alternative_is_suggested_but_presence_only_is_never_assignable(self) -> None:
        with patch.object(
            projections,
            "runtime_status_snapshot",
            return_value=self._runtime(
                codex={"available": True, "ready": True, "auth": {"message": "ok"}}
            ),
        ), patch.object(
            projections,
            "mcp_tools_for_composer_mode",
            return_value={"items": [{"id": "workspace_files.read"}, {"id": "runtime.status"}]},
        ):
            readiness = projections.assignment_guard(
                provider="claude",
                required_capabilities=[],
                participants=[self._participant("codex")],
            )
        self.assertFalse(readiness["allowed"])
        self.assertEqual("codex", readiness["alternatives"][0]["provider"])

        roster = projections.agent_roster([])
        presence = [item for item in roster["agents"] if item["connection_class"] == "presence_only"]
        self.assertTrue(presence)
        self.assertTrue(all(item["assignable"] is False for item in presence))
        self.assertFalse(
            projections.assignment_guard(
                provider="claude", required_capabilities=[], participants=[]
            )["allowed"]
        )

    def test_stale_probe_is_not_assignable(self) -> None:
        with patch.object(
            projections,
            "runtime_status_snapshot",
            return_value=self._runtime(
                claude={"available": True, "ready": True, "auth": {"message": "ok"}}
            ),
        ), patch.object(
            projections,
            "mcp_tools_for_composer_mode",
            return_value={"items": [{"id": "workspace_files.read"}, {"id": "runtime.status"}]},
        ):
            readiness = projections.assignment_guard(
                provider="claude",
                required_capabilities=[],
                participants=[self._participant("claude", last_seen_at="2000-01-01T00:00:00Z")],
            )
        self.assertFalse(readiness["allowed"])
        self.assertIn("runtime.status", readiness["missing"])

    def test_morning_brief_surfaces_work_collaboration_waiting_and_consequence(self) -> None:
        brief = projections.morning_brief(
            workspace_id="workspace_axon_watch",
            participants=[],
            tasks=[
                {
                    "task_id": "task_parent",
                    "goal": "Finish the morning brief",
                    "status": "open",
                    "owner_role": "claude",
                    "dependencies": ["task_missing"],
                }
            ],
            deliveries=[
                {
                    "status": "failed",
                    "error_class": "runtime_unavailable",
                    "response_content": None,
                }
            ],
            events=[{"event_type": "delivery_failed"}],
            conversation=[
                {
                    "sender_provider": "claude",
                    "target_provider": "codex",
                    "body": "Please review the bridge receipt.",
                    "status": "queued",
                }
            ],
        )
        self.assertTrue(brief["team_reports"])
        self.assertEqual("task_missing", brief["collaboration"]["waiting_dependencies"][0]["waiting_for"][0])
        self.assertTrue(brief["collaboration"]["recent_messages"])
        self.assertEqual("failed", brief["recent_outcomes"][0]["outcome_state"])
        actions = " ".join(item["reason"] for item in brief["user_action_inbox"])
        self.assertIn("task", actions.lower())
        self.assertIn("waiting", actions.lower())
        for action in brief["user_action_inbox"]:
            self.assertTrue(action["why_it_matters"])
            self.assertIn("safe_actions", action)
            self.assertIn("consequence_of_postponing", action)
            self.assertIn("blocked_work", action)
            self.assertIn("who_is_waiting", action)

        presence_report = next(
            report for report in brief["team_reports"] if report["agent"] == "Claude IDE session"
        )
        self.assertEqual("No leased task recorded.", presence_report["current_objective"])
        self.assertEqual("idle", presence_report["work_in_progress"])
        self.assertEqual([], presence_report["collaborators"])

    def test_staged_dependency_gap_is_primary_preflight_failure(self) -> None:
        source = "apps/console-web/src/lib/operator-brain-graph-view.ts"
        dependency = "apps/console-web/src/lib/operator-center-tabs-view.ts"
        status = f"## dev\n M {source}\n M {dependency}"

        def fake_git(_workspace: str, args: list[str], *, timeout: float = 4.0):
            if args[:2] == ["status", "--porcelain=v1"]:
                return True, status
            if args[:3] == ["diff", "--cached", "--name-only"]:
                return True, source
            if args[:2] == ["diff", "--name-only"]:
                return True, source
            if args[:2] == ["ls-files", "--others"]:
                return True, dependency
            if args[:2] == ["show", f":{source}"]:
                return True, "from './operator-center-tabs-view'\n"
            return True, ""

        with patch.object(projections, "_git", side_effect=fake_git), patch.object(
            projections, "get_workspace_project_binding"
        ) as binding:
            binding.return_value.project_root = Path(os.getcwd())
            result = projections.git_command_center("workspace_axon_watch")
        self.assertEqual("staged_dependency_missing", result["preflight"]["classification"])
        self.assertFalse(result["preflight"]["dependency_closure"]["closed"])

    def test_git_projection_reports_upstream_divergence_and_candidate_details(self) -> None:
        source = "apps/console-web/src/main.ts"

        def fake_git(_workspace: str, args: list[str], *, timeout: float = 4.0):
            if args[:2] == ["status", "--porcelain=v1"]:
                return True, "## dev...origin/dev\nR  old-panel.ts -> main.ts\nD  obsolete.ts\n"
            if args[:3] == ["diff", "--cached", "--name-only"]:
                return True, source
            if args[:2] == ["diff", "--name-only"]:
                return True, ""
            if args[:2] == ["ls-files", "--others"]:
                return True, ""
            if args[:4] == ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"]:
                return True, "origin/dev"
            if args[:2] == ["rev-list", "--left-right"]:
                return True, "2 3"
            if args[:3] == ["diff", "--cached", "--name-status"]:
                return True, "R100\0old-panel.ts\0main.ts\0D\0obsolete.ts\0"
            return True, ""

        with patch.object(projections, "_git", side_effect=fake_git), patch.object(
            projections, "get_workspace_project_binding"
        ) as binding:
            binding.return_value.project_root = Path(os.getcwd())
            result = projections.git_command_center("workspace_axon_watch")
        self.assertEqual("dev", result["branch"])
        self.assertEqual("origin/dev", result["upstream"])
        self.assertEqual(3, result["ahead"])
        self.assertEqual(2, result["behind"])
        self.assertTrue(result["renames"])
        self.assertTrue(result["deletes"])
        self.assertEqual("R100", result["candidate_commit_contents"][0]["state"])
        self.assertIn("old-panel.ts", result["candidate_commit_contents"][0]["path"])

    def test_git_empty_state_is_honest(self) -> None:
        def fake_git(_workspace: str, args: list[str], *, timeout: float = 4.0):
            if args[:2] == ["status", "--porcelain=v1"]:
                return True, "## dev...origin/dev\n"
            if args[:3] == ["diff", "--cached", "--name-only"]:
                return True, ""
            if args[:2] == ["diff", "--name-only"]:
                return True, ""
            if args[:2] == ["ls-files", "--others"]:
                return True, ""
            return True, ""

        with patch.object(projections, "_git", side_effect=fake_git), patch.object(
            projections, "get_workspace_project_binding"
        ) as binding:
            binding.return_value.project_root = Path(os.getcwd())
            result = projections.git_command_center("workspace_axon_watch")
        self.assertEqual("available", result["status"])
        self.assertEqual({"staged": 0, "unstaged": 0, "untracked": 0}, result["counts"])
        self.assertEqual("nothing_staged", result["preflight"]["classification"])
        self.assertEqual({}, result["groups"])

    def test_safety_ledger_requires_a_real_healthy_path(self) -> None:
        with patch.dict(os.environ, {"AXON_WATCH_SAFETY_LEDGER_PATH": "/missing/ledger"}):
            degraded = projections.safety_ledger_diagnostics()
        self.assertIn(degraded["status"], {"degraded", "unavailable"})
        self.assertNotEqual("configured", degraded["status"])

        with self.subTest("configured ledger"):
            with patch.dict(os.environ, {"AXON_WATCH_SAFETY_LEDGER_PATH": __file__}):
                healthy = projections.safety_ledger_diagnostics()
            self.assertEqual("healthy", healthy["status"])

    def test_github_projection_distinguishes_disconnected_and_open_pr(self) -> None:
        with patch.object(projections, "_git", return_value=(False, "No such remote")):
            disconnected = projections.github_operations("workspace_axon_watch")
        self.assertIsNone(disconnected["repository"])
        self.assertEqual("not_queried", disconnected["pull_requests"]["status"])
        self.assertEqual([], disconnected["pull_requests"]["items"])

        def fake_git(_workspace: str, args: list[str], *, timeout: float = 4.0):
            if args[:2] == ["remote", "get-url"]:
                return True, "git@github.com:axon-control-ops/axon-bridge.git"
            if args[:2] == ["branch", "--show-current"]:
                return True, "dev"
            return True, ""

        pr_result = SimpleNamespace(
            returncode=0,
            stdout='[{"number":12,"url":"https://github.com/axon-control-ops/axon-bridge/pull/12","title":"Bridge readiness","isDraft":false,"reviewDecision":"APPROVED","author":{"login":"annatjie"},"reviewRequests":[{"login":"reviewer-one"}],"mergeStateStatus":"BEHIND","baseRefName":"main","statusCheckRollup":[{"name":"unit","status":"COMPLETED","conclusion":"SUCCESS"}]}]',
            stderr="",
        )
        repo_result = SimpleNamespace(returncode=0, stdout='{"defaultBranchRef":{"name":"main"}}', stderr="")

        def fake_subprocess(command: list[str], **_: object):
            return repo_result if command[1:3] == ["repo", "view"] else pr_result
        with patch.object(projections, "_git", side_effect=fake_git), patch.object(
            projections.shutil, "which", return_value="gh"
        ), patch.object(
            projections,
            "get_workspace_project_binding",
            return_value=SimpleNamespace(project_root=Path(os.getcwd())),
        ), patch.object(projections.subprocess, "run", side_effect=fake_subprocess):
            connected = projections.github_operations("workspace_axon_watch")
        self.assertEqual("axon-control-ops/axon-bridge", connected["repository"])
        self.assertEqual("dev", connected["current_branch"])
        self.assertEqual("main", connected["default_branch"])
        self.assertEqual("open_current_branch", connected["pull_requests"]["status"])
        self.assertEqual(12, connected["pull_requests"]["items"][0]["number"])
        self.assertEqual("annatjie", connected["pull_requests"]["items"][0]["author"])
        self.assertEqual(["reviewer-one"], connected["pull_requests"]["items"][0]["requested_reviewers"])
        self.assertEqual("BEHIND", connected["pull_requests"]["items"][0]["mergeability"])
        self.assertEqual("available", connected["checks"]["status"])
        self.assertEqual("SUCCESS", connected["checks"]["items"][0]["conclusion"])

    def test_semi_autonomy_preserves_operator_boundaries(self) -> None:
        policy = projections.semi_autonomy_policy()
        self.assertTrue(policy["enabled"])
        self.assertIn("refresh read-only projections", policy["automatic"])
        self.assertIn("dispatch work", policy["requires_operator"])
        for denied in ("commit", "push", "merge", "deploy", "secret access"):
            self.assertIn(denied, policy["denied"])


if __name__ == "__main__":
    unittest.main()
