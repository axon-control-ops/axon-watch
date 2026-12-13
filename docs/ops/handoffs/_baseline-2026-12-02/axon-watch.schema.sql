CREATE TABLE watch_commands (
            command_id TEXT PRIMARY KEY,
            updated_at TEXT NOT NULL,
            record_json TEXT NOT NULL
        );
CREATE INDEX idx_watch_commands_updated_at
            ON watch_commands(updated_at DESC, command_id ASC);
CREATE TABLE watch_events (
            event_id TEXT PRIMARY KEY,
            sequence INTEGER NOT NULL UNIQUE,
            occurred_at TEXT NOT NULL,
            record_json TEXT NOT NULL
        );
CREATE INDEX idx_watch_events_sequence
            ON watch_events(sequence DESC);
CREATE TABLE watch_delivery_receipts (
            receipt_id TEXT PRIMARY KEY,
            signal_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            attempted_at TEXT NOT NULL,
            result TEXT NOT NULL,
            record_json TEXT NOT NULL
        );
CREATE INDEX idx_watch_delivery_receipts_attempted_at
            ON watch_delivery_receipts(attempted_at DESC, receipt_id ASC);
CREATE INDEX idx_watch_delivery_receipts_signal
            ON watch_delivery_receipts(signal_id, attempted_at DESC);
CREATE TABLE watch_delivery_dedupe (
            dedupe_key TEXT PRIMARY KEY
        );
CREATE TABLE watch_signal_acknowledgements (
            signal_id TEXT PRIMARY KEY,
            acknowledged_at TEXT NOT NULL,
            acknowledged_by TEXT NOT NULL
        );
CREATE INDEX idx_watch_signal_acknowledgements_at
            ON watch_signal_acknowledgements(acknowledged_at DESC);
CREATE TABLE watch_sentry_issue_attendances (
            issue_id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            confirm_release TEXT NOT NULL,
            attended_at TEXT NOT NULL,
            attended_by TEXT NOT NULL,
            mode TEXT NOT NULL
        );
CREATE INDEX idx_watch_sentry_issue_attendances_workspace
            ON watch_sentry_issue_attendances(workspace_id, attended_at DESC);
CREATE TABLE monitor_snapshots (
            snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            check_id TEXT NOT NULL,
            status TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            record_json TEXT NOT NULL
        );
CREATE TABLE sqlite_sequence(name,seq);
CREATE INDEX idx_monitor_snapshots_check
            ON monitor_snapshots(check_id, snapshot_id DESC);
