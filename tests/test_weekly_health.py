"""Tests for the weekly health report collectors (canned replies; no network, no vault, no database)."""

from __future__ import annotations

import base64
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

WATCH_SERVICE_ROOT = Path(__file__).resolve().parents[1] / "services" / "axon-watch"
for module_name in list(sys.modules):
    if module_name == "app" or module_name.startswith("app."):
        sys.modules.pop(module_name, None)
sys.path.insert(0, str(WATCH_SERVICE_ROOT))

from app.reports import weekly_health as wh  # noqa: E402

NOW = datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)


def fake_jwt(role: str) -> str:
    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
    return f"{part({'alg': 'HS256'})}.{part({'role': role, 'ref': 'abcdefghij'})}.c2lnbmF0dXJlc2lnbmF0dXJl"


class Router:
    """A fake `get`: maps a URL substring to (status, body, headers) and records every call."""

    def __init__(self, routes: dict[str, tuple]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, headers: dict[str, str]):
        self.calls.append((url, headers))
        for needle, reply in self.routes.items():
            if needle in url:
                return reply() if callable(reply) else reply
        return 404, None, {}


class ScanTests(unittest.TestCase):
    def test_counts_names_and_roles_and_never_returns_text(self) -> None:
        service, anon = fake_jwt("service_role"), fake_jwt("anon")
        files = [
            ("check.mjs", f"const k = '{service}'"),
            ("app.json", f'"key": "{anon}"'),
            (".env.example", "SUPABASE_SERVICE_ROLE_KEY=\nNEXT_PUBLIC_SUPABASE_ANON_KEY="),
            ("clean.ts", "export const x = 1"),
            ("README.md", "use eyJxxx... here"),
        ]
        out = wh.scan_legacy_keys(files)
        self.assertEqual(out["files_naming_legacy_variables"], 1)
        self.assertEqual(out["hard_coded_jwt_file_counts_by_role"], {"anon": 1, "service_role": 1})
        self.assertEqual(out["files_with_service_role_jwt"], ["check.mjs"])
        blob = json.dumps(out)
        self.assertNotIn(service, blob)
        self.assertNotIn(anon, blob)

    def test_service_role_path_list_is_capped(self) -> None:
        jwt = fake_jwt("service_role")
        out = wh.scan_legacy_keys((f"f{i}.js", jwt) for i in range(50))
        self.assertEqual(len(out["files_with_service_role_jwt"]), wh.MAX_PATHS)


class SentryTests(unittest.TestCase):
    def issue(self, n: int, first_seen: str, count: str = "5", title: str = "Boom") -> dict:
        return {"shortId": f"RN-{n}", "title": title, "count": count, "firstSeen": first_seen, "level": "error"}

    def test_follows_pages_counts_new_and_ranks_by_events(self) -> None:
        page1 = (200, [self.issue(1, "2026-12-12T10:00:00Z", "9"), self.issue(2, "2026-10-01T10:00:00Z", "50")],
                 {"Link": '<x>; rel="next"; results="true"; cursor="c2"'})
        page2 = (200, [self.issue(3, "2026-12-13T10:00:00Z", "1")], {"Link": '<x>; rel="next"; results="false"; cursor="c3"'})
        calls = {"n": 0}

        def route():
            calls["n"] += 1
            return page2 if "cursor=c2" in router.calls[-1][0] else page1

        router = Router({"/issues/": route})
        out = wh.sentry_section(router, "tok", "edudashpro", "react-native", NOW)
        self.assertEqual((out["status"], out["unresolved_in_period"], out["new_this_week"], out["truncated"]), ("ok", 3, 2, False))
        self.assertEqual([i["short_id"] for i in out["top_issues"]], ["RN-2", "RN-1", "RN-3"])
        self.assertEqual(calls["n"], 2)
        self.assertTrue(all(h["Authorization"] == "Bearer tok" for _, h in router.calls))
        self.assertIn("statsPeriod=7d", router.calls[0][0])

    def test_title_with_a_key_is_redacted_and_cut(self) -> None:
        router = Router({"/issues/": (200, [self.issue(1, "2026-12-13T10:00:00Z", title="boom " + fake_jwt("anon") + " x" * 200)], {})})
        title = wh.sentry_section(router, "tok", "o", "p", NOW)["top_issues"][0]["title"]
        self.assertIn("[redacted]", title)
        self.assertLessEqual(len(title), wh.TITLE_LIMIT)

    def test_not_configured_and_errors_are_stated_not_hidden(self) -> None:
        self.assertEqual(wh.sentry_section(Router({}), "tok", None, None, NOW)["status"], "not_configured")
        self.assertIn("project", wh.sentry_section(Router({}), "tok", "org", None, NOW)["reason"])
        self.assertEqual(wh.sentry_section(Router({"/issues/": (401, None, {})}), "bad", "o", "p", NOW), {"status": "unavailable", "reason": "Sentry answered 401"})

    def test_stops_after_the_page_limit(self) -> None:
        always_more = (200, [self.issue(1, "2026-12-13T10:00:00Z")], {"Link": '<x>; rel="next"; results="true"; cursor="again"'})
        router = Router({"/issues/": always_more})
        out = wh.sentry_section(router, "t", "o", "p", NOW)
        self.assertEqual(len(router.calls), wh.SENTRY_MAX_PAGES)
        self.assertTrue(out["truncated"])


