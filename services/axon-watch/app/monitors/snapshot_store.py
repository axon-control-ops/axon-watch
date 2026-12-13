"""Persisted per-check monitor snapshots: last status, last success, flapping."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
import re
from typing import Any
from uuid import uuid4

from app.persistence import watch_store_sqlite
from app.monitors.slice_registry import load_monitor_slices
from app.signals.iso_time import utc_now_iso

MAX_SNAPSHOTS_PER_CHECK = 500
_HEALTHY = {"ok", "skipped"}
_CANONICAL_STATUSES = {
    "ok",
    "warning",
    "critical",
    "unavailable",
    "misconfigured",
    "disabled",
}
_UNHEALTHY = {"warning", "critical", "unavailable", "misconfigured"}
_CADENCE_SECONDS = {"fast": 60, "standard": 300, "slow": 900}
_DETAIL_LIMIT = 1_000
_EVIDENCE_LIMIT = 2_048
_REDACTED_VALUE = "[redacted]"
_SECRET_VALUE_PATTERN = re.compile(
    r"(?i)\b(authorization|bearer|token|secret|password|api[_-]?key)\b\s*[:=]\s*[^\s,;]+"
)
_URL_PATTERN = re.compile(r"https?://[^\s,;]+", re.IGNORECASE)


@contextmanager
def _managed_connection():
    connection = watch_store_sqlite.connect(os.environ.get("AXON_WATCH_WATCH_SERVICE_DB"))
    try:
        yield connection
    finally:
        connection.close()


def record_snapshots(records: list[dict[str, object]]) -> int:
    """Store one row per check; trim each check's history. Returns rows written."""
    observed_at = utc_now_iso()
    written = 0
    with _managed_connection() as connection:
        for record in records:
            if not isinstance(record, dict):
                continue
            check_id = str(record.get("check_id") or "").strip()
            if not check_id:
                continue
            status = str(record.get("status") or "unknown").strip().lower()
            connection.execute(
                "INSERT INTO monitor_snapshots (check_id, status, observed_at, record_json)"
                " VALUES (?, ?, ?, ?)",
                (check_id, status, observed_at, json.dumps(record, sort_keys=True)),
            )
            connection.execute(
                "DELETE FROM monitor_snapshots WHERE check_id = ? AND snapshot_id NOT IN ("
                " SELECT snapshot_id FROM monitor_snapshots WHERE check_id = ?"
                " ORDER BY snapshot_id DESC LIMIT ?)",
                (check_id, check_id, MAX_SNAPSHOTS_PER_CHECK),
            )
            written += 1
        connection.commit()
    return written


def _configured_workspace_ids() -> set[str]:
    """Return workspace IDs from server-owned monitor slice configuration."""
    try:
        configs = load_monitor_slices()
    except (OSError, ValueError):
        return set()
    return {
        str(config.get("workspace_id") or "").strip()
        for config in configs
        if str(config.get("workspace_id") or "").strip()
    }


def _configured_check_owners() -> dict[str, str]:
    """Map enabled check IDs to their server-configured workspace.

    Ambiguous IDs are omitted instead of allowing the last matching workspace to win.
    The map deliberately ignores any workspace_id carried by a probe result.
    """
    try:
        configs = load_monitor_slices()
    except (OSError, ValueError):
        return {}

    owners: dict[str, str] = {}
    ambiguous: set[str] = set()
    for config in configs:
        if not config.get("enabled", True):
            continue
        workspace_id = str(config.get("workspace_id") or "").strip()
        checks = config.get("checks")
        if not workspace_id or not isinstance(checks, list):
            continue
        for check in checks:
            if not isinstance(check, dict):
                continue
            check_id = str(check.get("id") or "").strip()
            if not check_id:
                continue
            prior_owner = owners.get(check_id)
            if prior_owner and prior_owner != workspace_id:
                ambiguous.add(check_id)
            else:
                owners[check_id] = workspace_id
    for check_id in ambiguous:
        owners.pop(check_id, None)
    return owners


def _canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _config_revision(config: dict[str, object]) -> str:
    """Return an opaque revision for server-owned monitor configuration."""
    return hashlib.sha256(_canonical_json(config).encode("utf-8")).hexdigest()[:24]


