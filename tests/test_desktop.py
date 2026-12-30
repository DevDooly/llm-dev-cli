import io
import json
import os
import runpy
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from llm_dev import desktop
from llm_dev.cli import main
from llm_dev.dashboard import html_report
from llm_dev.files import ProjectError
from llm_dev.server import PING, QUIT, SELECT, Dashboard, serve
from tests.support import ProjectTest
from tests.test_dashboard import request, running


def post(server, session, path=SELECT, payload=None, **extra):
    return request(
        server,
        path,
        verb="POST",
        body=json.dumps({} if payload is None else payload),
        headers={
            "Origin": f"http://127.0.0.1:{server.server_port}",
            "X-LLM-Dev": session,
            "Content-Type": "application/json",
            **extra,
        },
    )


class DesktopTests(ProjectTest):
    def test_only_native_no_argument_launch_opens_browser(self):
        launcher = Path(__file__).resolve().parents[1] / "tools" / "launcher.py"
        for native, argv, expected in [
            (True, [], ["view", "--choose", "--open", "--port", "0"]),
            (True, ["doctor", "--json"], ["doctor", "--json"]),
            (True, ["menu"], ["menu"]),
            (False, [], []),
        ]:
            with (
                self.subTest(native=native, args=argv),
                patch.object(sys, "frozen", native, create=True),
                patch.object(sys, "argv", [str(launcher), *argv]),
                patch("llm_dev.cli.main", return_value=0) as run,
                self.assertRaises(SystemExit),
            ):
                runpy.run_path(str(launcher), run_name="__main__")
            run.assert_called_once_with(expected)

    def test_explicit_terminal_menu_remains_available(self):
        with (
            patch.object(sys.stdin, "isatty", return_value=True),
            patch.object(sys.stdout, "isatty", return_value=True),
            patch("llm_dev.interactive.menu", return_value=0) as menu,
        ):
            self.assertEqual(main(["menu"]), 0)
            menu.assert_called_once()

    def test_choose_skips_working_directory_and_rejects_remote(self):
        with (
            patch("llm_dev.cli.project_root", side_effect=AssertionError("read cwd")),
            patch("llm_dev.server.serve") as start,
        ):
            self.assertEqual(main(["view", "--choose", "--open", "-p", "0"]), 0)
            start.assert_called_once_with(
                None,
                host="127.0.0.1",
                port=0,
                edit=False,
                auto_open=True,
                ca_file=None,
                stop_on_eof=False,
            )
        with patch.dict(os.environ, {"LLM_DEV_VIEW_TOKEN": "temporary-local-token"}):
            self.assertRaises(ProjectError, Dashboard, None, "0.0.0.0", 0, False, False)
        self.assertRaises(ProjectError, Dashboard, None, "127.0.0.1", 0, True, True)

    def test_auto_open_uses_available_port_and_exits_on_idle(self):
        opened = threading.Event()
        with (
            patch("llm_dev.server.open_dashboard", side_effect=lambda url: opened.set()) as launch,
            redirect_stdout(io.StringIO()),
            ThreadPoolExecutor(1) as pool,
        ):
            # Bound the lifetime even if a browser assertion fails.
            with patch("llm_dev.server.IDLE_SECONDS", 0):
                task = pool.submit(serve, None, port=0, auto_open=True)
                self.assertTrue(opened.wait(2))
                address = launch.call_args.args[0]
                self.assertRegex(address, r"^http://127\.0\.0\.1:[1-9]\d*/$")
                launch.assert_called_once()
                task.result(timeout=6)

    def test_picker_preserves_spaces_unicode_and_handles_user_cancel(self):
        with patch(
            "llm_dev.desktop._dialog", side_effect=[str(self.root), "", "relative", OSError]
        ):
            self.assertEqual(desktop.choose_folder(), self.root)
            self.assertIsNone(desktop.choose_folder())
            self.assertRaises(ProjectError, desktop.choose_folder)
            self.assertRaises(ProjectError, desktop.choose_folder)

    def test_apple_picker_receives_fixed_script_and_returns_a_folder(self):
        with (
            patch.object(desktop.sys, "platform", "darwin"),
            patch("llm_dev.desktop.subprocess.run") as run,
        ):
            run.return_value.stdout = str(self.root) + "\n"
            self.assertEqual(desktop.choose_folder(), self.root)
            self.assertEqual(
                run.call_args.args[0], ["/usr/bin/osascript", "-e", desktop.MAC_PICKER]
            )
            self.assertIn("on error number -128", desktop.MAC_PICKER)
            run.return_value.stdout = "\n"
            self.assertIsNone(desktop.choose_folder())
            run.side_effect = subprocess.CalledProcessError(1, "osascript")
            self.assertRaises(ProjectError, desktop.choose_folder)

    def test_browser_failure_shows_local_address(self):
        address = "http://127.0.0.1:40001/"
        with (
            patch("webbrowser.open", return_value=False),
            patch("llm_dev.desktop._dialog") as fallback,
        ):
            desktop.open_dashboard(address)
            fallback.assert_called_once_with(address)

    def test_no_project_exposes_only_launcher_and_requires_same_origin(self):
        with (
            running(None, edit=True) as server,
            patch("llm_dev.server.snapshot", side_effect=AssertionError("unexpected scan")),
            patch("llm_dev.server.choose_folder", return_value=None) as picker,
        ):
            state = request(server)[1]
            self.assertIsNone(state["project"])
            self.assertIsNone(state["edit_key"])
            self.assertNotIn("ai", state)
            self.assertTrue(state["workspace"]["launcher"])
            session = state["workspace"]["session"]
            for endpoint in ("/api/diagnostics", "/api/tasks", "/api/doc?path=README.md"):
                self.assertEqual(request(server, endpoint)[0], 409)
            for endpoint in ("/api/task", "/api/ai", "/api/ai/status", "/api/ai/cancel"):
                self.assertEqual(post(server, session, endpoint)[0], 403)
            for endpoint in (SELECT, PING, QUIT):
                for bad in (
                    {"Origin": "https://third.party"},
                    {"Sec-Fetch-Site": "cross-site"},
                    {"X-LLM-Dev": "incorrect"},
                    {"Host": "unrelated.invalid"},
                ):
                    self.assertEqual(post(server, session, endpoint, **bad)[0], 403)
                self.assertEqual(post(server, session, endpoint, {"path": str(self.root)})[0], 400)
                self.assertEqual(
                    post(server, session, endpoint, **{"Content-Type": "text/plain"})[0], 400
                )
            picker.assert_not_called()
            self.assertEqual(post(server, session)[1], {"changed": False})
            self.assertEqual(state, request(server)[1])
            self.assertEqual(post(server, session, PING)[0], 200)
            self.assertEqual(post(server, session, QUIT)[1], {"closed": True})

    def test_switch_rotates_all_capabilities_and_rebuilds_diagnostics(self):
        first = self.write("README.md", "- [ ] first\n")
        second = self.base / "other project"
        second.mkdir()
        other = second / "README.md"
        other.write_bytes(first.read_bytes())
        (second / "issue.py").write_bytes(b"eval(data)\n")
        with (
            running(None, True) as server,
            patch("llm_dev.server.choose_folder", side_effect=[self.root, second]),
        ):
            blank = request(server)[1]["workspace"]["session"]
            self.assertTrue(post(server, blank)[1]["changed"])
            old = request(server)[1]
            old_key = old["workspace"]["session"]
            self.assertTrue(old["diagnostics"]["ok"])
            self.assertNotIn(str(self.base), str(old))
            self.assertTrue(post(server, old_key)[1]["changed"])
            new = request(server)[1]
            self.assertFalse(new["diagnostics"]["ok"])
            self.assertEqual(new["project"]["name"], second.name)
            self.assertEqual(new["workspace"]["folder"], second.name)
            self.assertNotEqual(new["workspace"]["session"], old_key)
            self.assertNotEqual(new["ai"]["session"], old["ai"]["session"])
            self.assertNotEqual(new["edit_key"], old["edit_key"])
            for key in (blank, old_key, new["ai"]["session"], new["edit_key"]):
                self.assertEqual(post(server, key)[0], 403)
                self.assertEqual(post(server, key, QUIT)[0], 403)
            self.assertEqual(post(server, old["ai"]["session"], "/api/ai")[0], 403)
            task = {
                "id": old["checklist"]["tasks"][0]["id"],
                "done": True,
                "revision": old["checklist"]["files"][0]["revision"],
            }
            self.assertEqual(post(server, old["edit_key"], "/api/task", task)[0], 403)
            self.assertEqual(post(server, new["edit_key"], "/api/task", task)[0], 200)
            self.assertEqual(first.read_bytes(), b"- [ ] first\n")
            self.assertEqual(other.read_bytes(), b"- [x] first\n")
            report = html_report(new)
            for secret in (new["edit_key"], new["workspace"]["session"], new["ai"]["session"]):
                self.assertNotIn(secret, report)

    def test_cancel_or_invalid_folder_keeps_original_project(self):
        self.write("README.md", "# untampered")
        bad = self.base / "bad"
        bad.mkdir()
        (bad / ".llm-dev.json").write_text("{", encoding="utf-8")
        with (
            running(self.root) as server,
            patch(
                "llm_dev.server.choose_folder",
                side_effect=[None, bad, self.base / "missing", Path(self.root.anchor)],
            ),
        ):
            state = request(server)[1]
            key = state["workspace"]["session"]
            self.assertFalse(state["workspace"]["launcher"])
            self.assertEqual(post(server, key, QUIT)[0], 403)
            self.assertEqual(post(server, key)[1], {"changed": False})
            for _ in range(3):
                code, problem, _ = post(server, key)
                self.assertEqual(code, 400)
                self.assertNotIn(str(self.base), str(problem))
                self.assertEqual(request(server)[1]["workspace"]["session"], key)
                self.assertEqual(
                    request(server, "/api/doc?path=README.md")[1]["content"], "# untampered"
                )

    def test_selection_is_exclusive_but_does_not_block_reads_or_ping(self):
        waiting, release = threading.Event(), threading.Event()

        def wait_for_picker():
            waiting.set()
            self.assertTrue(release.wait(5))
            return self.root

        with (
            running(None) as server,
            patch("llm_dev.server.choose_folder", side_effect=wait_for_picker) as picker,
            ThreadPoolExecutor(1) as pool,
        ):
            session = request(server)[1]["workspace"]["session"]
            task = pool.submit(post, server, session)
            try:
                self.assertTrue(waiting.wait(2))
                self.assertIsNone(request(server)[1]["project"])
                self.assertEqual(post(server, session)[0], 409)
                self.assertEqual(post(server, session, QUIT)[0], 409)
                server.idle_until = time.monotonic() - 1
                server.service_actions()
                self.assertFalse(server.stopping)
                self.assertEqual(post(server, session, PING)[0], 200)
                self.assertGreater(server.idle_until, time.monotonic())
                picker.assert_called_once()
            finally:
                release.set()
            self.assertEqual(task.result(timeout=3)[0], 200)
            state = request(server)[1]
            self.assertIsNone(state["edit_key"])
            self.assertEqual(state["project"]["name"], self.root.name)

    def test_demo_and_remote_do_not_offer_folder_selection(self):
        with Dashboard(self.root, "127.0.0.1", 0, True, True) as demo:
            self.assertNotIn("workspace", demo.report())
            self.assertIsNone(demo.post_key(SELECT))
        with running(self.root) as server:
            session = request(server)[1]["workspace"]["session"]
            server.token = "temporary-local-token"
            headers = {"Authorization": "Bearer " + server.token}
            self.assertNotIn("workspace", request(server, headers=headers)[1])
            self.assertEqual(post(server, session, **headers)[0], 403)
