"""Durable SQLite projection for local Axon Bridge deliveries."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any
from uuid import uuid4

from app.bridge.db import (
    BridgeIdempotencyConflict,
    BridgeValidationError,
    _connection,
    _event,
    _managed_connection,
    _now,
    ensure_schema,
)
from app.persistence import task_store


def queue_claude_delivery(
    *,
    workspace_id: str,
    body: str,
    idempotency_key: str,
    actor: str,
    task_id: str | None = None,
) -> dict[str, Any]:
    body = str(body or "").strip()
    idempotency_key = str(idempotency_key or "").strip()
    if not body:
        raise BridgeValidationError("body must not be blank")
    if not idempotency_key:
        raise BridgeValidationError("idempotency_key must not be blank")
    with _managed_connection() as connection:
        ensure_schema(connection)
        # Serialize idempotency lookup and insert. SQLite's UNIQUE key remains
        # the backstop, while this avoids a concurrent caller reaching runtime.
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            """
            SELECT m.message_id, m.body, COALESCE(link.task_id, '') AS task_id
            FROM bridge_messages AS m
            LEFT JOIN bridge_deliveries AS d
              ON d.message_id = m.message_id AND d.workspace_id = m.workspace_id
            LEFT JOIN bridge_task_links AS link
              ON link.delivery_id = d.delivery_id AND link.workspace_id = d.workspace_id
            WHERE m.workspace_id = ? AND m.idempotency_key = ?
            """,
            (workspace_id, idempotency_key),
        ).fetchone()
        if existing:
            if str(existing["body"]) != body or str(existing["task_id"] or "") != str(
                task_id or ""
            ):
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
        now = _now()
        conversation_id = f"bridge_conversation_{uuid4().hex}"
        message_id = f"bridge_message_{uuid4().hex}"
        agent_id = f"bridge_agent_{uuid4().hex}"
        delivery_id = f"bridge_delivery_{uuid4().hex}"
        connection.execute(
            "INSERT INTO bridge_conversations VALUES (?, ?, ?, ?)",
            (conversation_id, workspace_id, None, now),
        )
        connection.execute(
            """
            INSERT INTO bridge_agent_instances (
              agent_instance_id, workspace_id, provider, connection_class, run_id, state,
              last_seen_at, created_at, is_slot
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                agent_id,
                workspace_id,
                "claude",
                "axon_managed",
                None,
                "queued",
                None,
                now,
            ),
        )
        connection.execute(
            """
            INSERT INTO bridge_messages (
              message_id, workspace_id, conversation_id, sender_principal, body, causation_id,
              idempotency_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                workspace_id,
                conversation_id,
                actor,
                body,
                None,
                idempotency_key,
                now,
            ),
        )
        connection.execute(
            "INSERT INTO bridge_deliveries (delivery_id, workspace_id, message_id, agent_instance_id, status, attempt_count, provider_receipt_id, error_class, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                delivery_id,
                workspace_id,
                message_id,
                agent_id,
                "queued",
                0,
                None,
                None,
                now,
                now,
            ),
        )
        if task_id:
            task = connection.execute(
                "SELECT task_id FROM workspace_tasks WHERE task_id = ? AND workspace_id = ?",
                (task_id, workspace_id),
            ).fetchone()
            if task is None:
                connection.rollback()
                raise ValueError("task not found")
            connection.execute(
                "INSERT INTO bridge_task_links VALUES (?, ?, ?, ?, ?, ?)",
                (
                    f"bridge_task_link_{uuid4().hex}",
                    workspace_id,
                    task_id,
                    delivery_id,
                    None,
                    now,
                ),
            )
        _event(
            connection,
            workspace_id=workspace_id,
            event_type="delivery_queued",
            actor=actor,
            causation_id=message_id,
            metadata={
                "delivery_id": delivery_id,
                "target_class": "axon_managed_claude",
            },
        )
        connection.commit()
        return delivery_snapshot(
            workspace_id=workspace_id, message_id=message_id, connection=connection
        )


def claim_delivery(*, workspace_id: str, delivery_id: str) -> bool:
    """Atomically claim a queued delivery once; a crash remains explicitly unknown."""
    with _managed_connection() as connection:
        ensure_schema(connection)
        now = _now()
        lease = f"bridge_lease_{uuid4().hex}"
        expires = (
            (datetime.now(timezone.utc) + timedelta(minutes=15))
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        cursor = connection.execute(
            "UPDATE bridge_deliveries SET status = 'offered', lease_token = ?, lease_expires_at = ?, attempt_count = attempt_count + 1, updated_at = ? WHERE delivery_id = ? AND workspace_id = ? AND status = 'queued'",
            (lease, expires, now, delivery_id, workspace_id),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            return False
        row = connection.execute(
            "SELECT message_id FROM bridge_deliveries WHERE delivery_id = ? AND workspace_id = ?",
            (delivery_id, workspace_id),
        ).fetchone()
        assert row is not None
        _event(
            connection,
            workspace_id=workspace_id,
            event_type="delivery_offered",
            actor="bridge",
            causation_id=str(row["message_id"]),
            metadata={"delivery_id": delivery_id},
        )
        connection.commit()
        return True


def update_delivery(
    *,
    workspace_id: str,
    delivery_id: str,
    status: str,
    provider_receipt_id: str | None = None,
    error_class: str | None = None,
    response_content: str | None = None,
    actor: str = "bridge",
) -> None:
    with _managed_connection() as connection:
        ensure_schema(connection)
        row = connection.execute(
            "SELECT message_id FROM bridge_deliveries WHERE delivery_id = ? AND workspace_id = ?",
            (delivery_id, workspace_id),
        ).fetchone()
        if row is None:
            raise ValueError("delivery not found")
        connection.execute(
            "UPDATE bridge_deliveries SET status = ?, provider_receipt_id = ?, error_class = ?, response_content = COALESCE(?, response_content), lease_token = NULL, lease_expires_at = NULL, updated_at = ? WHERE delivery_id = ? AND workspace_id = ?",
            (
                status,
                provider_receipt_id,
                error_class,
                response_content,
                _now(),
                delivery_id,
                workspace_id,
            ),
        )
        next_state = "completed" if status in {"responded", "failed"} else status
        connection.execute(
            """
            UPDATE bridge_agent_instances
            SET state = CASE WHEN is_slot = 1 THEN 'bound' ELSE ? END, last_seen_at = ?
            WHERE agent_instance_id = (
              SELECT agent_instance_id FROM bridge_deliveries
              WHERE delivery_id = ? AND workspace_id = ?
            )
            """,
            (next_state, _now(), delivery_id, workspace_id),
        )
        _event(
            connection,
            workspace_id=workspace_id,
            event_type=f"delivery_{status}",
            actor=actor,
            causation_id=str(row["message_id"]),
            metadata={"delivery_id": delivery_id},
        )
        connection.commit()


def record_agent_response(*, workspace_id: str, delivery_id: str, content: str) -> None:
    """Persist the response as its own causal Bridge message, never as an IDE receipt."""
    with _managed_connection() as connection:
        ensure_schema(connection)
        row = connection.execute(
            "SELECT m.message_id, m.conversation_id FROM bridge_deliveries d JOIN bridge_messages m ON m.message_id = d.message_id AND m.workspace_id = d.workspace_id WHERE d.delivery_id = ? AND d.workspace_id = ?",
            (delivery_id, workspace_id),
        ).fetchone()
        if row is None:
            raise ValueError("delivery not found")
        message_id = f"bridge_message_{uuid4().hex}"
        connection.execute(
            """
            INSERT INTO bridge_messages (
              message_id, workspace_id, conversation_id, sender_principal, body, causation_id,
              idempotency_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                workspace_id,
                str(row["conversation_id"]),
                "bridge_worker",
                content,
                str(row["message_id"]),
                f"response:{delivery_id}",
                _now(),
            ),
        )
        _event(
            connection,
            workspace_id=workspace_id,
            event_type="agent_responded",
            actor="bridge_worker",
            causation_id=str(row["message_id"]),
            metadata={"delivery_id": delivery_id},
        )
        # The response and its delivery state change are one durable unit. The
        # agent reply itself is the evidence for `responded`; it is not an ack.
        connection.execute(
            """
            UPDATE bridge_deliveries
            SET status = 'responded', response_content = ?, lease_token = NULL,
                lease_expires_at = NULL, updated_at = ?
            WHERE delivery_id = ? AND workspace_id = ?
            """,
            (content, _now(), delivery_id, workspace_id),
        )
        connection.execute(
            """
            UPDATE bridge_agent_instances
            SET state = CASE WHEN is_slot = 1 THEN 'bound' ELSE 'completed' END,
                last_seen_at = ?
            WHERE agent_instance_id = (
              SELECT agent_instance_id
              FROM bridge_deliveries
              WHERE delivery_id = ? AND workspace_id = ?
            )
            """,
            (_now(), delivery_id, workspace_id),
        )
        _event(
            connection,
            workspace_id=workspace_id,
            event_type="delivery_responded",
            actor="bridge_worker",
            causation_id=str(row["message_id"]),
            metadata={"delivery_id": delivery_id},
        )
        connection.commit()


