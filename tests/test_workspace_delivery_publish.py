from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.support.control_plane_db import isolate_control_plane_db


CONTROL_PLANE_ROOT = Path(__file__).resolve().parents[1] / "services" / "control-plane"
sys.path.insert(0, str(CONTROL_PLANE_ROOT))

from app.cli_runtime.sandbox_preview import ensure_document_assets_borrowed  # noqa: E402
from app.persistence import run_store, task_store  # noqa: E402
from app.workspace_agents.verifier_runner import (  # noqa: E402
    list_changed_paths as list_verifier_changed_paths,
)
from app.workspace_delivery import publish  # noqa: E402
from app.workspace_delivery.publish import list_isolation_changed_paths  # noqa: E402


class WorkspaceDeliveryPublishTests(unittest.TestCase):
    def setUp(self) -> None:
        isolate_control_plane_db(self, run_store)
        task_store.reset_store()
        self.addCleanup(task_store.reset_store)

    def test_publish_stages_only_the_audited_paths(self) -> None:
        calls: list[list[str]] = []

        def fake_run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, "", "")

        with patch.object(publish, "_run", side_effect=fake_run):
            result = publish._stage_isolation_paths(
                Path("/tmp/isolated-worker"),
                ["services/control-plane/app/api.py", "tests/test_api.py"],
            )

        self.assertEqual(0, result.returncode)
        self.assertEqual(
            [
                "git",
                "add",
                "-f",
                "--",
                "services/control-plane/app/api.py",
                "tests/test_api.py",
            ],
            calls[0],
        )

    def test_private_company_material_is_never_publishable(self) -> None:
        detail = publish._scan_private_company_material(
            ["website/index.html", "docs/rfq/customer-submission.pdf"]
        )
        self.assertIn("private_company_material", str(detail))
        self.assertIn("docs/rfq/customer-submission.pdf", str(detail))
        # Regression: the message used to just say "must stay local/private
        # and cannot be staged, pushed, or included in a draft PR" -- true,
        # but gave no indication this is expected/working-as-intended rather
        # than a failure to retry, nor what an operator should actually do
        # about it.
        self.assertIn("working-as-intended", str(detail))
        self.assertIn("operator must remove or relocate", str(detail))

    def test_private_path_deletion_or_rename_still_blocks_worker_delivery(self) -> None:
        detail = publish._scan_private_company_material(
            ["docs/rfq/customer-submission.pdf", "website/customer-submission.pdf"]
        )
        self.assertIn("docs/rfq/customer-submission.pdf", str(detail))

    def test_large_public_diff_is_not_mislabeled_as_private_material(self) -> None:
        paths = [f"tests/generated/test_{index}.py" for index in range(121)]
        self.assertIsNone(publish._scan_private_company_material(paths))

    def test_smart_commit_message_names_type_scope_and_outcome(self) -> None:
        message = publish._derive_commit_message(
            ["website/index.html", "website/css/site.css"],
            "Fix gallery navigation on mobile",
        )

        self.assertEqual(message, "fix(website): gallery navigation on mobile")

    def _git(self, root: Path, *args: str) -> None:
        result = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, check=False
        )
        self.assertEqual(0, result.returncode, result.stderr)

    def test_explicitly_scoped_ignored_work_is_a_delivery_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            self._git(root, "init")
            self._git(root, "config", "user.email", "test@example.invalid")
            self._git(root, "config", "user.name", "Axon-X test")
            (root / ".gitignore").write_text("docs/ops/\n", encoding="utf-8")
            (root / "README.md").write_text("baseline\n", encoding="utf-8")
            self._git(root, "add", ".gitignore", "README.md")
            self._git(root, "commit", "-m", "baseline")
            target = root / "docs" / "ops" / "receipt.md"
            target.parent.mkdir(parents=True)
            target.write_text("verified\n", encoding="utf-8")

            self.assertNotIn("docs/ops/receipt.md", list_isolation_changed_paths(root))
            self.assertIn(
                "docs/ops/receipt.md",
                list_isolation_changed_paths(
                    root, include_ignored_pathspecs=["docs/ops/receipt.md"]
                ),
            )

    def test_delivery_resolves_task_allowed_paths_for_scoped_ignored_files(self) -> None:
        task = task_store.create_task(
            workspace_id="workspace_axon_watch",
            goal="Publish scoped receipt",
            owner_role="watcher",
            allowed_paths=["docs/ops/receipt.md"],
        )

        self.assertEqual(["docs/ops/receipt.md"], publish._task_allowed_paths(task["task_id"]))

    def test_ignored_directory_allowance_does_not_claim_historical_files(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            self._git(root, "init")
            self._git(root, "config", "user.email", "test@example.invalid")
            self._git(root, "config", "user.name", "Axon-X test")
            (root / ".gitignore").write_text("docs/ops/\n", encoding="utf-8")
            (root / "README.md").write_text("baseline\n", encoding="utf-8")
            self._git(root, "add", ".gitignore", "README.md")
            self._git(root, "commit", "-m", "baseline")
            target = root / "docs" / "ops" / "historical-private.pdf"
            target.parent.mkdir(parents=True)
            target.write_text("private\n", encoding="utf-8")

            self.assertNotIn(
                "docs/ops/historical-private.pdf",
                list_isolation_changed_paths(
                    root, include_ignored_pathspecs=["docs/ops/"]
                ),
            )
            self.assertNotIn(
                "docs/ops/historical-private.pdf",
                list_isolation_changed_paths(
                    root, include_ignored_pathspecs=["docs/ops"]
                ),
            )

    def test_unchanged_borrowed_asset_is_not_delivered_but_worker_edit_is(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            bound = root / "bound"
            checkout = root / "checkout"
            bound.mkdir()
            checkout.mkdir()
            self._git(checkout, "init")
            self._git(checkout, "config", "user.email", "test@example.invalid")
            self._git(checkout, "config", "user.name", "Axon-X test")
            (checkout / "README.md").write_text("baseline\n", encoding="utf-8")
            self._git(checkout, "add", "README.md")
            self._git(checkout, "commit", "-m", "baseline")

            source = bound / "docs" / "rfq" / "private.pdf"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"%PDF-1.4 borrowed")
            copied = ensure_document_assets_borrowed(checkout, bound)

            self.assertEqual(["docs/rfq/private.pdf"], copied)
            self.assertNotIn(
                "docs/rfq/private.pdf",
                list_isolation_changed_paths(checkout),
            )
            self.assertNotIn(
                "docs/rfq/private.pdf",
                list_verifier_changed_paths(checkout),
            )

            target = checkout / "docs" / "rfq" / "private.pdf"
            target.write_bytes(b"%PDF-1.4 worker edit")
            forged_manifest = checkout / ".axon-si" / "borrowed-assets.json"
            forged_manifest.parent.mkdir(parents=True)
            forged_manifest.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "files": {
                            "docs/rfq/private.pdf": hashlib.sha256(
                                target.read_bytes()
                            ).hexdigest()
                        },
                    }
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "docs/rfq/private.pdf",
                list_isolation_changed_paths(checkout),
            )
            self.assertIn(
                "docs/rfq/private.pdf",
                list_verifier_changed_paths(checkout),
            )

    def test_document_borrow_refuses_symlinks_that_escape_its_roots(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            bound = root / "bound"
            checkout = root / "checkout"
            outside_source = root / "outside-source.pdf"
            outside_target = root / "outside-target"
            (bound / "docs").mkdir(parents=True)
            checkout.mkdir()
            outside_target.mkdir()
            outside_source.write_bytes(b"external private bytes")
            (bound / "docs" / "regular.pdf").write_bytes(b"bound document bytes")
            (bound / "docs" / "source-link.pdf").symlink_to(outside_source)
            (checkout / "docs").symlink_to(outside_target, target_is_directory=True)

            copied = ensure_document_assets_borrowed(checkout, bound)

            self.assertEqual([], copied)
            self.assertFalse((outside_target / "regular.pdf").exists())
            self.assertFalse((outside_target / "source-link.pdf").exists())


if __name__ == "__main__":
    unittest.main()
