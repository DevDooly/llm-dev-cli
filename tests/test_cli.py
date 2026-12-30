import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from llm_dev import __version__
from llm_dev.cli import build_parser, execute, main
from llm_dev.interactive import ai_setup, choose, menu
from tests.support import ProjectTest


class CliTests(ProjectTest):
    def test_package_entry_non_tty_is_nonblocking(self):
        for argv in ([], ["--version"]):
            result = subprocess.run(
                [sys.executable, "-m", "llm_dev", *argv],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=10,
                check=True,
            )
            self.assertIn(__version__ if argv else "llm-dev init", result.stdout.decode("utf-8"))

    def test_help_for_all_commands(self):
        for name in (
            "init",
            "doctor",
            "status",
            "task",
            "eval",
            "ai",
            "view",
            "demo",
            "report",
            "menu",
        ):
            with (
                self.subTest(name=name),
                redirect_stdout(io.StringIO()) as out,
                self.assertRaises(SystemExit) as ctx,
            ):
                main([name, "--help"])
            self.assertEqual(ctx.exception.code, 0)
            self.assertIn("llm-dev " + name, out.getvalue())

    def test_machine_readable_errors_have_no_traceback(self):
        out, err = self.cli("init", "--docs", "unknown", "--json", code=2)
        self.assertEqual(out, "")
        self.assertEqual(json.loads(err)["exit_code"], 2)
        self.assertNotIn("Traceback", err)

    def test_legacy_flags_and_positional_path(self):
        p = build_parser()
        argv = [
            "init",
            str(self.root),
            "-n",
            "legacy-project",
            "--stack",
            "fastapi",
            "--no-docker",
            "--no-rules",
            "--docs",
            "foundation,auth",
        ]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(execute(p.parse_args(argv)), 0)
        self.assertTrue((self.root / "docs/llm-development/llm-auth-and-security.md").exists())
        self.assertFalse((self.root / ".cursorrules").exists())
        self.assertFalse((self.root / "docker-compose.llm-dev.yml").exists())
        self.cli("init", str(self.root), code=2)

    def test_read_commands_do_not_create_missing_root(self):
        self.root = self.root / "missing"
        for name in ("status", "doctor", "eval", "report", "view"):
            self.cli(name, code=2)
        self.assertFalse(self.root.exists())

    def test_mutually_exclusive_selections(self):
        pairs = [
            ["init", "--no-docker", "--docker-mode", "remote_es"],
            ["doctor", "--strict", "--fail-on", "error"],
            ["doctor", "--format", "sarif", "--json"],
            ["eval", "--sample", "--predictions", "file.jsonl"],
            ["view", "--choose", "--dir", "."],
            ["task", "name", "--open", "--done"],
        ]
        for argv in pairs:
            with (
                self.subTest(argv=argv),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as e,
            ):
                main(argv)
            self.assertEqual(e.exception.code, 2)

    def test_ai_menu_builds_one_combined_request_without_secrets(self):
        options = build_parser().parse_args(["ai"])
        with (
            patch.dict(os.environ, {"LLM_DEV_API_KEY": ""}),
            patch(
                "llm_dev.interactive.choose",
                side_effect=["compatible", "key", "live", "yes", "yes"],
            ),
            patch(
                "llm_dev.interactive.prompt",
                side_effect=["https://company.example/v1", "corp", "http://localhost:8080/ask"],
            ),
            redirect_stdout(io.StringIO()),
        ):
            ai_setup(options)
        self.assertEqual(options.provider, "compatible")
        self.assertTrue(options.ask_key and options.save)
        self.assertEqual(options.endpoint, "http://localhost:8080/ask")
        self.assertNotIn("api_key", vars(options))

    def test_ai_menu_can_cancel_before_sending_answers(self):
        args = build_parser().parse_args(["ai", "--judge"])
        with (
            patch("llm_dev.interactive.choose", side_effect=["openai", "no"]),
            patch("llm_dev.interactive.prompt", return_value="test-model"),
            redirect_stdout(io.StringIO()),
        ):
            self.assertRaises(KeyboardInterrupt, ai_setup, args)

    def test_number_menu_fallback_and_cancel(self):
        options = [("a", "first"), ("b", "next")]
        with (
            patch.dict(os.environ, {"TERM": "dumb"}),
            patch("builtins.input", side_effect=["bad", "2", "1,2", "q"]),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(choose("choose", options), "b")
            self.assertEqual(choose("choose", options, multiple=True), ["a", "b"])
            self.assertRaises(KeyboardInterrupt, choose, "choose", options)

    def test_interactive_preview_is_cancelable(self):
        target = self.root / "wizard"
        with (
            patch(
                "llm_dev.interactive.choose",
                side_effect=["init", "minimal", "fastapi", "no", "quit"],
            ),
            patch("llm_dev.interactive.prompt", side_effect=[str(target), "wizard"]),
            redirect_stdout(io.StringIO()),
        ):
            result = menu(build_parser(), execute)
        self.assertEqual(result, 0)
        self.assertFalse(target.exists())

    def test_interactive_workflow_reuses_selected_directory(self):
        target = self.root / "app"
        with (
            patch(
                "llm_dev.interactive.choose",
                side_effect=["init", "minimal", "none", "yes", "doctor", "quit"],
            ),
            patch(
                "llm_dev.interactive.prompt",
                side_effect=lambda _key, default: (
                    str(target) if default.startswith("./my-") else default
                ),
            ),
            redirect_stdout(io.StringIO()),
        ):
            run = Mock(wraps=execute)
            menu(build_parser(), run)
        self.assertEqual(run.call_args.args[0].dir, str(target))
        self.assertTrue((target / ".llm-dev.json").is_file())