def _cadence_for(check: dict[str, object]) -> tuple[str, int]:
    requested = str(check.get("cadence_class") or "").strip().lower()
    if requested in _CADENCE_SECONDS:
        cadence = requested
    elif str(check.get("type") or "").strip() == "http_health":
        cadence = "fast"
    else:
        cadence = "slow"
    raw_override = check.get("interval_seconds")
    if raw_override is not None:
        try:
            return cadence, max(1, int(float(str(raw_override))))
        except ValueError:
            pass
    return cadence, _CADENCE_SECONDS[cadence]


def _configured_monitor_definitions() -> dict[str, dict[str, object]]:
    """Return unambiguous monitor definitions derived only from loaded slices."""
    try:
        configs = load_monitor_slices()
    except (OSError, ValueError):
        return {}

    definitions: dict[str, dict[str, object]] = {}
    ambiguous: set[str] = set()
    for config in configs:
        if not config.get("enabled", True):
            continue
        workspace_id = str(config.get("workspace_id") or "").strip()
        checks = config.get("checks")
        if not workspace_id or not isinstance(checks, list):
            continue
        revision = _config_revision(config)
        for check in checks:
            if not isinstance(check, dict):
                continue
            monitor_id = str(check.get("id") or "").strip()
            if not monitor_id:
                continue
            prior = definitions.get(monitor_id)
            if prior and str(prior["workspace_id"]) != workspace_id:
                ambiguous.add(monitor_id)
                continue
            cadence_class, cadence_seconds = _cadence_for(check)
            definitions[monitor_id] = {
                "workspace_id": workspace_id,
                "monitor_id": monitor_id,
                "config_revision": revision,
                "cadence_class": cadence_class,
                "cadence_seconds": cadence_seconds,
                "check_type": str(check.get("type") or "").strip(),
                "service": str(check.get("service") or monitor_id).strip(),
            }
    for monitor_id in ambiguous:
        definitions.pop(monitor_id, None)
    return definitions


def due_monitor_ids() -> set[str]:
    """Return configured monitors whose server-owned schedule is due.

    A missing state row is due.  The SQLite predicate always includes the workspace
    scope from configuration, so an unconfigured request value cannot select work.
    """
    definitions = _configured_monitor_definitions()
    if not definitions:
        return set()
    now = utc_now_iso()
    due: set[str] = set()
    with _managed_connection() as connection:
        for monitor_id, definition in definitions.items():
            row = connection.execute(
                "SELECT next_due_at FROM watch_monitor_state "
                "WHERE workspace_id = ? AND monitor_id = ?",
                (definition["workspace_id"], monitor_id),
            ).fetchone()
            if row is None or str(row["next_due_at"] or "") <= now:
                due.add(monitor_id)
    return due


def _canonical_status(raw_status: object) -> str:
    status = str(raw_status or "").strip().lower()
    if status == "skipped":
        return "misconfigured"
    return status if status in _CANONICAL_STATUSES else "unavailable"


def _redact_text(value: object, *, limit: int = _DETAIL_LIMIT) -> str:
    text = str(value or "").strip()
    text = _URL_PATTERN.sub("[url redacted]", text)
    text = _SECRET_VALUE_PATTERN.sub(lambda match: f"{match.group(1)}={_REDACTED_VALUE}", text)
    return text[:limit]


def _redacted_evidence(record: dict[str, object], *, comparison: str) -> dict[str, object]:
    """Persist a bounded allowlist, never arbitrary probe/provider payloads."""
    evidence: dict[str, object] = {
        "check_type": _redact_text(record.get("check_type"), limit=120),
        "service": _redact_text(record.get("service"), limit=160),
        "comparison": comparison,
    }
    encoded = _canonical_json(evidence)
    if len(encoded) <= _EVIDENCE_LIMIT:
        return evidence
    return {"comparison": comparison, "truncated": True}


