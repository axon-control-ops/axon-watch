"""Versioned, operator-only routes for the opt-in Axon Bridge slice."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.bridge import service, store
from app.bridge.permissions import require_bridge_permission

router = APIRouter(tags=["bridge"])
_PREFIX = "/api/bridge/v1/workspaces/{workspace_id}"


class BridgeDispatchRequest(BaseModel):
    body: str = Field(min_length=1, max_length=8_000)
    idempotency_key: str = Field(min_length=8, max_length=160)
    task_id: str | None = Field(default=None, max_length=160)
    target_class: str = "axon_managed_claude"
    required_capabilities: list[str] = Field(default_factory=list, max_length=16)


class BridgeParticipantRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=32)


class BridgeMessageRequest(BaseModel):
    from_agent_instance_id: str = Field(min_length=8, max_length=160)
    to_agent_instance_id: str = Field(min_length=8, max_length=160)
    body: str = Field(min_length=1, max_length=8_000)
    idempotency_key: str = Field(min_length=8, max_length=160)
    about_path: str | None = Field(default=None, max_length=500)
    required_capabilities: list[str] = Field(default_factory=list, max_length=16)


def _capabilities(items: list[str]) -> list[str]:
    cleaned = list(dict.fromkeys(str(item).strip() for item in items if str(item).strip()))
    if len(cleaned) > 16 or any(len(item) > 120 for item in cleaned):
        raise HTTPException(status_code=422, detail="required_capabilities contains an invalid item")
    return cleaned


def _operator(request: Request, workspace_id: str, action: str) -> str:
    return require_bridge_permission(request, workspace_id=workspace_id, action=action)


@router.get(_PREFIX + "/health")
def bridge_health(workspace_id: str, request: Request) -> dict[str, Any]:
    _operator(request, workspace_id, "view")
    snapshot = store.workspace_snapshot(workspace_id)
    return {
        "workspace_id": workspace_id,
        "enabled": True,
        "new_managed_claude_dispatch": "configured; runtime availability is checked at dispatch",
        "existing_ide_claude": snapshot["ide_claude"],
        "chatgpt_class": snapshot.get("chatgpt_class"),
        "new_managed_codex_dispatch": (
            "bound Codex slots receive Axon-bus offers; chatgpt.com is not connected"
        ),
    }


@router.get(_PREFIX)
def bridge_snapshot(workspace_id: str, request: Request) -> dict[str, Any]:
    _operator(request, workspace_id, "view")
    return store.workspace_snapshot(workspace_id)


@router.get(_PREFIX + "/assignment-readiness/{provider}")
def bridge_assignment_readiness(
    workspace_id: str, provider: str, request: Request
) -> dict[str, object]:
    _operator(request, workspace_id, "view")
    return service.assignment_readiness(workspace_id=workspace_id, provider=provider.strip().lower())


@router.get(_PREFIX + "/deliveries/{message_id}")
def bridge_delivery(
    workspace_id: str, message_id: str, request: Request
) -> dict[str, Any]:
    _operator(request, workspace_id, "view")
    try:
        return store.delivery_snapshot(workspace_id=workspace_id, message_id=message_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="delivery not found") from exc


@router.post(_PREFIX + "/dispatch")
def bridge_dispatch(
    workspace_id: str, body: BridgeDispatchRequest, request: Request
) -> dict[str, object]:
    actor = _operator(request, workspace_id, "dispatch")
    if body.target_class != "axon_managed_claude":
        raise HTTPException(
            status_code=422, detail="only axon_managed_claude is available"
        )
    if not body.body.strip() or not body.idempotency_key.strip():
        raise HTTPException(
            status_code=422,
            detail="body and idempotency_key must not be blank",
        )
    try:
        return service.dispatch_new_claude_run(
            workspace_id=workspace_id,
            body=body.body.strip(),
            idempotency_key=body.idempotency_key.strip(),
            actor=actor,
            task_id=(body.task_id or "").strip() or None,
            required_capabilities=_capabilities(body.required_capabilities),
        )
    except service.BridgeAssignmentUnavailable as exc:
        raise HTTPException(status_code=409, detail=exc.projection) from exc
    except store.BridgeIdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except store.BridgeValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        # Do not reveal another workspace's task through this route.
        raise HTTPException(status_code=404, detail="task not found") from exc


@router.post(_PREFIX + "/participants")
def bridge_bind_participant(
    workspace_id: str, body: BridgeParticipantRequest, request: Request
) -> dict[str, object]:
    actor = _operator(request, workspace_id, "dispatch")
    try:
        return service.bind_participant(
            workspace_id=workspace_id,
            provider=body.provider.strip(),
            actor=actor,
        )
    except store.BridgeValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(_PREFIX + "/messages")
def bridge_send_message(
    workspace_id: str, body: BridgeMessageRequest, request: Request
) -> dict[str, object]:
    actor = _operator(request, workspace_id, "dispatch")
    if not body.body.strip() or not body.idempotency_key.strip():
        raise HTTPException(
            status_code=422,
            detail="body and idempotency_key must not be blank",
        )
    try:
        return service.dispatch_slot_message(
            workspace_id=workspace_id,
            from_agent_instance_id=body.from_agent_instance_id.strip(),
            to_agent_instance_id=body.to_agent_instance_id.strip(),
            body=body.body.strip(),
            idempotency_key=body.idempotency_key.strip(),
            actor=actor,
            about_path=(body.about_path or "").strip() or None,
            required_capabilities=_capabilities(body.required_capabilities),
        )
    except service.BridgeAssignmentUnavailable as exc:
        raise HTTPException(status_code=409, detail=exc.projection) from exc
    except store.BridgeIdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except store.BridgeValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="agent not found") from exc
