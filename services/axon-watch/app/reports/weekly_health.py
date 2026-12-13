"""Weekly health report: pure collectors for Sentry, Supabase and old-key use.

Nothing in this module touches the network, the vault or the database. Callers pass in:
  * `get(url, headers)` -> (status, parsed_json_or_None, response_headers), so tests use canned replies;
  * the tokens (already read from the vault) as plain strings;
  * `files`, an iterable of (path, text) from the repository scan.

A key VALUE never leaves this module: reports hold names, counts, roles and file paths only.
See docs/architecture/weekly-health-report-stage1.md for what is built and what is deferred.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

Reply = tuple[int, Any, dict[str, str]]
Get = Callable[[str, dict[str, str]], Reply]

SENTRY_BASE = "https://sentry.io/api/0"
SUPABASE_BASE = "https://api.supabase.com/v1"
SENTRY_MAX_PAGES = 5
TOP_ISSUES = 5
MAX_PATHS = 20
TITLE_LIMIT = 120

# Names whose presence in a file means "this file still talks about a legacy Supabase key".
LEGACY_NAMES = (
    "SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_ANON_KEY",
    "NEXT_PUBLIC_SUPABASE_ANON_KEY",
    "EXPO_PUBLIC_SUPABASE_ANON_KEY",
    "EDUDASH_SERVICE_ROLE_KEY",
    "EDUSITE_SERVICE_ROLE_KEY",
    "app.settings.service_role_key",
)
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.([A-Za-z0-9_-]{10,})\.[A-Za-z0-9_-]{10,}")
_SECRET_IN_TEXT = re.compile(
    r"(?i)\b(authorization|bearer|token|secret|password|api[_-]?key)\b\s*[:=]?\s*[^\s,;]{8,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|sb_(?:secret|publishable)_[A-Za-z0-9_-]+"
)


def redact(text: object, limit: int = TITLE_LIMIT) -> str:
    """Shorten free text from outside (issue titles) and blank anything key-shaped."""
    return _SECRET_IN_TEXT.sub("[redacted]", str(text or ""))[:limit]


def _jwt_role(payload_part: str) -> str:
    try:
        padded = payload_part + "=" * (-len(payload_part) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded))
        role = data.get("role") if isinstance(data, dict) else None
        return role if isinstance(role, str) and role else "other"
    except (ValueError, UnicodeDecodeError):
        return "other"


def scan_legacy_keys(files: Iterable[tuple[str, str]]) -> dict[str, Any]:
    """Count legacy-key references in file texts. Returns names, counts, roles and paths; never text."""
    name_files: dict[str, int] = {}
    roles: dict[str, int] = {}
    files_with_names = 0
    service_role_paths: list[str] = []
    for path, text in files:
        found = [name for name in LEGACY_NAMES if name in text]
        if found:
            files_with_names += 1
            for name in found:
                name_files[name] = name_files.get(name, 0) + 1
        file_roles = {_jwt_role(match.group(1)) for match in _JWT.finditer(text)}
        for role in file_roles:
            roles[role] = roles.get(role, 0) + 1
        if "service_role" in file_roles and len(service_role_paths) < MAX_PATHS:
            service_role_paths.append(path)
    return {
        "files_naming_legacy_variables": files_with_names,
        "variable_name_file_counts": dict(sorted(name_files.items())),
        "hard_coded_jwt_file_counts_by_role": dict(sorted(roles.items())),
        "files_with_service_role_jwt": sorted(service_role_paths),
    }


def _parse_next_cursor(link_header: str | None) -> str | None:
    """Sentry paging: stop when the `next` link says results="false"."""
    if not link_header:
        return None
    for part in link_header.split(","):
        if 'rel="next"' in part and 'results="true"' in part:
            match = re.search(r'cursor="([^"]+)"', part)
            if match:
                return match.group(1)
    return None


def _parse_time(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def sentry_section(get: Get, token: str | None, org: str | None, project: str | None, now: datetime) -> dict[str, Any]:
    if not token or not org or not project:
        missing = [name for name, value in (("token", token), ("org", org), ("project", project)) if not value]
        return {"status": "not_configured", "reason": "missing " + ", ".join(missing)}
    headers = {"Authorization": f"Bearer {token}"}
    issues: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(SENTRY_MAX_PAGES):
        url = (
            f"{SENTRY_BASE}/organizations/{quote(org)}/issues/?query=is%3Aunresolved"
            f"&statsPeriod=7d&limit=100&project={quote(project)}"
        )
        if cursor:
            url += f"&cursor={quote(cursor)}"
        status, body, response_headers = get(url, headers)
        if status != 200 or not isinstance(body, list):
            return {"status": "unavailable", "reason": f"Sentry answered {status}"}
        issues.extend(item for item in body if isinstance(item, dict))
        cursor = _parse_next_cursor(response_headers.get("Link") or response_headers.get("link"))
        if not cursor:
            break
    week_ago = now - timedelta(days=7)
    new_issues = [i for i in issues if (_parse_time(i.get("firstSeen")) or week_ago) > week_ago]

    def count(issue: dict[str, Any]) -> int:
        try:
            return int(issue.get("count") or 0)
        except (TypeError, ValueError):
            return 0

    top = sorted(issues, key=count, reverse=True)[:TOP_ISSUES]
    return {
        "status": "ok",
        "unresolved_in_period": len(issues),
        "new_this_week": len(new_issues),
        "truncated": cursor is not None,
        "top_issues": [
            {"short_id": redact(i.get("shortId"), 40), "title": redact(i.get("title")), "events": count(i), "level": redact(i.get("level"), 16)}
            for i in top
        ],
    }


def _lint_counts(body: Any) -> dict[str, int] | None:
    lints = body.get("lints") if isinstance(body, dict) else None
    if not isinstance(lints, list):
        return None
    counts = {"ERROR": 0, "WARN": 0, "INFO": 0}
    for lint in lints:
        level = str(lint.get("level", "")).upper() if isinstance(lint, dict) else ""
        if level in counts:
            counts[level] += 1
    return counts


def supabase_section(get: Get, token: str | None, ref: str | None) -> dict[str, Any]:
    if not token or not ref:
        return {"status": "not_configured", "reason": "missing " + ", ".join(n for n, v in (("token", token), ("project ref", ref)) if not v)}
    headers = {"Authorization": f"Bearer {token}"}
    base = f"{SUPABASE_BASE}/projects/{quote(ref)}"
    result: dict[str, Any] = {"status": "ok"}
    failures: list[str] = []

    for label, path in (("security_advisors", "advisors/security"), ("performance_advisors", "advisors/performance")):
        status, body, _ = get(f"{base}/{path}", headers)
        counts = _lint_counts(body) if status == 200 else None
        if counts is None:
            result[label] = {"status": "unavailable", "reason": f"Supabase answered {status} (advisor endpoints are experimental)"}
            failures.append(label)
        else:
            result[label] = {"status": "ok", **counts}

    status, body, _ = get(f"{base}/functions", headers)
    if status == 200 and isinstance(body, list):
        by_status: dict[str, int] = {}
        for fn in body:
            key = str(fn.get("status", "UNKNOWN")).upper() if isinstance(fn, dict) else "UNKNOWN"
            by_status[key] = by_status.get(key, 0) + 1
        result["functions"] = {"status": "ok", "total": len(body), "by_status": dict(sorted(by_status.items())), "throttled": by_status.get("THROTTLED", 0)}
    else:
        result["functions"] = {"status": "unavailable", "reason": f"Supabase answered {status}"}
        failures.append("functions")

    # Edge function error counts need the logs endpoint (24 h per call); deferred until its SQL source is confirmed.
    result["failing_functions"] = {"status": "deferred", "reason": "needs the logs endpoint; not built in stage 1"}

    status, body, _ = get(f"{base}/api-keys", headers)
    if status == 200 and isinstance(body, list):
        types: dict[str, int] = {}
        for key in body:  # count types only; the key values in this reply are never copied
            kind = str(key.get("type", "unknown")) if isinstance(key, dict) else "unknown"
            types[kind] = types.get(kind, 0) + 1
        result["key_types"] = {"status": "ok", **dict(sorted(types.items()))}
    else:
        result["key_types"] = {"status": "unavailable", "reason": f"Supabase answered {status}"}
        failures.append("key_types")

    status, body, _ = get(f"{base}/api-keys/legacy", headers)
    if status == 200 and isinstance(body, dict) and isinstance(body.get("enabled"), bool):
        result["legacy_keys_enabled"] = body["enabled"]
    else:
        # The docs say this endpoint will be removed some day and to read a 404 as "unknown", not "off".
        result["legacy_keys_enabled"] = None
        result["legacy_keys_note"] = f"unknown (Supabase answered {status})"
        failures.append("legacy_keys")
    if failures:
        result["status"] = "partial"
    return result


def traffic_light(report: dict[str, Any]) -> str:
    """red: a service_role key is committed, an advisor ERROR, or a throttled function.
    amber: legacy keys still on or unknown, advisor WARN, new Sentry issues, or a section could not be read.
    green: none of those."""
    sentry, supabase, keys = report.get("sentry", {}), report.get("supabase", {}), report.get("repo_scan", {})
    if keys.get("files_with_service_role_jwt"):
        return "red"
    if (supabase.get("security_advisors") or {}).get("ERROR", 0) > 0 or (supabase.get("functions") or {}).get("throttled", 0) > 0:
        return "red"
    amber = (
        supabase.get("legacy_keys_enabled") is not False
        or (supabase.get("security_advisors") or {}).get("WARN", 0) > 0
        or (supabase.get("performance_advisors") or {}).get("WARN", 0) > 0
        or sentry.get("new_this_week", 0) > 0
        or sentry.get("status") != "ok"
        or supabase.get("status") != "ok"
        or keys.get("files_naming_legacy_variables", 0) > 0
        or bool(keys.get("hard_coded_jwt_file_counts_by_role"))
    )
    return "amber" if amber else "green"


def build_app_report(
    app: dict[str, Any],
    secrets: dict[str, str],
    get: Get,
    files: Iterable[tuple[str, str]],
    now: datetime | None = None,
) -> dict[str, Any]:
    """One app's section. `app` is an entry of config/weekly-health.json; `secrets` maps secret NAMES to values."""
    now = now or datetime.now(timezone.utc)
    report: dict[str, Any] = {
        "app": app.get("id"),
        "label": app.get("label"),
        "generated_at": now.isoformat(),
        "sentry": sentry_section(get, secrets.get(str(app.get("sentry_token_secret") or "SENTRY_AUTH_TOKEN")), app.get("sentry_org"), app.get("sentry_project"), now),
        "supabase": supabase_section(get, secrets.get(str(app.get("supabase_token_secret") or "SUPABASE_ACCESS_TOKEN")), app.get("supabase_project_ref")),
        "repo_scan": scan_legacy_keys(files),
        "limits": [
            "Referenced in code is not the same as used at runtime: Supabase gives no usage indicator.",
            "Only the repository branches listed in the config were scanned.",
        ],
    }
    report["light"] = traffic_light(report)
    return report
