"""Bound slots, Axon-bus messages, path attribution, and commit refusal."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.bridge.db import (
    BridgeIdempotencyConflict,
    BridgeValidationError,
    _event,
    _managed_connection,
    _now,
    ensure_schema,
)
from app.bridge.store import delivery_snapshot
from app.chat.workspace_git import (
    collect_changed_paths,
    git_status,
    git_working_tree_is_clean,
    run_git,
)
from app.persistence import task_store

SLOT_PROVIDERS = frozenset({"claude", "codex"})
RECEIPT_STATES = (
    "queued",
    "offered",
    "transport_accepted",
    "agent_acknowledged",
    "responded",
    "failed",
    "expired",
    "cancelled",
    "acknowledgement_unknown",
)


def _normalize_path(path: str | None) -> str | None:
    raw = str(path or "").strip().replace("\\", "/")
    if not raw:
        return None
    if raw.startswith("/") or raw.startswith("~") or ".." in raw.split("/"):
        raise BridgeValidationError("about_path must be a relative workspace path")
    return raw[:500]


def bind_slot(*, workspace_id: str, provider: str, actor: str) -> dict[str, Any]:
    provider = str(provider or "").strip().lower()
    if provider not in SLOT_PROVIDERS:
        raise BridgeValidationError("provider must be claude or codex")
    with _managed_connection() as connection:
        ensure_schema(connection)
        existing = connection.execute(
            """
            SELECT agent_instance_id, provider, connection_class, state, last_seen_at, run_id, is_slot
            FROM bridge_agent_instances
            WHERE workspace_id = ? AND provider = ? AND connection_class = 'axon_managed'
              AND is_slot = 1
            ORDER BY created_at DESC LIMIT 1
            """,
            (workspace_id, provider),
        ).fetchone()
        if existing:
            row = dict(existing)
            row["is_slot"] = True
            return row
        now = _now()
        agent_id = f"bridge_agent_{uuid4().hex}"
        connection.execute(
            """
            INSERT INTO bridge_agent_instances
              (agent_instance_id, workspace_id, provider, connection_class, run_id, state,
               last_seen_at, created_at, is_slot)
            VALUES (?, ?, ?, 'axon_managed', NULL, 'bound', NULL, ?, 1)
            """,
            (agent_id, workspace_id, provider, now),
        )
        _event(
            connection,
            workspace_id=workspace_id,
            event_type="participant_bound",
            actor=actor,
            causation_id=agent_id,
            metadata={"provider": provider, "connection_class": "axon_managed"},
        )
        connection.commit()
        return {
            "agent_instance_id": agent_id,
            "provider": provider,
            "connection_class": "axon_managed",
            "state": "bound",
            "last_seen_at": None,
            "run_id": None,
            "is_slot": True,
        }


def _agent_in_workspace(connection: Any, workspace_id: str, agent_id: str) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT agent_instance_id, provider, connection_class, state, is_slot
        FROM bridge_agent_instances
        WHERE workspace_id = ? AND agent_instance_id = ?
        """,
        (workspace_id, agent_id),
    ).fetchone()
    return dict(row) if row else None


def _record_touch(
    connection: Any,
    *,
    workspace_id: str,
    path: str,
    agent_instance_id: str,
    provider: str,
    kind: str,
    message_id: str | None,
) -> None:
    connection.execute(
        """
        INSERT INTO bridge_path_touches
          (touch_id, workspace_id, path, agent_instance_id, provider, kind,
           message_id, run_id, task_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
        """,
        (
            f"bridge_touch_{uuid4().hex}",
            workspace_id,
            path,
            agent_instance_id,
            provider,
            kind,
            message_id,
            _now(),
        ),
    )


