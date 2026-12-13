"""Sol spec 3.3: bridge_connectors / bridge_slot_bindings additive schema.

These tables are additive-only in Phase 1 (schema exists, nothing reads or
writes them for dispatch yet). This test only proves the schema itself is
sound: idempotent creation, and the "one active connector per slot" rule
enforced by the partial unique index.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTROL_PLANE_ROOT = ROOT / "services" / "control-plane"
sys.path.insert(0, str(CONTROL_PLANE_ROOT))

from tests.support.control_plane_db import isolate_control_plane_db  # noqa: E402

from app.bridge import db as bridge_db  # noqa: E402
from app.persistence import run_store, run_store_sqlite  # noqa: E402


class BridgeConnectorSchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        isolate_control_plane_db(self, run_store)
        self.connection = run_store_sqlite.connect(os.environ["AXON_WATCH_CONTROL_PLANE_DB"])
        self.addCleanup(self.connection.close)
        # Bridge tables are not part of run_store_sqlite's own base schema;
        # every real caller ensures them explicitly before use (store.py,
        # collaboration.py), so tests must do the same.
        bridge_db.ensure_schema(self.connection)

    def _table_names(self) -> set[str]:
        return {
            row["name"]
            for row in self.connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

    def test_connector_and_binding_tables_exist(self) -> None:
        tables = self._table_names()
        self.assertIn("bridge_connectors", tables)
        self.assertIn("bridge_slot_bindings", tables)

    def test_schema_rerun_is_idempotent(self) -> None:
        bridge_db.ensure_schema(self.connection)
        bridge_db.ensure_schema(self.connection)
        rows = self.connection.execute(
            "SELECT COUNT(*) AS n FROM sqlite_master WHERE type = 'table' AND name = 'bridge_connectors'"
        ).fetchone()
        self.assertEqual(rows["n"], 1)

    def test_agent_instance_slot_columns_default_idle(self) -> None:
        self.connection.execute(
            """
            INSERT INTO bridge_agent_instances
                (agent_instance_id, workspace_id, provider, connection_class, state, created_at)
            VALUES ('agent_1', 'workspace_axon_watch', 'claude', 'cli', 'ready', '2026-12-02T00:00:00Z')
            """
        )
        self.connection.commit()
        row = self.connection.execute(
            "SELECT is_slot, busy_state, claim_fence FROM bridge_agent_instances WHERE agent_instance_id = 'agent_1'"
        ).fetchone()
        self.assertEqual(row["is_slot"], 0)
        self.assertEqual(row["busy_state"], "idle")
        self.assertEqual(row["claim_fence"], 0)

    def _insert_connector(self, connector_id: str, workspace_id: str = "workspace_axon_watch") -> None:
        self.connection.execute(
            """
            INSERT INTO bridge_connectors
                (connector_id, workspace_id, provider, runtime_instance, state, registered_at, created_at)
            VALUES (?, ?, 'claude', 'runtime_1', 'registered', '2026-12-02T00:00:00Z', '2026-12-02T00:00:00Z')
            """,
            (connector_id, workspace_id),
        )
        self.connection.commit()

    def test_only_one_active_binding_per_slot(self) -> None:
        self._insert_connector("connector_1")
        self._insert_connector("connector_2")
        self.connection.execute(
            """
            INSERT INTO bridge_slot_bindings
                (binding_id, workspace_id, slot_agent_instance_id, connector_id, active, bound_at)
            VALUES ('binding_1', 'workspace_axon_watch', 'slot_1', 'connector_1', 1, '2026-12-02T00:00:00Z')
            """
        )
        self.connection.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                """
                INSERT INTO bridge_slot_bindings
                    (binding_id, workspace_id, slot_agent_instance_id, connector_id, active, bound_at)
                VALUES ('binding_2', 'workspace_axon_watch', 'slot_1', 'connector_2', 1, '2026-12-02T00:01:00Z')
                """
            )
        self.connection.rollback()

    def test_rebinding_a_slot_keeps_historical_inactive_row(self) -> None:
        self._insert_connector("connector_1")
        self._insert_connector("connector_2")
        self.connection.execute(
            """
            INSERT INTO bridge_slot_bindings
                (binding_id, workspace_id, slot_agent_instance_id, connector_id, active, bound_at, unbound_at)
            VALUES ('binding_1', 'workspace_axon_watch', 'slot_1', 'connector_1', 0, '2026-12-02T00:00:00Z', '2026-12-02T00:05:00Z')
            """
        )
        self.connection.execute(
            """
            INSERT INTO bridge_slot_bindings
                (binding_id, workspace_id, slot_agent_instance_id, connector_id, active, bound_at)
            VALUES ('binding_2', 'workspace_axon_watch', 'slot_1', 'connector_2', 1, '2026-12-02T00:05:00Z')
            """
        )
        self.connection.commit()
        count = self.connection.execute(
            "SELECT COUNT(*) AS n FROM bridge_slot_bindings WHERE slot_agent_instance_id = 'slot_1'"
        ).fetchone()
        self.assertEqual(count["n"], 2)


if __name__ == "__main__":
    unittest.main()
