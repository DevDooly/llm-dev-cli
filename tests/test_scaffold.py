import ast
import json
import re
from unittest.mock import patch
from xml.etree import ElementTree

from llm_dev.files import Conflict, ProjectError, atomic_write, inside, project_root
from llm_dev.project import CONFIG, DOCS, GUIDES, MODES, STACKS, Settings, configure, load_settings
from llm_dev.scaffold import plan, render
from tests.support import ProjectTest


class ScaffoldTests(ProjectTest):
    def test_preview_does_not_create_a_directory(self):
        self.root = self.root / "new"
        result = self.result("init", "--dry-run")
        self.assertGreater(result["counts"]["create"], 15)
        self.assertFalse(self.root.exists())
        self.assertTrue(result["dry_run"])

    def test_defaults_and_repeat_have_zero_side_effects(self):
        first = self.result("init")
        self.assertEqual(first["name"], self.root.name)
        self.assertEqual(first["docker_mode"], "local_efk")
        self.assertEqual(first["stack"], "fastapi")
        config = load_settings(self.root)
        self.assertEqual(config.docs, tuple(GUIDES))
        times = {p: p.stat().st_mtime_ns for p in self.root.rglob("*") if p.is_file()}
        repeat = self.result("init")
        self.assertEqual(repeat["counts"]["same"], len(times))
        self.assertEqual(times, {p: p.stat().st_mtime_ns for p in times})
        self.assertEqual(self.result("status")["done"], 0)
        self.assertFalse((self.root / ".llm-dev").exists())

    def test_minimal_does_not_enable_docker_on_reinitialization(self):
        self.result("init", "--preset", "minimal", "--no-rules", "--stack", "none")
        self.result("init")
        for name in ["app", "src", "AGENTS.md", ".cursorrules", "docker-compose.llm-dev.yml"]:
            self.assertFalse((self.root / name).exists(), name)
        self.assertEqual(len(list((self.root / DOCS).glob("*.md"))), 3)
        self.assertTrue(all(p["total"] for p in self.result("status")["phases"]))

    def test_doc_selection_by_alias_filename_and_no_dead_links(self):
        self.result(
            "init",
            "--docs",
            "foundation,auth,llm-auth-and-security.md,prompt-templates-catalog.md",
            "--preset",
            "minimal",
        )
        selected = self.root / DOCS
        self.assertEqual(len(list(selected.glob("*.md"))), 4)
        text = (selected / "README.md").read_text(encoding="utf-8")
        for filename in re.findall(r"\]\(\./([^)]+)\)", text):
            self.assertTrue((selected / filename).is_file())
        self.assertIn("llm-auth-and-security.md", text)

    def test_changing_managed_options_needs_explicit_confirmation(self):
        self.result("init", "--preset", "minimal")
        before = (self.root / CONFIG).read_bytes()
        self.cli("init", "--stack", "spring", code=1)
        self.assertFalse((self.root / "pom.xml").exists())
        self.assertEqual((self.root / CONFIG).read_bytes(), before)

    def test_custom_formatting_of_existing_config_is_preserved(self):
        config = self.write(CONFIG, '{"name":"manual","fail_on":"warning","ignore":["tmp/"]}')
        before = config.read_bytes()
        self.result("init")
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(self.result("doctor")["fail_on"], "warning")

    def test_keep_then_force_backup_protects_users_files(self):
        self.result("init")
        path = self.write("app/main.py", b"preserve\r\n")
        doc = self.write("README.md", "handwritten\n")
        ignore = self.write(".gitignore", "my-private-data/\n")
        kept = self.result("init")
        self.assertEqual(kept["counts"]["keep"], 3)
        self.assertEqual(path.read_bytes(), b"preserve\r\n")
        dry = self.result("init", "--force", "--dry-run")
        self.assertEqual(dry["counts"]["update"], 1)
        self.assertFalse((self.root / ".llm-dev").exists())
        changed = self.result("init", "--force")
        self.assertEqual(
            (self.root / changed["backup"] / "app/main.py").read_bytes(), b"preserve\r\n"
        )
        self.assertIn(b"FastAPI", path.read_bytes())
        self.assertEqual(doc.read_bytes(), b"handwritten\n")
        self.assertEqual(ignore.read_bytes(), b"my-private-data/\n")

    def test_invalid_settings_are_rejected_before_writing(self):
        for argv in [
            ["--docs", "foundation,typo"],
            ["--name", "../unsafe"],
            ["--name", "x\nbad"],
            ["--docker-mode", "remote_es"],
            ["--docker-mode", "remote_es", "--es-host", "a\nBad On"],
            ["--es-port", "65536"],
            ["--docker-mode", "remote_es", "--es-host", "x", "--es-port", "0"],
        ]:
            with self.subTest(argv=argv):
                self.cli("init", *argv, code=2)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_invalid_or_future_project_config_is_actionable(self):
        for obj in [
            {"version": 2},
            {"docs": ["bad"]},
            {"stack": ["spring"]},
            {"fail_on": "maybe"},
            {"rules": 1},
            {"ignore": "../private"},
            {"min_pass": True},
            {"ignore": ["../data"]},
            {"typo": 1},
            {"name": 123},
            {"es_host": "https://logs.test"},
        ]:
            with self.subTest(obj=obj):
                self.write(CONFIG, json.dumps({"name": "project", **obj}))
                self.assertRaises(ProjectError, load_settings, self.root)

    def test_all_stack_and_infrastructure_combinations_render(self):
        for mode in MODES:
            for stack in STACKS:
                with self.subTest(mode=mode, stack=stack):
                    opts = {"es_host": "logs.test", "es_port": 9443} if mode == "remote_es" else {}
                    files = render(
                        configure(self.root, None, stack=stack, docker_mode=mode, **opts)
                    )
                    self.assertEqual("app/main.py" in files, stack == "fastapi")
                    self.assertEqual("pom.xml" in files, stack == "spring")
                    if stack == "fastapi":
                        for path in (p for p in files if p.endswith(".py")):
                            ast.parse(files[path], filename=path)
                    if stack == "spring":
                        ElementTree.fromstring(files["pom.xml"])
                        self.assertIn("Application.java", " ".join(files))
                    self.assertEqual(
                        "logging/fluent-bit.conf" in files, mode in ("remote_es", "local_efk")
                    )
                    self.assertEqual("docker-compose.llm-dev.yml" in files, mode != "none")
                    if mode != "none":
                        compose = files["docker-compose.llm-dev.yml"].decode()
                        self.assertEqual("  elasticsearch:" in compose, mode == "local_efk")
                        self.assertRegex(compose, r"^name: 'llm-[a-z0-9_-]+'")
                        self.assertIn("127.0.0.1:6333:6333", compose)
                        self.assertNotIn("container_name:", compose)
                    if mode == "remote_es":
                        conf = files["logging/fluent-bit.conf"].decode()
                        self.assertIn("logs.test", conf)
                        self.assertIn("9443", conf)
                        self.assertIn("tls           On", conf)

    def test_failure_rolls_back_new_and_updated_files(self):
        original = self.write("app/main.py", b"old\n")
        prepared = plan(self.root, Settings("example"), force=True)

        def fail(path, data, **kwargs):
            if path.name == "service.py":
                raise OSError("simulated disk error")
            return atomic_write(path, data, **kwargs)

        with patch("llm_dev.scaffold.atomic_write", side_effect=fail):
            self.assertRaises(OSError, prepared.apply)
        self.assertFalse((self.root / "README.md").exists())
        self.assertFalse((self.root / CONFIG).exists())
        self.assertEqual(original.read_bytes(), b"old\n")

    def test_concurrent_edits_before_commit_are_not_overwritten(self):
        target = self.write("app/main.py", "first")
        prepared = plan(self.root, Settings("demo"), force=True)
        target.write_bytes(b"newer")
        self.assertRaises(Conflict, prepared.apply)
        self.assertEqual(target.read_bytes(), b"newer")
        self.assertFalse((self.root / "README.md").exists())

    def test_unexpected_parent_file_stops_the_plan(self):
        self.write("app", "existing")
        self.assertRaises(ProjectError, plan, self.root, Settings("example"))
        self.assertFalse((self.root / CONFIG).exists())

    def test_symlink_to_another_directory_is_not_followed(self):
        outside = self.base / "external"
        outside.mkdir()
        self.link(self.root / "app", outside)
        self.assertRaises(ProjectError, plan, self.root, Settings("project"))
        self.assertRaises(ProjectError, project_root, self.root / "app")
        self.assertFalse(list(outside.iterdir()))

    def test_normalized_paths_only(self):
        for name in ("/absolute", "../secret", "..\\secret", "app/file:stream", "a//b", "./env"):
            with self.subTest(name=name):
                self.assertRaises(ProjectError, inside, self.root, name)

    def test_partial_config_honors_minimal_defaults(self):
        self.write(CONFIG, '{"name":"small","preset":"minimal"}')
        self.result("init")
        self.assertFalse((self.root / "docker-compose.llm-dev.yml").exists())
        self.assertEqual(len(list((self.root / DOCS).glob("*.md"))), 3)