def queue_slot_message(
    *,
    workspace_id: str,
    from_agent_instance_id: str,
    to_agent_instance_id: str,
    body: str,
    idempotency_key: str,
    actor: str,
    about_path: str | None = None,
) -> dict[str, Any]:
    body = str(body or "").strip()
    idempotency_key = str(idempotency_key or "").strip()
    from_id = str(from_agent_instance_id or "").strip()
    to_id = str(to_agent_instance_id or "").strip()
    path = _normalize_path(about_path)
    if not body:
        raise BridgeValidationError("body must not be blank")
    if not idempotency_key:
        raise BridgeValidationError("idempotency_key must not be blank")
    if not from_id or not to_id:
        raise BridgeValidationError("from and to agent instance ids are required")
    if from_id == to_id:
        raise BridgeValidationError("sender and target must be different agents")
    with _managed_connection() as connection:
        ensure_schema(connection)
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            """
            SELECT message_id, body, sender_agent_instance_id, target_agent_instance_id,
                   COALESCE(about_path, '') AS about_path
            FROM bridge_messages
            WHERE workspace_id = ? AND idempotency_key = ?
            """,
            (workspace_id, idempotency_key),
        ).fetchone()
        if existing:
            same = (
                str(existing["body"]) == body
                and str(existing["sender_agent_instance_id"] or "") == from_id
                and str(existing["target_agent_instance_id"] or "") == to_id
                and str(existing["about_path"] or "") == str(path or "")
            )
            if not same:
                raise BridgeIdempotencyConflict(
                    "idempotency key conflicts with an earlier Bridge request"
                )
            snapshot = delivery_snapshot(
                workspace_id=workspace_id,
                message_id=str(existing["message_id"]),
                connection=connection,
            )
            connection.rollback()
            return snapshot
        sender = _agent_in_workspace(connection, workspace_id, from_id)
        target = _agent_in_workspace(connection, workspace_id, to_id)
        if sender is None or target is None:
            connection.rollback()
            raise ValueError("agent not found")
        if str(sender["provider"]) not in SLOT_PROVIDERS or str(target["provider"]) not in SLOT_PROVIDERS:
            connection.rollback()
            raise BridgeValidationError("only claude and codex participants can talk on the bus")
        now = _now()
        conversation_id = f"bridge_conversation_{workspace_id}"
        connection.execute(
            "INSERT OR IGNORE INTO bridge_conversations VALUES (?, ?, ?, ?)",
            (conversation_id, workspace_id, None, now),
        )
        message_id = f"bridge_message_{uuid4().hex}"
        delivery_id = f"bridge_delivery_{uuid4().hex}"
        connection.execute(
            """
            INSERT INTO bridge_messages (
              message_id, workspace_id, conversation_id, sender_principal, body, causation_id,
              idempotency_key, created_at, sender_provider, sender_agent_instance_id,
              target_provider, target_agent_instance_id, about_path
            ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                workspace_id,
                conversation_id,
                actor,
                body,
                idempotency_key,
                now,
                str(sender["provider"]),
                from_id,
                str(target["provider"]),
                to_id,
                path,
            ),
        )
        connection.execute(
            """
            INSERT INTO bridge_deliveries (
              delivery_id, workspace_id, message_id, agent_instance_id, status, attempt_count,
              provider_receipt_id, error_class, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'queued', 0, NULL, NULL, ?, ?)
            """,
            (delivery_id, workspace_id, message_id, to_id, now, now),
        )
        if path:
            _record_touch(
                connection,
                workspace_id=workspace_id,
                path=path,
                agent_instance_id=from_id,
                provider=str(sender["provider"]),
                kind="discussed",
                message_id=message_id,
            )
        _event(
            connection,
            workspace_id=workspace_id,
            event_type="delivery_queued",
            actor=actor,
            causation_id=message_id,
            metadata={
                "delivery_id": delivery_id,
                "target_class": f"axon_managed_{target['provider']}",
                "from_agent_instance_id": from_id,
                "to_agent_instance_id": to_id,
            },
        )
        connection.commit()
        return delivery_snapshot(
            workspace_id=workspace_id, message_id=message_id, connection=connection
        )


def slot_handoff_prompt(
    *,
    from_provider: str,
    from_agent_instance_id: str,
    body: str,
    about_path: str | None,
) -> str:
    path_line = f"About path: {about_path}" if about_path else "About path: (none)"
    return "\n".join(
        [
            "Axon Bridge consultative handoff. Do not commit. Do not modify git.",
            f"From: {from_provider} agent {from_agent_instance_id}",
            path_line,
            body,
            "Reply to Axon only. Do not use Claude ListAgents/SendMessage or any other provider inbox.",
        ]
    )


def commit_gate(workspace_id: str, *, about_path: str | None = None) -> dict[str, Any]:
    reasons = [
        "consultative_run",
        "no_operator_approval",
        "bridge_does_not_commit",
    ]
    status = git_status(workspace_id)
    dirty_paths: list[str] = []
    branch = ""
    if status.success:
        branch = next(
            (line[2:].strip() for line in status.output.splitlines() if line.startswith("##")),
            "",
        )
        if not git_working_tree_is_clean(status.output):
            reasons.append("working_tree_dirty")
            try:
                dirty_paths = collect_changed_paths(workspace_id)[:40]
            except (OSError, ValueError):
                dirty_paths = []
    else:
        reasons.append("git_unavailable")
    path = None
    try:
        path = _normalize_path(about_path)
    except BridgeValidationError:
        path = None
    leased_conflicts: list[str] = []
    if path:
        for task in task_store.list_tasks(workspace_id=workspace_id, limit=50):
            if str(task.get("status") or "") != "leased":
                continue
            for exclusive in task.get("exclusive_paths") or []:
                token = str(exclusive).strip().replace("\\", "/")
                if not token:
                    continue
                if path == token or path.startswith(token.rstrip("/") + "/"):
                    leased_conflicts.append(str(task.get("task_id") or ""))
        if leased_conflicts:
            reasons.append("path_conflict")
    git_log: list[str] = []
    if path and status.success:
        history = run_git(
            workspace_id,
            ["git", "log", "-n", "8", "--pretty=format:%h%x09%an%x09%s", "--", path],
        )
        if history.success:
            git_log = [line for line in history.output.splitlines() if line.strip()][:8]
    return {
        "can_commit": False,
        "commit_now": False,
        "reasons": list(dict.fromkeys(reasons)),
        "detail": "Bridge consultative runs must not commit. Use the workspace git tools only after operator approval.",
        "branch": branch,
        "dirty_paths": dirty_paths,
        "path_conflicts": leased_conflicts,
        "git_log": git_log,
        "git_ok": status.success,
    }


def collaboration_snapshot(connection: Any, workspace_id: str) -> dict[str, Any]:
    participants = [
        {**dict(row), "is_slot": True}
        for row in connection.execute(
            """
            SELECT agent_instance_id, provider, connection_class, state, last_seen_at, run_id, is_slot
            FROM bridge_agent_instances
            WHERE workspace_id = ? AND is_slot = 1
            ORDER BY provider ASC
            """,
            (workspace_id,),
        ).fetchall()
    ]
    conversation = [
        dict(row)
        for row in connection.execute(
            """
            SELECT m.message_id, m.body, m.sender_principal, m.sender_provider,
                   m.sender_agent_instance_id, m.target_provider, m.target_agent_instance_id,
                   m.about_path, m.created_at, d.delivery_id, d.status, d.response_content
            FROM bridge_messages m
            LEFT JOIN bridge_deliveries d
              ON d.message_id = m.message_id AND d.workspace_id = m.workspace_id
            WHERE m.workspace_id = ?
              AND m.sender_agent_instance_id IS NOT NULL
            ORDER BY m.created_at DESC
            LIMIT 40
            """,
            (workspace_id,),
        ).fetchall()
    ]
    path_touches = [
        dict(row)
        for row in connection.execute(
            """
            SELECT touch_id, path, agent_instance_id, provider, kind, message_id, created_at
            FROM bridge_path_touches
            WHERE workspace_id = ?
            ORDER BY created_at DESC
            LIMIT 40
            """,
            (workspace_id,),
        ).fetchall()
    ]
    return {
        "participants": participants,
        "conversation": conversation,
        "path_touches": path_touches,
        "commit_gate": commit_gate(workspace_id),
        "receipt_states": list(RECEIPT_STATES),
        "chatgpt_class": {
            "state": "codex_runtime_only",
            "detail": "ChatGPT-class participants are the Codex runtime when Codex uses ChatGPT auth. chatgpt.com is not connected.",
        },
    }
