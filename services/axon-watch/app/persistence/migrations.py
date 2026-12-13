"""Idempotent, versioned schema migrations for the Watch SQLite store.

Sol spec phase 1 (docs/architecture/dashpro-continuous-monitoring-sol-spec-v1-2026-12-02.md):
add schema versioning and new workspace-scoped tables before any worker writes to them.
"""

from __future__ import annotations

import sqlite3

from app.signals.iso_time import utc_now_iso

# (version, description, script). Append-only; never edit an already-applied entry.
_MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "add workspace-scoped monitor snapshot table",
        """
        CREATE TABLE IF NOT EXISTS workspace_monitor_snapshots (
            snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL,
            check_id TEXT NOT NULL,
            status TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            record_json TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_workspace_monitor_snapshots_scope
            ON workspace_monitor_snapshots(workspace_id, check_id, snapshot_id DESC);
        """,
    ),
    (
        2,
        "add scoped monitor shadow-state and incident tables",
        """
        CREATE TABLE IF NOT EXISTS watch_monitor_state (
            workspace_id TEXT NOT NULL,
            monitor_id TEXT NOT NULL,
            config_revision TEXT NOT NULL,
            cadence_class TEXT NOT NULL,
            current_status TEXT NOT NULL,
            last_observed_at TEXT NOT NULL,
            last_success_at TEXT,
            last_unhealthy_at TEXT,
            last_unavailable_at TEXT,
            last_status_change_at TEXT NOT NULL,
            outage_generation INTEGER NOT NULL DEFAULT 0,
            outage_started_at TEXT,
            consecutive_successes INTEGER NOT NULL DEFAULT 0,
            consecutive_failures INTEGER NOT NULL DEFAULT 0,
            last_error_class TEXT,
            last_evidence_digest TEXT,
            next_due_at TEXT NOT NULL,
            backoff_exponent INTEGER NOT NULL DEFAULT 0,
            last_duration_ms INTEGER,
            lease_owner TEXT,
            lease_fence INTEGER NOT NULL DEFAULT 0,
            lease_expires_at TEXT,
            current_snapshot_id INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (workspace_id, monitor_id)
        );

        CREATE INDEX IF NOT EXISTS idx_watch_monitor_state_due
            ON watch_monitor_state(workspace_id, next_due_at);
        CREATE INDEX IF NOT EXISTS idx_watch_monitor_state_lease
            ON watch_monitor_state(workspace_id, lease_expires_at);

        CREATE TABLE IF NOT EXISTS watch_monitor_snapshots (
            snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL,
            monitor_id TEXT NOT NULL,
            poll_run_id TEXT NOT NULL,
            outage_generation INTEGER NOT NULL,
            config_revision TEXT NOT NULL,
            status TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            duration_ms INTEGER,
            detail TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            error_class TEXT,
            success_condition_version TEXT NOT NULL,
            source_evidence_at TEXT,
            observation_source TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_watch_monitor_snapshots_monitor
            ON watch_monitor_snapshots(workspace_id, monitor_id, observed_at DESC);
        CREATE INDEX IF NOT EXISTS idx_watch_monitor_snapshots_status
            ON watch_monitor_snapshots(workspace_id, status, observed_at DESC);

        CREATE TABLE IF NOT EXISTS watch_signals (
            signal_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            monitor_id TEXT NOT NULL,
            incident_generation INTEGER NOT NULL,
            dedupe_key TEXT NOT NULL,
            severity TEXT NOT NULL,
            state TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            first_observed_at TEXT NOT NULL,
            last_observed_at TEXT NOT NULL,
            acknowledged_at TEXT,
            acknowledged_by TEXT,
            resolved_at TEXT,
            resolved_by TEXT,
            latest_snapshot_id INTEGER,
            policy_hint TEXT NOT NULL,
            schema_version INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (workspace_id, signal_id),
            UNIQUE (workspace_id, dedupe_key)
        );

        CREATE INDEX IF NOT EXISTS idx_watch_signals_monitor
            ON watch_signals(workspace_id, monitor_id, state, last_observed_at DESC);

        CREATE TABLE IF NOT EXISTS watch_alert_outbox (
            outbox_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            signal_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            generation INTEGER NOT NULL,
            idempotency_key TEXT NOT NULL,
            state TEXT NOT NULL,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            attempt_budget INTEGER NOT NULL DEFAULT 5,
            next_attempt_at TEXT,
            lease_owner TEXT,
            lease_fence INTEGER NOT NULL DEFAULT 0,
            lease_expires_at TEXT,
            adapter_config_revision TEXT NOT NULL,
            last_error_class TEXT,
            terminal_reason TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            delivered_at TEXT,
            dead_lettered_at TEXT,
            PRIMARY KEY (workspace_id, outbox_id),
            UNIQUE (workspace_id, idempotency_key)
        );

        CREATE INDEX IF NOT EXISTS idx_watch_alert_outbox_due
            ON watch_alert_outbox(workspace_id, state, next_attempt_at);

        CREATE TABLE IF NOT EXISTS watch_delivery_attempts (
            attempt_id TEXT NOT NULL,
            outbox_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            signal_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            attempt_number INTEGER NOT NULL,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            result TEXT NOT NULL,
            retryable INTEGER NOT NULL,
            status_class TEXT,
            error_class TEXT,
            provider_receipt_ref TEXT,
            provider_receipt_digest TEXT,
            PRIMARY KEY (workspace_id, attempt_id),
            UNIQUE (workspace_id, outbox_id, attempt_number)
        );

        CREATE INDEX IF NOT EXISTS idx_watch_delivery_attempts_outbox
            ON watch_delivery_attempts(workspace_id, outbox_id, attempt_number DESC);
        """,
    ),
]


def ensure_migrations_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            description TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )


def applied_versions(connection: sqlite3.Connection) -> set[int]:
    ensure_migrations_table(connection)
    return {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}


def apply_migrations(connection: sqlite3.Connection) -> list[int]:
    """Apply any migration not yet recorded in schema_migrations. Returns newly applied versions."""
    ensure_migrations_table(connection)
    done = applied_versions(connection)
    newly_applied: list[int] = []
    for version, description, script in _MIGRATIONS:
        if version in done:
            continue
        connection.executescript(script)
        connection.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
            (version, description, utc_now_iso()),
        )
        newly_applied.append(version)
    connection.commit()
    return newly_applied
