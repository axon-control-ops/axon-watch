"""Sol spec 3.2: Control Plane workspace_task_sources link table.

Covers additive schema creation, the atomic dedupe-key reuse behavior the
spec requires ("the transaction either reuses the existing link/task or
creates both once"), and cross-workspace isolation of the same source key.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTROL_PLANE_ROOT = ROOT / "services" / "control-plane"
sys.path.insert(0, str(CONTROL_PLANE_ROOT))

from tests.support.control_plane_db import isolate_control_plane_db  # noqa: E402

from app.persistence import (  # noqa: E402
    run_store,
    run_store_sqlite,
    workspace_task_source_store as store,
)


class WorkspaceTaskSourceSchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        isolate_control_plane_db(self, run_store)
        # Must read the isolated AXON_WATCH_CONTROL_PLANE_DB path the fixture
        # just set. connect(None) ignores that env var and falls back to the
        # real default state DB, which would pollute live data.
        self.connection = run_store_sqlite.connect(os.environ["AXON_WATCH_CONTROL_PLANE_DB"])
        self.addCleanup(self.connection.close)

    def test_schema_creates_table_on_empty_db(self) -> None:
        store.ensure_workspace_task_sources_schema(self.connection)
        tables = {
            row["name"]
            for row in self.connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        self.assertIn("workspace_task_sources", tables)

    def test_schema_rerun_is_idempotent(self) -> None:
        store.ensure_workspace_task_sources_schema(self.connection)
        store.ensure_workspace_task_sources_schema(self.connection)
        rows = self.connection.execute(
            "SELECT COUNT(*) AS n FROM sqlite_master WHERE type = 'table' AND name = 'workspace_task_sources'"
        ).fetchone()
        self.assertEqual(rows["n"], 1)

    def test_create_or_reuse_creates_new_link(self) -> None:
        record = store.create_or_reuse_task_source(
            self.connection,
            workspace_id="workspace_dashpro",
            source_kind="monitor_incident",
            source_key="dashpro-web:outage-gen-1",
            task_id="task_abc",
            source_signal_id="signal_abc",
            effect_class="candidate_patch",
        )
        self.assertEqual(record["task_id"], "task_abc")
        self.assertEqual(record["workspace_id"], "workspace_dashpro")
        self.assertEqual(record["effect_class"], "candidate_patch")

    def test_create_or_reuse_dedupes_on_repeated_observation(self) -> None:
        first = store.create_or_reuse_task_source(
            self.connection,
            workspace_id="workspace_dashpro",
            source_kind="monitor_incident",
            source_key="dashpro-web:outage-gen-1",
            task_id="task_abc",
        )
        second = store.create_or_reuse_task_source(
            self.connection,
            workspace_id="workspace_dashpro",
            source_kind="monitor_incident",
            source_key="dashpro-web:outage-gen-1",
            # A later observation must not spawn a second task even if it
            # names a different candidate task_id.
            task_id="task_different",
        )
        self.assertEqual(first["source_id"], second["source_id"])
        self.assertEqual(second["task_id"], "task_abc")
        count = self.connection.execute(
            "SELECT COUNT(*) AS n FROM workspace_task_sources"
        ).fetchone()
        self.assertEqual(count["n"], 1)

    def test_cross_workspace_same_source_key_is_isolated(self) -> None:
        store.create_or_reuse_task_source(
            self.connection,
            workspace_id="workspace_dashpro",
            source_kind="monitor_incident",
            source_key="shared-key",
            task_id="task_dashpro",
        )
        store.create_or_reuse_task_source(
            self.connection,
            workspace_id="workspace_axon_watch",
            source_kind="monitor_incident",
            source_key="shared-key",
            task_id="task_axon_watch",
        )
        count = self.connection.execute(
            "SELECT COUNT(*) AS n FROM workspace_task_sources"
        ).fetchone()
        self.assertEqual(count["n"], 2)
        dashpro = store.get_task_source(
            self.connection,
            workspace_id="workspace_dashpro",
            source_kind="monitor_incident",
            source_key="shared-key",
        )
        axon_watch = store.get_task_source(
            self.connection,
            workspace_id="workspace_axon_watch",
            source_kind="monitor_incident",
            source_key="shared-key",
        )
        self.assertEqual(dashpro["task_id"], "task_dashpro")
        self.assertEqual(axon_watch["task_id"], "task_axon_watch")


if __name__ == "__main__":
    unittest.main()