def _iso_after(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def _signal_severity(status: str) -> str:
    if status == "critical":
        return "critical"
    if status == "warning":
        return "high"
    return "warning"


def workspace_is_configured(workspace_id: str) -> bool:
    """Check a history selector against the server-owned workspace allowlist."""
    selector = str(workspace_id or "").strip()
    return bool(selector and selector in _configured_workspace_ids())


def record_background_snapshots(
    records: list[dict[str, object]],
    *,
    observation_source: str = "background",
    poll_run_id: str | None = None,
) -> int:
    """Write scoped Phase 2 truth without task or delivery side effects.

    Workspace scope, configuration revision, and cadence come only from loaded
    server-owned slices.  Each observation atomically updates current state, appends
    a redacted snapshot, and opens/updates/resolves its durable signal.
    """
    source = str(observation_source or "background").strip().lower()
    if source not in {"background", "request"}:
        source = "background"
    definitions = _configured_monitor_definitions()
    run_id = str(poll_run_id or uuid4()).strip() or str(uuid4())
    written = 0
    with _managed_connection() as connection:
        for record in records:
            if not isinstance(record, dict):
                continue
            monitor_id = str(record.get("check_id") or "").strip()
            definition = definitions.get(monitor_id)
            if not definition:
                continue
            workspace_id = str(definition["workspace_id"])
            status = _canonical_status(record.get("status"))
            observed_at = utc_now_iso()
            detail = _redact_text(record.get("detail"))
            try:
                duration_ms = max(0, int(record.get("duration_ms") or 0)) or None
            except (TypeError, ValueError):
                duration_ms = None
            source_evidence_at = _redact_text(record.get("source_evidence_at"), limit=64) or None

            try:
                connection.execute("BEGIN IMMEDIATE")
                previous = connection.execute(
                    "SELECT * FROM watch_monitor_state WHERE workspace_id = ? AND monitor_id = ?",
                    (workspace_id, monitor_id),
                ).fetchone()
                previous_status = str(previous["current_status"]) if previous else ""
                previous_generation = int(previous["outage_generation"]) if previous else 0
                unhealthy = status in _UNHEALTHY
                was_unhealthy = previous_status in _UNHEALTHY
                generation = previous_generation + 1 if unhealthy and not was_unhealthy else previous_generation
                outage_started_at = (
                    observed_at
                    if unhealthy and not was_unhealthy
                    else (previous["outage_started_at"] if previous else None)
                )
                if not unhealthy:
                    outage_started_at = None
                prior_observation = connection.execute(
                    "SELECT status FROM watch_monitor_snapshots "
                    "WHERE workspace_id = ? AND monitor_id = ? AND observation_source != ? "
                    "ORDER BY snapshot_id DESC LIMIT 1",
                    (workspace_id, monitor_id, source),
                ).fetchone()
                comparison = (
                    "not_available"
                    if prior_observation is None
                    else ("match" if str(prior_observation["status"]) == status else "mismatch")
                )
                evidence_json = _canonical_json(_redacted_evidence(record, comparison=comparison))
                evidence_digest = hashlib.sha256(evidence_json.encode("utf-8")).hexdigest()
                snapshot_cursor = connection.execute(
                    "INSERT INTO watch_monitor_snapshots ("
                    "workspace_id, monitor_id, poll_run_id, outage_generation, config_revision, "
                    "status, observed_at, duration_ms, detail, evidence_json, error_class, "
                    "success_condition_version, source_evidence_at, observation_source, created_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        workspace_id, monitor_id, run_id, generation, definition["config_revision"],
                        status, observed_at, duration_ms, detail, evidence_json,
                        status if unhealthy else None, "v1", source_evidence_at, source, observed_at,
                    ),
                )
                snapshot_id = int(snapshot_cursor.lastrowid)
                cadence_seconds = int(definition["cadence_seconds"])
                if status == "unavailable":
                    prior_backoff = int(previous["backoff_exponent"]) if previous else 0
                    backoff_exponent = min(prior_backoff + 1, 3)
                elif status == "misconfigured":
                    backoff_exponent = 0
                    cadence_seconds = 3_600
                else:
                    backoff_exponent = 0
                next_due_at = _iso_after(cadence_seconds * (2**backoff_exponent))
                changed = not previous or previous_status != status
                consecutive_failures = (
                    (int(previous["consecutive_failures"]) if previous and was_unhealthy else 0) + 1
                    if unhealthy else 0
                )
                consecutive_successes = (
                    (int(previous["consecutive_successes"]) if previous and previous_status == "ok" else 0) + 1
                    if status == "ok" else 0
                )
                state_values = (
                    definition["config_revision"], definition["cadence_class"], status, observed_at,
                    observed_at if status == "ok" else (previous["last_success_at"] if previous else None),
                    observed_at if unhealthy else (previous["last_unhealthy_at"] if previous else None),
                    observed_at if status == "unavailable" else (previous["last_unavailable_at"] if previous else None),
                    observed_at if changed else (previous["last_status_change_at"] if previous else observed_at),
                    generation, outage_started_at, consecutive_successes, consecutive_failures,
                    status if unhealthy else None, evidence_digest, next_due_at, backoff_exponent,
                    duration_ms, snapshot_id, observed_at, workspace_id, monitor_id,
                )
                if previous:
                    connection.execute(
                        "UPDATE watch_monitor_state SET config_revision = ?, cadence_class = ?, "
                        "current_status = ?, last_observed_at = ?, last_success_at = ?, "
                        "last_unhealthy_at = ?, last_unavailable_at = ?, last_status_change_at = ?, "
                        "outage_generation = ?, outage_started_at = ?, consecutive_successes = ?, "
                        "consecutive_failures = ?, last_error_class = ?, last_evidence_digest = ?, "
                        "next_due_at = ?, backoff_exponent = ?, last_duration_ms = ?, "
                        "current_snapshot_id = ?, updated_at = ? WHERE workspace_id = ? AND monitor_id = ?",
                        state_values,
                    )
                else:
                    connection.execute(
                        "INSERT INTO watch_monitor_state ("
                        "workspace_id, monitor_id, config_revision, cadence_class, current_status, "
                        "last_observed_at, last_success_at, last_unhealthy_at, last_unavailable_at, "
                        "last_status_change_at, outage_generation, outage_started_at, "
                        "consecutive_successes, consecutive_failures, last_error_class, "
                        "last_evidence_digest, next_due_at, backoff_exponent, last_duration_ms, "
                        "current_snapshot_id, created_at, updated_at"
                        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (workspace_id, monitor_id, *state_values[:-2], observed_at),
                    )

                if unhealthy:
                    dedupe_key = f"monitor:{workspace_id}:{monitor_id}:{generation}"
                    signal = connection.execute(
                        "SELECT signal_id FROM watch_signals WHERE workspace_id = ? AND dedupe_key = ?",
                        (workspace_id, dedupe_key),
                    ).fetchone()
                    summary = detail or f"{definition['service']} monitor reported {status}."
                    if signal:
                        connection.execute(
                            "UPDATE watch_signals SET severity = ?, state = 'open', summary = ?, "
                            "last_observed_at = ?, latest_snapshot_id = ?, updated_at = ?, resolved_at = NULL, "
                            "resolved_by = NULL WHERE workspace_id = ? AND signal_id = ?",
                            (_signal_severity(status), summary, observed_at, snapshot_id, observed_at,
                             workspace_id, signal["signal_id"]),
                        )
                    else:
                        connection.execute(
                            "INSERT INTO watch_signals ("
                            "signal_id, workspace_id, source_type, source_id, monitor_id, incident_generation, "
                            "dedupe_key, severity, state, title, summary, first_observed_at, last_observed_at, "
                            "latest_snapshot_id, policy_hint, schema_version, created_at, updated_at"
                            ") VALUES (?, ?, 'monitor', ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                            (f"signal_{uuid4().hex}", workspace_id, monitor_id, monitor_id, generation,
                             dedupe_key, _signal_severity(status),
                             _redact_text(f"{definition['service']} {status}", limit=220), summary,
                             observed_at, observed_at, snapshot_id, "shadow_only", observed_at, observed_at),
                        )
                elif status == "ok":
                    connection.execute(
                        "UPDATE watch_signals SET state = 'resolved', resolved_at = ?, "
                        "latest_snapshot_id = ?, updated_at = ? WHERE workspace_id = ? AND monitor_id = ? "
                        "AND state IN ('open', 'acknowledged')",
                        (observed_at, snapshot_id, observed_at, workspace_id, monitor_id),
                    )
                connection.commit()
                written += 1
            except Exception:
                connection.rollback()
                raise
    return written


