"""Bridge dispatch service. Existing IDE sessions are deliberately excluded."""

from __future__ import annotations

from app.bridge import collaboration, store
from app.bridge.projections import assignment_guard
from app.chat.lane_b_agent import LaneBContext, generate_lane_b_result
from app.persistence import task_store

_RUNTIME = {"claude": "claude_local", "codex": "codex_local"}


class BridgeAssignmentUnavailable(ValueError):
    """A target is visible, but has not proven safe managed-worker readiness."""

    def __init__(self, projection: dict[str, object]) -> None:
        super().__init__(str(projection.get("remediation") or "managed worker is unavailable"))
        self.projection = projection


def assignment_readiness(
    *, workspace_id: str, provider: str, required_capabilities: list[str] | None = None
) -> dict[str, object]:
    snapshot = store.workspace_snapshot(workspace_id)
    return assignment_guard(
        provider=provider,
        required_capabilities=required_capabilities,
        participants=list(snapshot.get("participants") or []),
    )


def require_assignment_ready(
    *, workspace_id: str, provider: str, required_capabilities: list[str] | None = None
) -> dict[str, object]:
    readiness = assignment_readiness(
        workspace_id=workspace_id,
        provider=provider,
        required_capabilities=required_capabilities,
    )
    if not readiness.get("allowed"):
        raise BridgeAssignmentUnavailable(readiness)
    return readiness


def _finish_offered_run(
    *,
    workspace_id: str,
    queued: dict[str, object],
    expected_prefix: str,
    runtime_target: str,
    prompt: str,
) -> dict[str, object]:
    if str(queued["status"]) != "queued" or not store.claim_delivery(
        workspace_id=workspace_id, delivery_id=str(queued["delivery_id"])
    ):
        return {
            **queued,
            "runtime": {
                "runtime_id": "",
                "label": "",
                "content": "Already queued or dispatched for this idempotency key.",
            },
        }
    delivery_id = str(queued["delivery_id"])
    try:
        result = generate_lane_b_result(
            context=LaneBContext(workspace_id=workspace_id, composer_mode="agent"),
            user_prompt=prompt,
            runtime_target=runtime_target,
            execution_access="consultative",
            allow_git_dispatch=False,
        )
    except Exception:  # noqa: BLE001 — preserve a truthful delivery receipt after offer
        store.update_delivery(
            workspace_id=workspace_id,
            delivery_id=delivery_id,
            status="acknowledgement_unknown",
            error_class="runtime_exception_after_offer",
            actor="bridge",
        )
        return {
            **store.delivery_snapshot(
                workspace_id=workspace_id,
                message_id=str(queued["message_id"]),
            ),
            "runtime": {"runtime_id": "", "label": "", "content": ""},
        }
    if not bool(result.get("dispatched")):
        store.update_delivery(
            workspace_id=workspace_id,
            delivery_id=delivery_id,
            status="failed",
            error_class=str(result.get("reason") or "runtime_unavailable")[:160],
            actor="bridge",
        )
    else:
        runtime_id = str(result.get("runtime_id") or "")
        if not runtime_id.startswith(expected_prefix):
            store.update_delivery(
                workspace_id=workspace_id,
                delivery_id=delivery_id,
                status="failed",
                error_class="unexpected_runtime_rejected",
                actor="bridge",
            )
            return {
                **store.delivery_snapshot(
                    workspace_id=workspace_id, message_id=str(queued["message_id"])
                ),
                "runtime": {
                    "runtime_id": runtime_id,
                    "label": str(result.get("runtime_label") or ""),
                    "content": "",
                },
            }
        store.update_delivery(
            workspace_id=workspace_id,
            delivery_id=delivery_id,
            status="transport_accepted",
            actor="bridge",
        )
        if str(result.get("content") or "").strip():
            store.record_agent_response(
                workspace_id=workspace_id,
                delivery_id=delivery_id,
                content=str(result.get("content") or "")[:16000],
            )
    return {
        **store.delivery_snapshot(
            workspace_id=workspace_id, message_id=str(queued["message_id"])
        ),
        "runtime": {
            "runtime_id": str(result.get("runtime_id") or ""),
            "label": str(result.get("runtime_label") or ""),
            "content": str(result.get("content") or ""),
        },
    }