class SupabaseTests(unittest.TestCase):
    def routes(self, **over) -> dict:
        base = {
            "advisors/security": (200, {"lints": [{"level": "ERROR"}, {"level": "WARN"}, {"level": "WARN"}]}, {}),
            "advisors/performance": (200, {"lints": [{"level": "INFO"}]}, {}),
            "/functions": (200, [{"slug": "a", "status": "ACTIVE"}, {"slug": "b", "status": "THROTTLED"}], {}),
            "/api-keys/legacy": (200, {"enabled": True}, {}),
            "/api-keys": (200, [{"type": "legacy", "api_key": "SECRET-VALUE-1"}, {"type": "publishable", "api_key": "SECRET-VALUE-2"}], {}),
        }
        base.update(over)
        return base

    def test_summarises_everything_and_never_copies_key_values(self) -> None:
        router = Router(self.routes())
        out = wh.supabase_section(router, "pat", "abcd")
        self.assertEqual(out["security_advisors"], {"status": "ok", "ERROR": 1, "WARN": 2, "INFO": 0})
        self.assertEqual(out["functions"]["by_status"], {"ACTIVE": 1, "THROTTLED": 1})
        self.assertEqual(out["key_types"], {"status": "ok", "legacy": 1, "publishable": 1})
        self.assertIs(out["legacy_keys_enabled"], True)
        self.assertEqual(out["failing_functions"]["status"], "deferred")
        self.assertNotIn("SECRET-VALUE", json.dumps(out))
        self.assertTrue(all("reveal" not in url for url, _ in router.calls), "never asks for key values")
        self.assertTrue(all(url.startswith("https://api.supabase.com/v1/projects/abcd/") for url, _ in router.calls))

    def test_legacy_endpoint_404_reads_unknown_not_off(self) -> None:
        out = wh.supabase_section(Router(self.routes(**{"/api-keys/legacy": (404, None, {})})), "pat", "abcd")
        self.assertIsNone(out["legacy_keys_enabled"])
        self.assertEqual(out["status"], "partial")

    def test_experimental_advisor_failing_is_partial_not_fatal(self) -> None:
        out = wh.supabase_section(Router(self.routes(**{"advisors/security": (500, None, {})})), "pat", "abcd")
        self.assertEqual(out["security_advisors"]["status"], "unavailable")
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["performance_advisors"]["status"], "ok")

    def test_not_configured(self) -> None:
        self.assertEqual(wh.supabase_section(Router({}), None, "abcd")["status"], "not_configured")


class LightTests(unittest.TestCase):
    def healthy(self) -> dict:
        return {
            "sentry": {"status": "ok", "new_this_week": 0},
            "supabase": {"status": "ok", "legacy_keys_enabled": False, "security_advisors": {"ERROR": 0, "WARN": 0}, "performance_advisors": {"WARN": 0}, "functions": {"throttled": 0}},
            "repo_scan": {"files_naming_legacy_variables": 0, "hard_coded_jwt_file_counts_by_role": {}, "files_with_service_role_jwt": []},
        }

    def test_green_amber_red(self) -> None:
        report = self.healthy()
        self.assertEqual(wh.traffic_light(report), "green")
        report["supabase"]["legacy_keys_enabled"] = True
        self.assertEqual(wh.traffic_light(report), "amber")
        report["supabase"]["legacy_keys_enabled"] = None
        self.assertEqual(wh.traffic_light(report), "amber", "unknown is not off")
        report["supabase"]["legacy_keys_enabled"] = False
        report["repo_scan"]["files_with_service_role_jwt"] = ["x.js"]
        self.assertEqual(wh.traffic_light(report), "red")

    def test_advisor_error_and_throttled_function_are_red(self) -> None:
        report = self.healthy()
        report["supabase"]["security_advisors"]["ERROR"] = 1
        self.assertEqual(wh.traffic_light(report), "red")
        report = self.healthy()
        report["supabase"]["functions"]["throttled"] = 1
        self.assertEqual(wh.traffic_light(report), "red")

    def test_a_section_that_could_not_be_read_is_never_green(self) -> None:
        report = self.healthy()
        report["sentry"] = {"status": "not_configured"}
        self.assertEqual(wh.traffic_light(report), "amber")


class BuildTests(unittest.TestCase):
    def test_build_app_report_wires_secret_names_and_stays_clean(self) -> None:
        router = Router({"/issues/": (200, [], {}), "advisors": (200, {"lints": []}, {}), "/functions": (200, [], {}), "/api-keys/legacy": (200, {"enabled": False}, {}), "/api-keys": (200, [{"type": "publishable"}], {})})
        app = {"id": "edudash", "label": "EduDash Pro", "supabase_project_ref": "ref1", "sentry_org": "o", "sentry_project": "p"}
        out = wh.build_app_report(app, {"SENTRY_AUTH_TOKEN": "s-tok", "SUPABASE_ACCESS_TOKEN": "pat"}, router, [("a.ts", "export {}")], NOW)
        self.assertEqual((out["app"], out["light"]), ("edudash", "green"))
        self.assertEqual(out["generated_at"], NOW.isoformat())
        self.assertTrue(any(h["Authorization"] == "Bearer s-tok" for _, h in router.calls))
        self.assertTrue(any(h["Authorization"] == "Bearer pat" for _, h in router.calls))
        self.assertNotIn("s-tok", json.dumps(out))

    def test_config_file_is_valid_and_has_no_secrets(self) -> None:
        text = (Path(__file__).resolve().parents[1] / "config" / "weekly-health.json").read_text(encoding="utf-8")
        data = json.loads(text)
        self.assertEqual([a["id"] for a in data["apps"]], ["edusite", "edudash"])
        self.assertIsNone(data["apps"][0]["sentry_project"], "EduSite's Sentry project is a value still to be filled in")
        self.assertNotRegex(text, r"eyJ[A-Za-z0-9_-]{10,}")


if __name__ == "__main__":
    unittest.main()
