"""Read-only operating projections for the local Axon Bridge command centre.

These projections deliberately do not create a second task, delivery, or git
state machine.  They turn the existing Bridge event log, task ledger, runtime
catalogue and local git facts into an operator-facing morning brief.  Every
field carries a source/freshness hint so an empty or unavailable integration is
not mistaken for a healthy team.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import stat
import subprocess
from typing import Any, Iterable
from urllib.parse import urlparse

from app.cli_runtime.catalog_snapshot import runtime_status_snapshot
from app.cli_runtime.mcp_registry import mcp_tools_for_composer_mode
from app.workspace_project_bindings import get_workspace_project_binding

_BASELINE_CAPABILITIES = ("workspace_files.read", "runtime.status")
_TERMINAL_TASK_STATES = frozenset({"completed", "failed", "cancelled"})
_BLOCKED_TASK_STATES = frozenset({"open", "leased"})
_IMPORT_RE = re.compile(
    r"(?:from\s+|import\s*\(?\s*|require\s*\()(['\"])(?P<path>\.{1,2}/[^'\"]+)\1"
)
_SOURCE_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".py")


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _runtime_by_family() -> tuple[dict[str, dict[str, Any]], str | None]:
    """Return only cached/stale-safe runtime facts; never block the briefing."""
    try:
        snapshot = runtime_status_snapshot(allow_stale=True)
    except Exception:  # noqa: BLE001 - briefing must show degradation, not 500
        return {}, None
    records = [*list(snapshot.get("local") or []), *list(snapshot.get("cloud") or [])]
    by_family: dict[str, dict[str, Any]] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        family = str(record.get("family") or "").strip().lower()
        if family and family not in by_family:
            by_family[family] = record
    updated_at = str(snapshot.get("updated_at") or "").strip() or None
    return by_family, updated_at


def _mcp_capabilities() -> tuple[set[str], str | None]:
    try:
        registry = mcp_tools_for_composer_mode("agent")
        items = registry.get("items") if isinstance(registry, dict) else []
        return {
            str(item.get("id") or "").strip()
            for item in items or []
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        }, None
    except Exception as exc:  # noqa: BLE001
        return set(), f"MCP registry unavailable: {type(exc).__name__}"


def _runtime_remediation(provider: str, record: dict[str, Any] | None) -> str:
    if not record:
        return f"No {provider} runtime status is available yet; refresh runtime status and sign in locally."
    if not record.get("available"):
        return f"Install or configure the local {provider} runtime."
    auth = record.get("auth") if isinstance(record.get("auth"), dict) else {}
    message = str(auth.get("message") or "").strip()
    if not record.get("ready"):
        return message or f"Authenticate the {provider} runtime before assigning work."
    return ""


def _is_stale(timestamp: object) -> bool:
    raw = str(timestamp or "").strip()
    if not raw:
        return False
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return True
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds() > 15 * 60


def _managed_agent_projection(
    participant: dict[str, Any],
    *,
    runtime_records: dict[str, dict[str, Any]],
    mcp_capabilities: set[str],
    mcp_error: str | None,
) -> dict[str, Any]:
    provider = str(participant.get("provider") or "").strip().lower()
    runtime = runtime_records.get(provider)
    state = str(participant.get("state") or "bound")
    missing: list[str] = []
    if runtime is None:
        missing.append(f"{provider}_runtime_status")
    elif not bool(runtime.get("available")):
        missing.append(f"{provider}_runtime_binary")
    if runtime is None or not bool(runtime.get("ready")):
        missing.append(f"{provider}_authenticated_runtime")
    missing_mcp = [item for item in _BASELINE_CAPABILITIES if item not in mcp_capabilities]
    if missing_mcp:
        missing.extend(missing_mcp)
    if mcp_error:
        missing.append("mcp_registry")
    # Bound slots have no connector heartbeat. They remain eligible to launch a
    # fresh managed run, but are not advertised as a live IDE session.
    stale = _is_stale(participant.get("last_seen_at"))
    if stale:
        missing.append("fresh_presence_receipt")
    if not missing:
        availability = "assignable"
    elif stale:
        availability = "stale"
    elif runtime is None or not bool(runtime.get("available")):
        availability = "missing_runtime"
    elif runtime is None or not bool(runtime.get("ready")):
        availability = "missing_auth"
    elif missing_mcp or mcp_error:
        availability = "missing_mcp"
    else:
        availability = "degraded"
    return {
        "agent_instance_id": str(participant.get("agent_instance_id") or ""),
        "provider": provider,
        "label": provider.capitalize(),
        "connection_class": "axon_managed",
        "presence": "managed_slot",
        "state": state,
        "availability": availability,
        "assignable": availability == "assignable",
        "last_seen_at": participant.get("last_seen_at"),
        "capabilities": sorted(mcp_capabilities) if availability == "assignable" else [],
        "missing": missing,
        "remediation": _runtime_remediation(provider, runtime) if missing else "Ready for bounded consultative work.",
        "evidence": {
            "runtime_id": str((runtime or {}).get("id") or ""),
            "runtime_ready": bool((runtime or {}).get("ready")),
            "mcp_registry_count": len(mcp_capabilities),
            "dispatch_access": "consultative_only",
            "source": "runtime_catalog_and_mcp_registry",
        },
    }


def agent_roster(participants: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Classify managed workers separately from presence-only integrations."""
    runtime_records, runtime_updated_at = _runtime_by_family()
    mcp_capabilities, mcp_error = _mcp_capabilities()
    agents = [
        _managed_agent_projection(
            participant,
            runtime_records=runtime_records,
            mcp_capabilities=mcp_capabilities,
            mcp_error=mcp_error,
        )
        for participant in participants
    ]
    # These are explicit non-workers, not unavailable managed agents.  This
    # prevents a visible IDE/chat presence from silently gaining dispatch rights.
    agents.extend(
        [
            {
                "agent_instance_id": "presence:claude_ide",
                "provider": "claude",
                "label": "Claude IDE session",
                "connection_class": "presence_only",
                "presence": "ide_session",
                "state": "unconnected",
                "availability": "presence_only",
                "assignable": False,
                "last_seen_at": None,
                "capabilities": [],
                "missing": ["verified_connector", "authenticated_runtime", "mcp_capability_proof"],
                "remediation": "Existing IDE sessions are visible only; bind an Axon-managed Claude slot to assign work.",
                "evidence": {"source": "bridge_connection_policy"},
            },
            {
                "agent_instance_id": "presence:chatgpt",
                "provider": "chatgpt",
                "label": "ChatGPT direct",
                "connection_class": "presence_only",
                "presence": "web_chat",
                "state": "not_connected",
                "availability": "presence_only",
                "assignable": False,
                "last_seen_at": None,
                "capabilities": [],
                "missing": ["Axon_connector", "managed_runtime", "mcp_capability_proof"],
                "remediation": "ChatGPT.com is not an Axon inbox. Use a bound managed Codex slot for dispatch.",
                "evidence": {"source": "bridge_connection_policy"},
            },
        ]
    )
    return {
        "generated_at": _now(),
        "runtime_updated_at": runtime_updated_at,
        "agents": agents,
        "registered_mcp_capabilities": sorted(mcp_capabilities),
        "mcp_registry_error": mcp_error,
    }