def dispatch_new_claude_run(
    *,
    workspace_id: str,
    body: str,
    idempotency_key: str,
    actor: str,
    task_id: str | None = None,
    required_capabilities: list[str] | None = None,
) -> dict[str, object]:
    # Preserve the existing task-scope contract before reporting managed-worker
    # readiness. A caller must not learn anything about runtime availability by
    # presenting a task outside this workspace.
    if task_id:
        task = task_store.get_task(task_id)
        if task is None or str(task.get("workspace_id") or "") != workspace_id:
            raise ValueError("task not found")
    require_assignment_ready(
        workspace_id=workspace_id,
        provider="claude",
        required_capabilities=required_capabilities,
    )
    queued = store.queue_claude_delivery(
        workspace_id=workspace_id,
        body=body,
        idempotency_key=idempotency_key,
        actor=actor,
        task_id=task_id,
    )
    return _finish_offered_run(
        workspace_id=workspace_id,
        queued=queued,
        expected_prefix="claude",
        runtime_target="claude_local",
        prompt=body,
    )


def bind_participant(
    *, workspace_id: str, provider: str, actor: str
) -> dict[str, object]:
    return collaboration.bind_slot(
        workspace_id=workspace_id, provider=provider, actor=actor
    )


def dispatch_slot_message(
    *,
    workspace_id: str,
    from_agent_instance_id: str,
    to_agent_instance_id: str,
    body: str,
    idempotency_key: str,
    actor: str,
    about_path: str | None = None,
    required_capabilities: list[str] | None = None,
) -> dict[str, object]:
    # Validate untrusted path input before capability readiness, so malformed
    # input remains a 422 rather than leaking a worker's current availability.
    normalized_path = collaboration._normalize_path(about_path)
    snapshot = store.workspace_snapshot(workspace_id)
    target = next(
        (
            participant
            for participant in (snapshot.get("participants") or [])
            if str(participant.get("agent_instance_id") or "") == to_agent_instance_id
        ),
        None,
    )
    if not isinstance(target, dict):
        raise ValueError("agent not found")
    require_assignment_ready(
        workspace_id=workspace_id,
        provider=str(target.get("provider") or ""),
        required_capabilities=required_capabilities,
    )
    queued = collaboration.queue_slot_message(
        workspace_id=workspace_id,
        from_agent_instance_id=from_agent_instance_id,
        to_agent_instance_id=to_agent_instance_id,
        body=body,
        idempotency_key=idempotency_key,
        actor=actor,
        about_path=normalized_path,
    )
    target_provider = str(queued.get("provider") or queued.get("target_provider") or "")
    runtime_target = _RUNTIME.get(target_provider)
    if runtime_target is None:
        store.update_delivery(
            workspace_id=workspace_id,
            delivery_id=str(queued["delivery_id"]),
            status="failed",
            error_class="unsupported_target_provider",
            actor="bridge",
        )
        return {
            **store.delivery_snapshot(
                workspace_id=workspace_id, message_id=str(queued["message_id"])
            ),
            "runtime": {"runtime_id": "", "label": "", "content": ""},
        }
    prompt = collaboration.slot_handoff_prompt(
        from_provider=str(queued.get("sender_provider") or "agent"),
        from_agent_instance_id=from_agent_instance_id,
        body=body,
        about_path=normalized_path,
    )
    return _finish_offered_run(
        workspace_id=workspace_id,
        queued=queued,
        expected_prefix=target_provider,
        runtime_target=runtime_target,
        prompt=prompt,
    )