def delivery_snapshot(
    *, workspace_id: str, message_id: str, connection: Any | None = None
) -> dict[str, Any]:
    owns = connection is None
    if owns:
        connection = _connection()
    try:
        if owns:
            ensure_schema(connection)
        row = connection.execute(
            """SELECT m.message_id, m.created_at AS message_created_at, m.sender_provider, m.sender_agent_instance_id, m.target_provider, m.target_agent_instance_id, m.about_path, d.delivery_id, d.status, d.attempt_count, d.provider_receipt_id, d.error_class, d.response_content, d.updated_at, a.agent_instance_id, a.provider, a.connection_class, a.state FROM bridge_messages m JOIN bridge_deliveries d ON d.message_id = m.message_id AND d.workspace_id = m.workspace_id JOIN bridge_agent_instances a ON a.agent_instance_id = d.agent_instance_id AND a.workspace_id = d.workspace_id WHERE m.workspace_id = ? AND m.message_id = ?""",
            (workspace_id, message_id),
        ).fetchone()
        if row is None:
            raise ValueError("delivery not found")
        return dict(row)
    finally:
        if owns:
            connection.close()


def workspace_snapshot(workspace_id: str) -> dict[str, Any]:
    from app.bridge.collaboration import collaboration_snapshot
    from app.bridge.projections import (
        git_command_center,
        github_operations,
        morning_brief,
        safety_ledger_diagnostics,
        semi_autonomy_policy,
    )

    with _managed_connection() as connection:
        ensure_schema(connection)
        # A process can die between provider offer and receipt.  We do not retry
        # automatically because provider execution is not idempotently proven.
        expired_offers = connection.execute(
            """
            SELECT delivery_id, message_id, agent_instance_id
            FROM bridge_deliveries
            WHERE workspace_id = ? AND status = 'offered'
              AND lease_expires_at IS NOT NULL AND lease_expires_at < ?
            """,
            (workspace_id, _now()),
        ).fetchall()
        for offer in expired_offers:
            now = _now()
            connection.execute(
                """
                UPDATE bridge_deliveries
                SET status = 'acknowledgement_unknown',
                    error_class = 'control_plane_restarted_or_interrupted',
                    lease_token = NULL, lease_expires_at = NULL, updated_at = ?
                WHERE delivery_id = ? AND workspace_id = ? AND status = 'offered'
                """,
                (now, str(offer["delivery_id"]), workspace_id),
            )
            connection.execute(
                """
                UPDATE bridge_agent_instances
                SET state = 'acknowledgement_unknown', last_seen_at = ?
                WHERE agent_instance_id = ? AND workspace_id = ?
                """,
                (now, str(offer["agent_instance_id"]), workspace_id),
            )
            _event(
                connection,
                workspace_id=workspace_id,
                event_type="delivery_acknowledgement_unknown",
                actor="bridge",
                causation_id=str(offer["message_id"]),
                metadata={"delivery_id": str(offer["delivery_id"])},
            )
        connection.commit()
        agents = [
            dict(row)
            for row in connection.execute(
                "SELECT agent_instance_id, provider, connection_class, state, last_seen_at, run_id, is_slot FROM bridge_agent_instances WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 30",
                (workspace_id,),
            ).fetchall()
        ]
        for agent in agents:
            agent["is_slot"] = bool(agent.get("is_slot"))
        deliveries = [
            dict(row)
            for row in connection.execute(
                "SELECT d.delivery_id, d.message_id, d.status, d.attempt_count, d.provider_receipt_id, d.error_class, d.response_content, d.updated_at, a.connection_class, a.provider FROM bridge_deliveries d JOIN bridge_agent_instances a ON a.agent_instance_id = d.agent_instance_id AND a.workspace_id = d.workspace_id WHERE d.workspace_id = ? ORDER BY d.updated_at DESC LIMIT 30",
                (workspace_id,),
            ).fetchall()
        ]
        events = [
            dict(row)
            for row in connection.execute(
                "SELECT sequence, event_type, actor, causation_id, metadata_json, created_at FROM bridge_events WHERE workspace_id = ? ORDER BY sequence DESC LIMIT 60",
                (workspace_id,),
            ).fetchall()
        ]
        for event in events:
            event["metadata"] = json.loads(event.pop("metadata_json"))
        tasks = [
            {
                "task_id": str(task["task_id"]),
                "goal": str(task["goal"]),
                "status": str(task["status"]),
                "owner_role": str(task["owner_role"] or ""),
                "lease_holder": str(task["lease_holder"] or "") or None,
                "lease_expires_at": task["lease_expires_at"],
                "dependencies": list(task.get("dependencies") or []),
                "attempt_budget": int(task.get("attempt_budget") or 0),
                "attempts_used": int(task.get("attempts_used") or 0),
                "updated_at": task.get("updated_at"),
            }
            for task in task_store.list_tasks(workspace_id=workspace_id, limit=50)
        ]
        collaboration = collaboration_snapshot(connection, workspace_id)
        snapshot = {
            "workspace_id": workspace_id,
            "enabled": True,
            "connections": agents,
            "deliveries": deliveries,
            "events": events,
            "tasks": tasks,
            "ide_claude": {
                "state": "unconnected",
                "detail": "No verified Axon connector to existing Claude IDE sessions.",
            },
            **collaboration,
        }
        snapshot["git_command_center"] = git_command_center(workspace_id)
        snapshot["morning_brief"] = morning_brief(
            workspace_id=workspace_id,
            participants=list(collaboration.get("participants") or []),
            tasks=tasks,
            deliveries=deliveries,
            events=events,
            conversation=list(collaboration.get("conversation") or []),
            git_projection=snapshot["git_command_center"],
        )
        snapshot["github_operations"] = github_operations(workspace_id)
        snapshot["safety_ledger"] = safety_ledger_diagnostics()
        snapshot["semi_autonomy"] = semi_autonomy_policy()
        return snapshot