def list_history(
    *,
    workspace_id: str,
    monitor_id: str | None = None,
    limit: int = 50,
    before_snapshot_id: int | None = None,
) -> dict[str, object]:
    """Return a bounded projection without exposing raw detail or evidence payloads."""
    selector = str(workspace_id or "").strip()
    if not selector:
        return {
            "workspace_id": "",
            "items": [],
            "count": 0,
            "has_more": False,
            "next_before_snapshot_id": None,
        }
    bounded_limit = min(100, max(1, int(limit)))
    clauses = ["workspace_id = ?"]
    parameters: list[object] = [selector]
    check_selector = str(monitor_id or "").strip()
    if check_selector:
        clauses.append("monitor_id = ?")
        parameters.append(check_selector)
    if before_snapshot_id is not None:
        clauses.append("snapshot_id < ?")
        parameters.append(max(1, int(before_snapshot_id)))
    parameters.append(bounded_limit + 1)

    with _managed_connection() as connection:
        rows = connection.execute(
            "SELECT snapshot_id, workspace_id, monitor_id, status, observed_at, "
            "outage_generation, observation_source FROM watch_monitor_snapshots WHERE "
            + " AND ".join(clauses)
            + " ORDER BY snapshot_id DESC LIMIT ?",
            parameters,
        ).fetchall()

    has_more = len(rows) > bounded_limit
    page = rows[:bounded_limit]
    items = [
        {
            "snapshot_id": row["snapshot_id"],
            "workspace_id": row["workspace_id"],
            "monitor_id": row["monitor_id"],
            "check_id": row["monitor_id"],
            "status": row["status"],
            "observed_at": row["observed_at"],
            "outage_generation": row["outage_generation"],
            "observation_source": row["observation_source"],
        }
        for row in page
    ]
    return {
        "workspace_id": selector,
        "items": items,
        "count": len(items),
        "has_more": has_more,
        "next_before_snapshot_id": page[-1]["snapshot_id"] if has_more and page else None,
    }