def assignment_guard(
    *,
    provider: str,
    required_capabilities: Iterable[str] | None,
    participants: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Make the dispatch decision server-side from live, bounded evidence."""
    required = list(dict.fromkeys([*_BASELINE_CAPABILITIES, *[
        str(item).strip() for item in (required_capabilities or []) if str(item).strip()
    ]]))
    roster = agent_roster(participants)
    candidates = [
        agent for agent in roster["agents"]
        if agent["provider"] == provider and agent["connection_class"] == "axon_managed"
    ]
    capability_matches = [agent for agent in candidates if set(required).issubset(set(agent["capabilities"]))]
    assignable = next((agent for agent in capability_matches if agent["assignable"]), None)
    if assignable:
        return {
            "allowed": True,
            "provider": provider,
            "required_capabilities": required,
            "worker": assignable,
            "missing": [],
            "alternatives": [],
        }
    missing = sorted(
        set(required).difference(
            set().union(*(set(item.get("capabilities") or []) for item in candidates)) if candidates else set()
        )
    )
    if not candidates:
        missing = list(dict.fromkeys([f"managed_{provider}_slot", *missing]))
    if not missing:
        missing = sorted({item for candidate in candidates for item in candidate.get("missing") or []})
    alternatives = [
        {
            "provider": item["provider"],
            "label": item["label"],
            "availability": item["availability"],
            "missing": item["missing"],
            "remediation": item["remediation"],
        }
        for item in roster["agents"]
        if item["connection_class"] == "axon_managed" and item["provider"] != provider
    ]
    if not alternatives:
        alternatives = [{
            "provider": "",
            "label": "No verified alternative worker",
            "availability": "unavailable",
            "missing": ["managed_runtime_proof"],
            "remediation": "Bind and authenticate another managed provider before considering a handoff.",
        }]
    return {
        "allowed": False,
        "provider": provider,
        "required_capabilities": required,
        "worker": None,
        "missing": missing or [f"{provider}_assignable_worker"],
        "alternatives": alternatives,
        "remediation": (candidates[0]["remediation"] if candidates else f"Bind a managed {provider} slot, then verify runtime access."),
    }


def _git(workspace_id: str, args: list[str], *, timeout: float = 4.0) -> tuple[bool, str]:
    binding = get_workspace_project_binding(workspace_id)
    if binding is None:
        return False, "workspace binding unavailable"
    try:
        completed = subprocess.run(
            ["git", *args], cwd=str(binding.project_root), capture_output=True, text=True,
            timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, type(exc).__name__
    output = "\n".join(part.strip() for part in (completed.stdout, completed.stderr) if part.strip())
    return completed.returncode == 0, output


def _path_group(path: str) -> str:
    clean = path.lstrip("./")
    if clean.startswith(("tests/", "test_")):
        return "tests"
    if clean.startswith((".github/", "config/", ".agents/", ".claude/")):
        return "configuration"
    if clean.startswith(("docs/", "README", "CHANGELOG")):
        return "documentation"
    if clean.startswith(("apps/", "client/", "web/")):
        return "console"
    if clean.startswith(("services/", "server/", "api/")):
        return "service"
    if clean.startswith(("assets/", "public/", "images/")):
        return "assets"
    return "other"


def _lines(output: str) -> list[str]:
    return [line.strip() for line in output.splitlines() if line.strip() and line.strip() != "(no output)"]


def _git_paths(output: str) -> list[str]:
    # NUL-delimited Git output retains whitespace, unusual characters and every
    # path without Git's display quoting. The fallback also supports older mocks.
    return [path for path in output.split("\0") if path] if "\0" in output else _lines(output)


def _candidate_paths(output: str) -> list[dict[str, str]]:
    if "\0" not in output:
        return [
            {"state": line.split("\t", 1)[0], "path": line.split("\t", 1)[1] if "\t" in line else line}
            for line in _lines(output)
        ]
    parts = [part for part in output.split("\0") if part]
    entries: list[dict[str, str]] = []
    index = 0
    while index + 1 < len(parts):
        state, path = parts[index], parts[index + 1]
        index += 2
        if state.startswith(("R", "C")) and index < len(parts):
            path = f"{path} → {parts[index]}"
            index += 1
        entries.append({"state": state, "path": path})
    return entries


def _porcelain_details(output: str) -> dict[str, list[dict[str, str]]]:
    """Parse v1 porcelain without guessing rename/delete state from filenames."""
    parsed: dict[str, list[dict[str, str]]] = {"conflicts": [], "renames": [], "deletes": []}
    records = output.split("\0") if "\0" in output else output.splitlines()
    index = 0
    while index < len(records):
        line = records[index]
        index += 1
        if len(line) < 4 or line.startswith("##"):
            continue
        code, path = line[:2], line[3:]
        if "\0" in output and ("R" in code or "C" in code) and index < len(records):
            path = f"{records[index]} → {path}"
            index += 1
        if "U" in code or code in {"AA", "DD"}:
            parsed["conflicts"].append({"path": path, "state": code})
        if "R" in code:
            # Human porcelain uses `old -> new`; retain raw path if Git supplied a
            # different representation rather than making a false assertion.
            parsed["renames"].append({"path": path, "state": code})
        if "D" in code:
            parsed["deletes"].append({"path": path, "state": code})
    return parsed


def _candidate_import_paths(source: str, imported: str) -> list[str]:
    base = Path(source).parent / imported
    candidates = [str(base)]
    if not base.suffix:
        candidates.extend(str(base) + ext for ext in _SOURCE_EXTENSIONS)
        candidates.extend(str(base / f"index{ext}") for ext in _SOURCE_EXTENSIONS)
    return [posixpath.normpath(candidate.replace("\\", "/")) for candidate in candidates]


def _staged_dependency_gaps(workspace_id: str, staged_paths: list[str], changed_paths: set[str]) -> list[dict[str, str]]:
    binding = get_workspace_project_binding(workspace_id)
    if binding is None:
        return []
    staged = set(staged_paths)
    gaps: list[dict[str, str]] = []
    for source in staged_paths:
        if not source.endswith(_SOURCE_EXTENSIONS):
            continue
        ok, content = _git(workspace_id, ["show", f":{source}"])
        if not ok:
            continue
        for match in _IMPORT_RE.finditer(content):
            imported = str(match.group("path"))
            candidates = _candidate_import_paths(source, imported)
            existing = next((item for item in candidates if (binding.project_root / item).is_file()), None)
            if existing and existing not in staged and existing in changed_paths:
                gaps.append({"source": source, "missing_staged_dependency": existing, "import": imported})
    seen: set[tuple[str, str]] = set()
    return [gap for gap in gaps if not ((key := (gap["source"], gap["missing_staged_dependency"])) in seen or seen.add(key))]


def git_command_center(workspace_id: str) -> dict[str, Any]:
    """Bounded, non-mutating local Git facts plus staged dependency closure."""
    ok, status = _git(workspace_id, ["status", "--porcelain=v1", "--branch", "-z"])
    if not ok:
        return {"status": "unavailable", "detail": status, "generated_at": _now(), "authority": "read_only"}
    ok_staged, staged_out = _git(workspace_id, ["diff", "--cached", "--name-only", "-z"])
    ok_unstaged, unstaged_out = _git(workspace_id, ["diff", "--name-only", "-z"])
    ok_untracked, untracked_out = _git(workspace_id, ["ls-files", "--others", "--exclude-standard", "-z"])
    if not (ok_staged and ok_unstaged and ok_untracked):
        return {"status": "unavailable", "detail": "Could not read all staged, unstaged and untracked paths.", "generated_at": _now(), "authority": "read_only"}
    staged = _git_paths(staged_out)
    unstaged = _git_paths(unstaged_out)
    untracked = _git_paths(untracked_out)
    changed = set(staged) | set(unstaged) | set(untracked)
    porcelain = _porcelain_details(status)
    upstream_ok, upstream = _git(workspace_id, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"])
    divergence_ok, divergence = _git(workspace_id, ["rev-list", "--left-right", "--count", "@{upstream}...HEAD"])
    behind = ahead = None
    if divergence_ok:
        try:
            behind, ahead = [int(value) for value in divergence.split()[:2]]
        except (TypeError, ValueError):
            behind = ahead = None
    candidate_ok, candidate = _git(workspace_id, ["diff", "--cached", "--name-status", "-z"])
    candidate_contents = _candidate_paths(candidate) if candidate_ok else None
    groups: dict[str, dict[str, Any]] = {}
    for state, paths in (("staged", staged), ("unstaged", unstaged), ("untracked", untracked)):
        for path in paths:
            group = groups.setdefault(_path_group(path), {"staged": [], "unstaged": [], "untracked": []})
            group[state].append(path)
    gaps = _staged_dependency_gaps(workspace_id, staged, changed)
    problems: list[dict[str, Any]] = []
    if not staged:
        problems.append({"class": "nothing_staged", "severity": "info", "detail": "No staged snapshot exists to preflight."})
    if unstaged or untracked:
        problems.append({"class": "staged_snapshot_incomplete", "severity": "warning", "detail": f"{len(unstaged) + len(untracked)} changed path(s) are outside the staged snapshot."})
    if gaps:
        problems.append({"class": "staged_dependency_missing", "severity": "error", "detail": "A staged source file imports a changed dependency outside the staged snapshot.", "evidence": gaps})
    if porcelain["conflicts"]:
        problems.append({"class": "merge_conflicts", "severity": "error", "detail": "Resolve the reported Git conflicts before preparing a candidate."})
    # A missing staged dependency is the most immediate preflight failure. It
    # must not be hidden by the broader (and less actionable) incomplete
    # snapshot warning when both facts are true.
    if porcelain["conflicts"]:
        failure_class = "merge_conflicts"
    elif gaps:
        failure_class = "staged_dependency_missing"
    elif staged:
        failure_class = "ready_for_operator_preflight"
    else:
        failure_class = problems[0]["class"] if problems else "clean"
    return {
        "status": "available",
        "generated_at": _now(),
        "authority": "read_only_no_stage_commit_or_push",
        "branch": next((line[3:].split("...", 1)[0] for line in status.replace("\0", "\n").splitlines() if line.startswith("## ")), ""),
        "upstream": upstream.strip() if upstream_ok else None,
        "ahead": ahead,
        "behind": behind,
        "conflicts": porcelain["conflicts"],
        "renames": porcelain["renames"],
        "deletes": porcelain["deletes"],
        "candidate_commit_contents": candidate_contents,
        "counts": {"staged": len(staged), "unstaged": len(unstaged), "untracked": len(untracked)},
        "groups": groups,
        "preflight": {
            "classification": failure_class,
            "dependency_closure": {"closed": not gaps, "gaps": gaps},
            "problems": problems,
            "retry": {
                "automatic": False,
                "max_automatic_attempts": 0,
                "reason": "Bridge never stages, edits, commits, pushes, or reruns failed commands automatically.",
            },
            "next_safe_action": "Inspect the exact staged set and add only reviewed dependencies before using the workspace delivery workflow.",
        },
    }


def _github_repo_from_remote(remote: str) -> str | None:
    raw = remote.strip()
    if not raw:
        return None
    if raw.startswith("git@github.com:"):
        return raw.split(":", 1)[1].removesuffix(".git")
    parsed = urlparse(raw)
    if parsed.hostname == "github.com":
        return parsed.path.strip("/").removesuffix(".git") or None
    return None


def github_operations(workspace_id: str) -> dict[str, Any]:
    """Read GitHub metadata when the local CLI has credentials; never infer CI."""
    ok, remote = _git(workspace_id, ["remote", "get-url", "origin"])
    repository = _github_repo_from_remote(remote) if ok else None
    branch_ok, branch = _git(workspace_id, ["branch", "--show-current"])
    current_branch = branch.strip() if branch_ok and branch.strip() else None
    result: dict[str, Any] = {
        "generated_at": _now(),
        "repository": repository,
        "remote": remote if ok else None,
        "default_branch": None,
        "current_branch": current_branch,
        "source": "local_git_remote",
        "pull_requests": {"status": "not_queried", "items": []},
        "checks": {"status": "not_queried", "items": []},
        "branch_protection": {"status": "not_queried", "detail": "Remote policy has not been queried."},
        "actions": ["Open the repository or enable a credential-backed GitHub probe in the local operator deployment."],
    }
    if not repository:
        result["actions"] = ["Configure an origin GitHub remote before GitHub operations can be observed."]
        return result
    gh = shutil.which("gh")
    if not gh:
        result["pull_requests"] = {"status": "unavailable", "items": [], "detail": "GitHub CLI is not installed."}
        return result
    binding = get_workspace_project_binding(workspace_id)
    if binding is None:
        return result
    try:
        if not current_branch:
            result["pull_requests"] = {"status": "unavailable", "items": [], "detail": "No current local branch is available for PR lookup."}
            return result
        probe = subprocess.run(
            [
                gh, "pr", "list", "--head", current_branch, "--state", "open", "--limit", "1",
                "--json", "number,url,title,isDraft,reviewDecision,statusCheckRollup,author,reviewRequests,mergeStateStatus,baseRefName",
            ],
            cwd=str(binding.project_root), capture_output=True, text=True, timeout=8, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        result["pull_requests"] = {"status": "unavailable", "items": [], "detail": "Credential-backed GitHub probe timed out or failed."}
        return result
    if probe.returncode != 0:
        result["pull_requests"] = {"status": "unavailable", "items": [], "detail": "GitHub CLI could not read pull request status."}
        return result
    try:
        rows = json.loads(probe.stdout or "[]")
    except json.JSONDecodeError:
        result["pull_requests"] = {"status": "unavailable", "items": [], "detail": "GitHub returned an unreadable pull request response."}
        return result
    if not isinstance(rows, list):
        result["pull_requests"] = {"status": "unavailable", "items": [], "detail": "GitHub returned an unexpected pull request response."}
        return result
    default_branch: str | None = None
    try:
        repo_probe = subprocess.run(
            [gh, "repo", "view", "--json", "defaultBranchRef"], cwd=str(binding.project_root),
            capture_output=True, text=True, timeout=5, check=False,
        )
        repo_payload = json.loads(repo_probe.stdout or "{}") if repo_probe.returncode == 0 else {}
        if isinstance(repo_payload, dict):
            default_branch = str((repo_payload.get("defaultBranchRef") or {}).get("name") or "") or None
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, AttributeError):
        default_branch = None
    # Keep only bounded, non-secret review/CI metadata. A historical or merged
    # PR is intentionally absent: this query is for an *open* current-branch PR.
    items = [
        {
            "number": row.get("number"), "url": row.get("url"), "title": str(row.get("title") or "")[:180],
            "draft": bool(row.get("isDraft")), "review_decision": row.get("reviewDecision"),
            "author": str((row.get("author") or {}).get("login") or "")[:120],
            "requested_reviewers": [str(reviewer.get("login") or reviewer.get("slug") or reviewer.get("name") or "unknown")[:120] for reviewer in (row.get("reviewRequests") or []) if isinstance(reviewer, dict)],
            "mergeability": row.get("mergeStateStatus"),
            "base_branch": row.get("baseRefName"),
        }
        for row in rows[:1] if isinstance(row, dict)
    ]
    checks = [
        {"name": str(check.get("name") or check.get("context") or "")[:120], "status": check.get("status") or check.get("state"), "conclusion": check.get("conclusion")}
        for row in rows[:1] if isinstance(row, dict)
        for check in (row.get("statusCheckRollup") or [])[:20] if isinstance(check, dict)
    ]
    result["source"] = "github_cli_credential_backed"
    result["default_branch"] = default_branch
    result["pull_requests"] = {
        "status": "open_current_branch" if items else "no_open_current_branch_pr",
        "items": items,
        "detail": "An open PR is queried only for the checked-out branch; merged history is not treated as current work.",
    }
    result["checks"] = {"status": "available" if items else "not_applicable", "items": checks, "detail": "Current open-PR check summary." if items else "No open current-branch PR to inspect."}
    result["branch_protection"] = {"status": "not_queried", "detail": "Branch protection is intentionally not inferred from a local clone."}
    result["actions"] = ["Review the open PR and checks in GitHub before a human-authorized delivery action."] if items else ["No open PR exists for the current branch; create one through the approved delivery workflow when ready."]
    return result


def safety_ledger_diagnostics() -> dict[str, Any]:
    """Explain the current ledger condition instead of showing an opaque badge."""
    raw_path = os.environ.get("AXON_WATCH_SAFETY_LEDGER_PATH", "").strip()
    if not raw_path:
        return {
            "status": "unavailable",
            "source": "none",
            "detail": "No durable safety-ledger provider is registered for this control-plane deployment.",
            "operator_action": "Configure a durable safety-ledger file and verify it is readable and writable, then refresh this command centre.",
        }

    target = Path(raw_path).expanduser()
    try:
        metadata = target.stat()
    except FileNotFoundError:
        return {
            "status": "degraded",
            "source": "AXON_WATCH_SAFETY_LEDGER_PATH",
            "detail": "The configured safety-ledger target does not exist.",
            "operator_action": "Create the configured ledger target using the approved local deployment procedure, then verify the control-plane service account can read and write it.",
        }
    except OSError as exc:
        return {
            "status": "degraded",
            "source": "AXON_WATCH_SAFETY_LEDGER_PATH",
            "detail": f"The configured safety-ledger target cannot be inspected ({type(exc).__name__}).",
            "operator_action": "Repair the configured ledger path and its service-account permissions, then refresh this command centre.",
        }
    if not stat.S_ISREG(metadata.st_mode):
        return {
            "status": "degraded",
            "source": "AXON_WATCH_SAFETY_LEDGER_PATH",
            "detail": "The configured safety-ledger target is not a regular durable file.",
            "operator_action": "Point AXON_WATCH_SAFETY_LEDGER_PATH at an existing regular ledger file, not a directory, device, or socket.",
        }
    if not metadata.st_mode & (stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH):
        return {
            "status": "degraded",
            "source": "AXON_WATCH_SAFETY_LEDGER_PATH",
            "detail": "The configured safety-ledger file has no readable permission bit.",
            "operator_action": "Grant the control-plane service account read access to the ledger file, then refresh this command centre.",
        }
    if not metadata.st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH):
        return {
            "status": "degraded",
            "source": "AXON_WATCH_SAFETY_LEDGER_PATH",
            "detail": "The configured safety-ledger file has no writable permission bit.",
            "operator_action": "Grant the control-plane service account write access to the ledger file, then refresh this command centre.",
        }
    try:
        # Opening read/write verifies the deployment identity can use the
        # configured existing target without modifying a ledger during a GET.
        with target.open("r+b"):
            pass
    except OSError as exc:
        return {
            "status": "degraded",
            "source": "AXON_WATCH_SAFETY_LEDGER_PATH",
            "detail": f"The configured safety-ledger file is not usable by this service ({type(exc).__name__}).",
            "operator_action": "Repair the ledger file ownership or access controls for the control-plane service account, then refresh this command centre.",
        }
    return {
        "status": "healthy",
        "source": "AXON_WATCH_SAFETY_LEDGER_PATH",
        "detail": "The configured local safety-ledger target is healthy: an existing readable and writable regular file. Bridge retains its own immutable event evidence as well.",
        "operator_action": "Continue to monitor ledger health before relying on it for delivery decisions.",
    }


def semi_autonomy_policy() -> dict[str, Any]:
    return {
        "phase": "phase_1_bounded_consultative",
        "enabled": True,
        "automatic": ["refresh read-only projections", "classify capability readiness", "record Bridge delivery receipts"],
        "requires_operator": ["bind worker slots", "dispatch work", "stage files", "run workspace delivery", "approve any external or destructive action"],
        "denied": ["commit", "push", "merge", "deploy", "secret access", "external publication", "destructive filesystem or database action"],
        "evidence": "Bridge dispatch uses consultative runtime access with allow_git_dispatch=false.",
    }


def morning_brief(
    *,
    workspace_id: str,
    participants: Iterable[dict[str, Any]],
    tasks: list[dict[str, Any]],
    deliveries: list[dict[str, Any]],
    events: list[dict[str, Any]],
    conversation: list[dict[str, Any]],
    git_projection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    roster = agent_roster(participants)
    open_tasks = [task for task in tasks if str(task.get("status")) in _BLOCKED_TASK_STATES]
    blocked: list[dict[str, Any]] = []
    task_by_id = {str(task.get("task_id")): task for task in tasks}
    for task in open_tasks:
        unsatisfied = [dep for dep in task.get("dependencies") or [] if str(task_by_id.get(str(dep), {}).get("status")) != "completed"]
        if unsatisfied:
            blocked.append({"task_id": task.get("task_id"), "goal": task.get("goal"), "waiting_for": unsatisfied, "owner_role": task.get("owner_role")})
    failed = [item for item in deliveries if str(item.get("status")) in {"failed", "acknowledgement_unknown"}]
    assignable = [item for item in roster["agents"] if item.get("assignable")]
    reports: list[dict[str, Any]] = []
    for item in roster["agents"]:
        provider = str(item.get("provider") or "").lower()
        managed = item.get("connection_class") == "axon_managed"
        owned = [task for task in tasks if managed and str(task.get("owner_role") or "").lower() == provider]
        active = next((task for task in owned if str(task.get("status")) == "leased"), None)
        completed = [task for task in owned if str(task.get("status")) == "completed"][:3]
        related_messages = [message for message in conversation if managed and provider in {str(message.get("sender_provider") or "").lower(), str(message.get("target_provider") or "").lower()}][:4]
        related_deliveries = [delivery for delivery in deliveries if managed and str(delivery.get("provider") or "").lower() == provider][:3]
        failed_delivery = next((delivery for delivery in related_deliveries if str(delivery.get("status")) in {"failed", "acknowledgement_unknown"}), None)
        waiting = [entry for entry in blocked if managed and str(entry.get("owner_role") or "").lower() == provider]
        delivery_ids = {str(delivery.get("delivery_id")) for delivery in related_deliveries if delivery.get("delivery_id")}
        evidence_ids = {
            "task_ids": [str(task.get("task_id")) for task in owned[:6]],
            "delivery_ids": sorted(delivery_ids),
            "message_ids": [str(message.get("message_id")) for message in related_messages if message.get("message_id")],
            "event_sequences": [event.get("sequence") for event in events[:12] if managed and (str(event.get("actor") or "").lower() == provider or str((event.get("metadata") or {}).get("delivery_id") or "") in delivery_ids)],
        }
        current = str((active or {}).get("goal") or "No leased task recorded.")
        delivery_issue = str((failed_delivery or {}).get("error_class") or (failed_delivery or {}).get("status") or "")
        challenge = "; ".join([*list(item.get("missing") or []), *([delivery_issue] if delivery_issue else [])]) or "None evidenced."
        reports.append({
            # Legacy report keys.
            "agent": item["label"], "state": item["availability"], "current_work": current,
            "challenge": challenge, "next_step": item["remediation"], "evidence": item["evidence"],
            # Morning-brief contract.
            "current_objective": current,
            "completed_work": [str(task.get("goal") or "") for task in completed],
            "work_in_progress": str((active or {}).get("status") or "idle"),
            "challenges": [value for value in [*list(item.get("missing") or []), delivery_issue] if value],
            "collaborators": sorted(
                ({str(message.get("sender_provider") or "").lower() for message in related_messages}
                 | {str(message.get("target_provider") or "").lower() for message in related_messages})
                - {"", provider}
            ),
            "recent_communications": related_messages,
            "waiting_on": waiting,
            "most_recent_result": related_deliveries[0] if related_deliveries else None,
            "next_action": item["remediation"],
            "freshness_at": item.get("last_seen_at") or roster.get("runtime_updated_at") or roster["generated_at"],
            "evidence_identifiers": evidence_ids,
        })
    actions: list[dict[str, Any]] = []
    if not assignable:
        actions.append({"priority": "high", "action": "Restore a managed runtime", "reason": "No managed worker has both authenticated runtime proof and baseline MCP capability proof.", "why_it_matters": "Work cannot be assigned safely without runtime and tool proof.", "blocked_work": [str(task.get("goal") or "") for task in open_tasks], "who_is_waiting": [entry["agent"] for entry in reports], "safe_actions": ["Refresh runtime status", "Sign in or configure the managed runtime", "Bind only an authenticated managed slot"], "consequence_of_postponing": "All bounded assignments remain blocked."})
    if blocked:
        actions.append({"priority": "high", "action": "Resolve task dependencies", "reason": f"{len(blocked)} open task(s) are waiting on incomplete work.", "why_it_matters": "Leases cannot begin until their declared dependencies complete.", "blocked_work": [str(entry.get("goal") or "") for entry in blocked], "who_is_waiting": [str(entry.get("owner_role") or "operator") for entry in blocked], "safe_actions": ["Inspect the prerequisite task", "Complete or cancel it through the task workflow"], "consequence_of_postponing": "Dependent work remains open and cannot be leased."})
    if failed:
        actions.append({"priority": "high", "action": "Review delivery receipts", "reason": f"{len(failed)} delivery receipt(s) are failed or acknowledgement-unknown; no automatic retry ran.", "why_it_matters": "An offered delivery is not proof an agent received or completed work.", "blocked_work": [str(item.get("message_id") or item.get("delivery_id") or "") for item in failed], "who_is_waiting": ["operator"], "safe_actions": ["Inspect the delivery receipt", "Create a new bounded handoff only after review"], "consequence_of_postponing": "The outcome remains unknown; Bridge will not retry it automatically."})
    if not actions:
        actions.append({"priority": "normal", "action": "Choose a bounded next task", "reason": "No operator-blocking item is currently evidenced.", "why_it_matters": "The brief has no unattended escalation.", "blocked_work": [], "who_is_waiting": [], "safe_actions": ["Review the task ledger", "Dispatch only a verified managed worker"], "consequence_of_postponing": "No automatic work will start."})
    dirty = int((git_projection or {}).get("counts", {}).get("unstaged", 0) or 0) + int((git_projection or {}).get("counts", {}).get("untracked", 0) or 0)
    return {
        "generated_at": _now(),
        "workspace_id": workspace_id,
        "executive_summary": {
            "headline": f"{len(assignable)} assignable managed worker(s), {len(open_tasks)} open/leased task(s), {len(failed)} delivery issue(s).",
            "evidence_window": {"events": len(events), "conversation": len(conversation), "tasks": len(tasks), "deliveries": len(deliveries)},
        },
        "team_reports": reports,
        "agents": roster["agents"],
        "registered_mcp_capabilities": roster["registered_mcp_capabilities"],
        "collaboration": {
            "recent_messages": conversation[:8],
            "recent_events": events[:12],
            "waiting_dependencies": blocked,
        },
        "user_action_inbox": actions,
        "recent_outcomes": [{**item, "outcome_state": str(item.get("status") or "unknown")} for item in deliveries if str(item.get("status")) in {"responded", "failed", "acknowledgement_unknown", "expired", "cancelled"}][:8],
        "next_moves": actions,
        "empty_state": None if (tasks or deliveries or conversation) else (f"No work has been assigned through Bridge yet. {dirty} dirty local Git path(s) and unresolved operational evidence remain; inspect the command centre before assigning work." if dirty else "No work has been assigned through Bridge yet. Bind a managed worker only after its runtime is ready."),
    }
