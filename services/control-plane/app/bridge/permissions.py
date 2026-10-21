"""Server-only authorization boundary for every Bridge operation."""

from __future__ import annotations

import os

from fastapi import HTTPException, Request

from app.auth.middleware import resolve_mutating_identity
from app.auth.settings import is_remotely_reachable
from app.workspace_project_bindings import get_workspace_project_binding


def bridge_enabled() -> bool:
    return os.environ.get("AXON_WATCH_BRIDGE_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def enabled_workspace_ids() -> frozenset[str]:
    return frozenset(
        item.strip()
        for item in os.environ.get("AXON_WATCH_BRIDGE_WORKSPACE_IDS", "").split(",")
        if item.strip()
    )


def require_bridge_permission(
    request: Request, *, workspace_id: str, action: str
) -> str:
    """Authorize a real desktop/token operator for one enabled bound workspace.

    This intentionally re-resolves identity because the general middleware does
    not authenticate ordinary GET requests.  Bridge has no anonymous or
    loopback compatibility mode.
    """
    del action  # v1 has one local operator capability set; keep action explicit for future grants.
    if not bridge_enabled():
        raise HTTPException(status_code=503, detail="Axon Bridge is disabled")
    if is_remotely_reachable():
        raise HTTPException(
            status_code=503,
            detail="Axon Bridge is available only on an explicitly local operator deployment",
        )
    identity, _error = resolve_mutating_identity(request)
    if identity not in {"operator", "desktop_session"}:
        raise HTTPException(
            status_code=401,
            detail="Bridge requires an authenticated operator session",
        )
    workspace = workspace_id.strip()
    # Check grants only after authentication so anonymous callers cannot use
    # different 401/404 responses to enumerate configured workspaces.
    if (
        not workspace
        or workspace not in enabled_workspace_ids()
        or get_workspace_project_binding(workspace) is None
    ):
        raise HTTPException(status_code=404, detail="workspace not found")
    return identity
