import json
from unittest.mock import patch

from llm_dev.doctor import diagnose, sarif
from llm_dev.inspection import redact
from tests.support import ProjectTest


def by_id(data, name):
    return next(c for c in data["checks"] if c["id"] == name)


class DoctorTests(ProjectTest):
    def test_generated_stacks_have_evidence_and_fail_on_one_error(self):
        for stack in ("spring", "fastapi"):
            with self.subTest(stack=stack):
                self.root = self.base / stack
                self.result("init", "--stack", stack)
                good = self.result("doctor", "--strict")
                self.assertEqual(good["counts"]["pass"], 11)
                fake = "sk-proj-" + "ab7h89" * 6
                self.write("src/config.py", f"# header\nkey = '{fake}'\n")
                failed = self.result("doctor", code=1)
                self.assertFalse(failed["ok"])
                self.assertEqual(failed["counts"]["error"], 1)
                self.assertEqual(failed["counts"]["pass"], 10)
                self.assertNotIn(fake, json.dumps(failed))
                evidence = by_id(failed, "SEC001")["evidence"][0]
                self.assertEqual((evidence["path"], evidence["line"]), ("src/config.py", 2))

    def test_keys_and_redaction_across_providers(self):
        tokens = [
            "sk-ant-api03-" + "z0m9" * 8,
            "ghp_" + "a" * 36,
            "AIza" + "q" * 35,
            "github_pat_" + "b" * 56,
            "sk-" + "K" * 32,
        ]
        self.write("secrets.yml", "\n".join("item: " + s for s in tokens))
        data = diagnose(self.root)
        self.assertEqual(by_id(data, "SEC001")["count"], len(tokens))
        for token in tokens:
            self.assertNotIn(token, redact("question > " + token))
            self.assertNotIn(token, json.dumps(sarif(data)))

    def test_placeholder_and_env_injection_are_not_hardcoded(self):
        self.write(
            ".env.example",
            "OPENAI_API_KEY=sk-proj-" + "x" * 24 + "\nGEMINI_API_KEY=AIza" + "x" * 24 + "\n",
        )
        self.write("app.py", "import os\napi_key = os.getenv('APP_API_KEY')\n")
        self.write("app.ts", "const apiKey = process.env.MODEL_KEY;\n")
        self.write(".gitignore", ".env\n")
        self.assertEqual(by_id(diagnose(self.root), "SEC001")["state"], "pass")

    def test_ignore_rule_for_env_nested_negation_and_no_secret_read(self):
        self.write(".env", b"\xff\xff")
        self.write("sub/.env.local", "password=" + "q" * 24)
        self.write(".gitignore", "# .env\n.env.example\n")
        data = diagnose(self.root)
        self.assertEqual(by_id(data, "SEC002")["count"], 2)
        self.assertEqual(by_id(data, "SEC001")["count"], 0)
        self.assertEqual(by_id(data, "SCAN001")["count"], 0)
        self.write(".gitignore", "/.env\n**/.env.*\n!.env.example\n")
        self.assertEqual(by_id(diagnose(self.root), "SEC002")["state"], "pass")
        self.write("sub/.gitignore", "!.env.local")
        self.assertEqual(by_id(diagnose(self.root), "SEC002")["count"], 1)

    def test_python_comments_and_examples_do_not_satisfy_required_signals(self):
        self.write(
            "app.py",
            """from fastapi import FastAPI
# trace_id logger.info redact RateLimiter()
note = "mask_pii(question); exec(foo); json.dumps()"
# success, data, error
""",
        )
        report = self.result("doctor")
        self.assertTrue(report["ok"])
        self.assertEqual(by_id(report, "RUN001")["state"], "pass")
        self.assertEqual(by_id(report, "OBS001")["state"], "warning")
        self.assertEqual(by_id(report, "PII002")["state"], "warning")
        self.assertEqual(by_id(report, "API001")["state"], "warning")
        self.assertFalse(self.result("doctor", "--strict", code=1)["ok"])

    def test_python_aliases_raw_log_and_dynamic_execution(self):
        self.write(
            "main.py",
            """import subprocess as sp
from os import system as execute
import logging
# sandbox
execute(command)
sp.run(args, shell=True)
logging.info("answer %s", question)
logging.info(mask_pii(question))
""",
        )
        report = diagnose(self.root)
        self.assertEqual(by_id(report, "RUN001")["count"], 2)
        self.assertEqual(by_id(report, "PII001")["count"], 1)
        self.assertEqual(by_id(report, "PII001")["evidence"][0]["line"], 7)

    def test_container_and_ts_checks(self):
        self.write(
            "compose.yaml",
            "services:\n  agent:\n    privileged: true\n    volumes:\n      - /var/run/docker.sock:/var/run/docker.sock\n",
        )
        self.write("service.ts", "// eval(input)\nconsole.log(prompt);\n")
        result = diagnose(self.root)
        self.assertEqual(by_id(result, "RUN002")["count"], 2)
        self.assertEqual(by_id(result, "RUN001")["count"], 0)
        self.assertEqual(by_id(result, "PII001")["count"], 1)

    def test_ignored_build_outputs_and_limited_files_do_not_pass_silently(self):
        for folder in ("node_modules", ".venv", "target", "build", ".git", ".llm-dev", "generated"):
            self.write(f"src/{folder}/danger.py", "eval(input)")
        self.write("src/a.py", "incomplete(")
        self.write("bad.json", b"\xff")
        self.write("large.md", b"a" * (2 * 1024 * 1024 + 1))
        report = diagnose(self.root, ignore=("src/generated/",))
        self.assertEqual(by_id(report, "RUN001")["count"], 0)
        self.assertEqual(by_id(report, "SCAN001")["count"], 3)
        self.assertEqual(report["counts"]["error"], 0)
        self.assertFalse(diagnose(self.root, fail_on="warning", ignore=("src/generated",))["ok"])

    def test_directory_budget_marks_result_as_partial(self):
        self.write("a.py", "")
        self.write("b.py", "")
        with patch("llm_dev.inspection.MAX_FILES", 1):
            report = diagnose(self.root)
        self.assertEqual(report["files"], 1)
        self.assertEqual(by_id(report, "SCAN001")["count"], 1)

    def test_sarif_has_relative_encoded_path_and_line(self):
        self.write("폴더/a b.py", "\nexec(program)\n")
        body, _ = self.cli("doctor", "--format", "sarif", code=1)
        report = json.loads(body)
        self.assertEqual(report["version"], "2.1.0")
        finding = report["runs"][0]["results"][0]
        self.assertEqual(finding["ruleId"], "RUN001")
        at = finding["locations"][0]["physicalLocation"]
        self.assertIn("a%20b.py", at["artifactLocation"]["uri"])
        self.assertEqual(at["region"]["startLine"], 2)
        self.assertNotIn(str(self.root), body)

    def test_unrelated_project_skips_web_requirements(self):
        self.write("info.md", "# Hello")
        report = diagnose(self.root)
        self.assertEqual(by_id(report, "API003")["state"], "skip")
        self.assertEqual(by_id(report, "RUN002")["state"], "skip")

    def test_only_real_application_can_supply_positive_signals(self):
        self.write("latest.py", "from fastapi import FastAPI\napp = FastAPI()\n")
        self.write(
            "tests/test_api.py", "mask_pii(question)\nresult = RateLimiter()\nexec(payload)\n"
        )
        data = diagnose(self.root)
        self.assertEqual(by_id(data, "PII002")["state"], "warning")
        self.assertEqual(by_id(data, "API002")["state"], "warning")
        self.assertEqual(by_id(data, "RUN001")["state"], "error")

    def test_dynamic_credentials_are_not_string_literals(self):
        self.write(
            "app.py", "api_key = request.headers.get('X-API-Key')\npassword = client_password\n"
        )
        self.assertEqual(by_id(diagnose(self.root), "SEC001")["count"], 0)

    def test_redaction_covers_multiline_key_material_in_documents(self):
        marker = "-----" + "BEGIN PRIVATE KEY-----"
        block = marker + "\nprivate body\n-----END PRIVATE KEY-----\n# next"
        self.assertNotIn("private body", redact(block))
        self.assertTrue(redact(block).endswith("# next"))
        self.assertEqual(redact(block).count("\n"), block.count("\n"))
