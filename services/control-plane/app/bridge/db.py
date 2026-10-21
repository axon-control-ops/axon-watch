"""SQLite helpers and additive schema for the Axon Bridge projection."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from typing import Any
from uuid import uuid4

from app.persistence import run_store_sqlite


class BridgeIdempotencyConflict(ValueError):
    """The caller reused an idempotency key for a different request."""


class BridgeValidationError(ValueError):
    """A Bridge request does not meet the durable message contract."""


def _connection():
    return run_store_sqlite.connect(os.environ.get("AXON_WATCH_CONTROL_PLANE_DB"))


@contextmanager
def _managed_connection():
    connection = _connection()
    try:
        yield connection
    finally:
        connection.close()


def _now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def ensure_schema(connection: Any) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS bridge_agent_instances (
          agent_instance_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL,
          provider TEXT NOT NULL, connection_class TEXT NOT NULL, run_id TEXT,
          state TEXT NOT NULL, last_seen_at TEXT, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_bridge_agents_workspace ON bridge_agent_instances(workspace_id, created_at DESC);
        CREATE TABLE IF NOT EXISTS bridge_conversations (
          conversation_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, chat_thread_id TEXT,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS bridge_messages (
          message_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, conversation_id TEXT NOT NULL,
          sender_principal TEXT NOT NULL, body TEXT NOT NULL, causation_id TEXT,
          idempotency_key TEXT NOT NULL, created_at TEXT NOT NULL,
          UNIQUE(workspace_id, idempotency_key)
        );
        CREATE TABLE IF NOT EXISTS bridge_deliveries (
          delivery_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, message_id TEXT NOT NULL,
          agent_instance_id TEXT NOT NULL, status TEXT NOT NULL, attempt_count INTEGER NOT NULL DEFAULT 0,
          provider_receipt_id TEXT, error_class TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          UNIQUE(workspace_id, message_id, agent_instance_id),
          FOREIGN KEY(message_id) REFERENCES bridge_messages(message_id),
          FOREIGN KEY(agent_instance_id) REFERENCES bridge_agent_instances(agent_instance_id)
        );
        CREATE INDEX IF NOT EXISTS idx_bridge_deliveries_workspace ON bridge_deliveries(workspace_id, updated_at DESC);
        CREATE TABLE IF NOT EXISTS bridge_events (
          workspace_id TEXT NOT NULL, sequence INTEGER NOT NULL, event_id TEXT NOT NULL,
          event_type TEXT NOT NULL, actor TEXT NOT NULL, causation_id TEXT, metadata_json TEXT NOT NULL,
          created_at TEXT NOT NULL, PRIMARY KEY(workspace_id, sequence), UNIQUE(event_id)
        );
        CREATE TABLE IF NOT EXISTS bridge_task_links (
          link_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, task_id TEXT NOT NULL,
          delivery_id TEXT NOT NULL, acknowledgement_receipt_id TEXT, created_at TEXT NOT NULL,
          UNIQUE(workspace_id, task_id, delivery_id)
        );
        """
    )
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(bridge_deliveries)").fetchall()
    }
    for name, ddl in (
        ("response_content", "TEXT"),
        ("lease_token", "TEXT"),
        ("lease_expires_at", "TEXT"),
    ):
        if name not in columns:
            connection.execute(f"ALTER TABLE bridge_deliveries ADD COLUMN {name} {ddl}")
    agent_columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(bridge_agent_instances)").fetchall()
    }
    if "is_slot" not in agent_columns:
        connection.execute(
            "ALTER TABLE bridge_agent_instances ADD COLUMN is_slot INTEGER NOT NULL DEFAULT 0"
        )
    message_columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(bridge_messages)").fetchall()
    }
    for name, ddl in (
        ("sender_provider", "TEXT"),
        ("sender_agent_instance_id", "TEXT"),
        ("target_provider", "TEXT"),
        ("target_agent_instance_id", "TEXT"),
        ("about_path", "TEXT"),
    ):
        if name not in message_columns:
            connection.execute(f"ALTER TABLE bridge_messages ADD COLUMN {name} {ddl}")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS bridge_path_touches (
          touch_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, path TEXT NOT NULL,
          agent_instance_id TEXT NOT NULL, provider TEXT NOT NULL, kind TEXT NOT NULL,
          message_id TEXT, run_id TEXT, task_id TEXT, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_bridge_touches_workspace_path
          ON bridge_path_touches(workspace_id, path, created_at DESC);
        """
    )
    connection.commit()


def _event(
    connection: Any,
    *,
    workspace_id: str,
    event_type: str,
    actor: str,
    causation_id: str | None,
    metadata: dict[str, Any],
) -> None:
    sequence = int(
        connection.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 FROM bridge_events WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()[0]
    )
    connection.execute(
        "INSERT INTO bridge_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            workspace_id,
            sequence,
            f"bridge_event_{uuid4().hex}",
            event_type,
            actor,
            causation_id,
            json.dumps(metadata, separators=(",", ":"), sort_keys=True),
            _now(),
        ),
    )