def count_unscoped_legacy_snapshots() -> dict[str, int]:
    """Per check_id row counts in the pre-Sol-spec `monitor_snapshots` table.

    These rows carry no workspace_id in their own payload, so they cannot be proven to
    belong to any workspace and must stay quarantined rather than assigned by assumption
    (Sol spec section 7, "Existing provisional/legacy data"). Read-only; writes nothing.
    """
    with _managed_connection() as connection:
        rows = connection.execute(
            "SELECT check_id, COUNT(*) AS row_count FROM monitor_snapshots GROUP BY check_id"
        ).fetchall()
        return {row["check_id"]: row["row_count"] for row in rows}


def summarize_checks(window: int = 20) -> list[dict[str, object]]:
    """Per check: current status, last healthy time, and flap count in the window."""
    with _managed_connection() as connection:
        check_ids = [
            row["check_id"]
            for row in connection.execute(
                "SELECT DISTINCT check_id FROM monitor_snapshots ORDER BY check_id"
            )
        ]
        summaries: list[dict[str, object]] = []
        for check_id in check_ids:
            rows = connection.execute(
                "SELECT status, observed_at FROM monitor_snapshots WHERE check_id = ?"
                " ORDER BY snapshot_id DESC LIMIT ?",
                (check_id, max(2, window)),
            ).fetchall()
            statuses = [row["status"] for row in rows]
            last_ok = next((r["observed_at"] for r in rows if r["status"] in _HEALTHY), None)
            flaps = sum(
                1
                for newer, older in zip(statuses, statuses[1:])
                if (newer in _HEALTHY) != (older in _HEALTHY)
            )
            summaries.append(
                {
                    "check_id": check_id,
                    "status": statuses[0],
                    "observed_at": rows[0]["observed_at"],
                    "last_healthy_at": last_ok,
                    "flap_count": flaps,
                    "samples": len(rows),
                }
            )
        return summaries
