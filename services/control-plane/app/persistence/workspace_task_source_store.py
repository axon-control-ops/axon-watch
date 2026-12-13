"""Durable signal-to-task link table (Sol spec section 3.2).

Additive, workspace-scoped mapping from a monitor/signal source to the
`workspace_tasks` row it created, so a repeated observation reuses the same
task instead of creating a duplicate. This module only owns the link table
and its atomic dedupe; it does not create tasks or decide policy — that is
wired in a later migration phase (section 7, phase 3).
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import sqlite3
import os
import uuid
from typing import Any

from app.persistence import run_store_sqlite
from app.persistence.schema_serialization import serialized_schema


def _configured_db_path() -> str | None:
    return os.environ.get("AXON_WATCH_CONTROL_PLANE_DB")


def _connection():
    return run_store_sqlite.connect(_configured_db_path())


@contextmanager
def _managed_connection():
    connection = _connection()
    try:
        yield connection
    finally:
        connection.close()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@serialized_schema
def ensure_workspace_task_sources_schema(connection: Any) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS workspace_task_sources (
            source_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            source_key TEXT NOT NULL,
            source_signal_id TEXT,
            task_id TEXT NOT NULL,
            effect_class TEXT,
            policy_decision TEXT,
            approval_receipt_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(workspace_id, source_kind, source_key)
        )
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_workspace_task_sources_task
            ON workspace_task_sources(workspace_id, task_id)
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_workspace_task_sources_created
            ON workspace_task_sources(workspace_id, created_at DESC)
        """
    )
    connection.commit()


def _row_to_record(row: Any) -> dict[str, Any]:
    return {
        "source_id": row["source_id"],
        "workspace_id": row["workspace_id"],
        "source_kind": row["source_kind"],
        "source_key": row["source_key"],
        "source_signal_id": row["source_signal_id"],
        "task_id": row["task_id"],
        "effect_class": row["effect_class"],
        "policy_decision": row["policy_decision"],
        "approval_receipt_id": row["approval_receipt_id"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_task_source(
    connection: Any,
    *,
    workspace_id: str,
    source_kind: str,
    source_key: str,
) -> dict[str, Any] | None:
    ensure_workspace_task_sources_schema(connection)
    row = connection.execute(
        """
        SELECT * FROM workspace_task_sources
        WHERE workspace_id = ? AND source_kind = ? AND source_key = ?
        """,
        (workspace_id, source_kind, source_key),
    ).fetchone()
    return _row_to_record(row) if row is not None else None


def create_or_reuse_task_source(
    connection: Any,
    *,
    workspace_id: str,
    source_kind: str,
    source_key: str,
    task_id: str,
    source_signal_id: str | None = None,
    effect_class: str | None = None,
    policy_decision: str | None = None,
    approval_receipt_id: str | None = None,
) -> dict[str, Any]:
    """Atomically create the link, or reuse it if the dedupe key already exists.

    A repeated observation for the same (workspace_id, source_kind, source_key)
    must never spawn a second task: the existing link/task is reused as-is,
    even if the caller passed a different task_id for this call.
    """
    if not workspace_id:
        raise ValueError("workspace_id is required")
    if not source_kind:
        raise ValueError("source_kind is required")
    if not source_key:
        raise ValueError("source_key is required")
    if not task_id:
        raise ValueError("task_id is required")

    ensure_workspace_task_sources_schema(connection)
    now = _utc_now_iso()
    source_id = f"task_source_{uuid.uuid4().hex}"
    try:
        connection.execute(
            """
            INSERT INTO workspace_task_sources (
                source_id, workspace_id, source_kind, source_key, source_signal_id,
                task_id, effect_class, policy_decision, approval_receipt_id,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_id, workspace_id, source_kind, source_key, source_signal_id,
                task_id, effect_class, policy_decision, approval_receipt_id,
                now, now,
            ),
        )
        connection.commit()
    except sqlite3.IntegrityError:
        connection.rollback()
        existing = get_task_source(
            connection,
            workspace_id=workspace_id,
            source_kind=source_kind,
            source_key=source_key,
        )
        if existing is None:
            raise
        return existing
    return get_task_source(
        connection,
        workspace_id=workspace_id,
        source_kind=source_kind,
        source_key=source_key,
    )  # type: ignore[return-value]


__all__ = [
    "ensure_workspace_task_sources_schema",
    "get_task_source",
    "create_or_reuse_task_source",
]
