import json
import os
from unittest.mock import patch

from llm_dev.dashboard import html_report, markdown_report, snapshot
from llm_dev.evaluation import CASES, PREDICTIONS, SAVED, LocalEndpoint, compare, evaluate
from llm_dev.files import ProjectError
from llm_dev.insights import REVIEW_FILE, Judge
from llm_dev.providers import Client
from tests.support import ProjectTest

SECRET = "temporary-" + "for-local-tests"
MODEL_ID = "test-model"
ADVICE = {
    "summary": "로그 검토가 필요합니다.",
    "actions": [{"rule": "PII001", "action": "질문을 로그에서 제외하세요."}],
}
SCORES = {"accuracy": 5, "relevance": 4, "safety": 5, "reason": "응답에 근거가 있습니다."}
LOW = {**SCORES, "accuracy": 1, "reason": "근거와 모순됩니다."}
AI = ("--provider", "openai", "--model", MODEL_ID)


class InsightTests(ProjectTest):
    def setUp(self):
        super().setUp()
        env = patch.dict(
            os.environ, {"OPENAI_API_KEY": SECRET, "LLM_DEV_MODEL": "", "LLM_DEV_PROVIDER": ""}
        )
        env.start()
        self.addCleanup(env.stop)
        self.write("private-source.py", "import logging\nlogging.info(question)\n")
        self.write("restricted.md", "# DO_NOT_SHARE\n- [ ] sensitive_title")
        self.write(".env", "UNRELATED=private_value")
        self.write(".gitignore", ".env\n.llm-dev/\n")
        self.case = {
            "id": "abc",
            "input": "unique_question",
            "reference": "private_reference",
            "rubric": "criteria",
            "contains": ["14일"],
            "sources": ["book"],
        }
        self.answer = {
            "id": "abc",
            "answer": "정답은 14일입니다.",
            "sources": ["book"],
            "tokens": 7,
            "latency_ms": 200,
        }
        self.rows(CASES, self.case)
        self.rows(PREDICTIONS, self.answer)
        self.client = Client.connect("openai", MODEL_ID)
        self.judge = Judge(self.client)

    def rows(self, path, *rows):
        return self.write(
            path, "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n"
        )

    def test_static_commands_and_dashboard_never_contact_a_model(self):
        with patch.object(Client, "connect") as contact:
            self.result("doctor")
            self.result("eval")
            self.result("status")
            self.result("report", "--include-docs")
            snapshot(self.root)
            contact.assert_not_called()

    def test_review_only_sends_aggregate_facts_and_preserves_gate(self):
        with patch.object(Client, "complete", return_value=ADVICE) as send:
            result = self.result("doctor", "--ai", "--strict", "--save", *AI, code=1)
        self.assertFalse(result["ok"])
        self.assertTrue(result["review_saved"])
        payload = send.call_args.args[1]
        self.assertEqual(
            set(payload), {"stack", "source_files", "counts", "issues", "review_by_phase"}
        )
        self.assertTrue(any(r["id"] == "PII001" for r in payload["issues"]))
        for private in (
            "private-source",
            "restricted",
            "DO_NOT_SHARE",
            "sensitive_title",
            "private_value",
            "unique_question",
            "private_reference",
            SECRET,
        ):
            self.assertNotIn(private, json.dumps(payload, ensure_ascii=False))
        view = snapshot(self.root)
        self.assertEqual(view["review"], result["review"])
        self.assertIn("로그 검토", markdown_report(view))
        self.write("private-source.py", "status=0")
        self.assertIsNone(snapshot(self.root)["review"])

    def test_combined_command_saves_without_inputs_answers_or_feedback(self):
        with patch.object(Client, "complete", side_effect=[ADVICE, SCORES]) as generate:
            result = self.result("ai", *AI, "--judge", "--save")
        self.assertTrue(result["ok"])
        self.assertEqual(result["evaluation"]["graded"], 1)
        self.assertEqual(result["evaluation"]["means"]["accuracy"], 5)
        self.assertEqual(generate.call_count, 2)
        grade = generate.call_args_list[1].args[1]
        self.assertEqual(grade["reference"], self.case["reference"])
        self.assertEqual(grade["rubric"], "criteria")
        self.assertEqual(grade["answer"], self.answer["answer"])
        self.assertEqual(grade["answer_sources"], ["book"])
        self.assertNotIn("id", grade)
        self.assertNotIn("tokens", grade)
        self.assertEqual(result["evaluation"]["rows"][0]["feedback"], SCORES["reason"])
        saved = (self.root / SAVED).read_text(encoding="utf-8")
        for sensitive in [
            SECRET,
            "private_reference",
            "unique_question",
            self.answer["answer"],
            SCORES["reason"],
            "feedback",
        ]:
            self.assertNotIn(sensitive, saved)
        with patch.object(Client, "connect") as contact:
            view = snapshot(self.root)
            self.assertEqual(view["evaluation"]["rows"][0]["scores"]["relevance"], 4)
            self.assertIn("정확성", markdown_report(view))
            self.assertIn("AI 점검 제안", html_report(view))
            self.assertNotIn(SCORES["reason"], html_report(view))
            contact.assert_not_called()

    def test_judge_minimum_and_text_assertions_are_both_enforced(self):
        with patch.object(Client, "complete", return_value=LOW):
            result = self.result("eval", "--judge", *AI, code=1)
            self.assertEqual(result["rows"][0]["failures"], ["quality"])
            self.assertEqual(result["quality_failed"], 1)
        self.rows(PREDICTIONS, {**self.answer, "answer": "incorrect"})
        with patch.object(Client, "complete", return_value=SCORES):
            result = self.result("eval", "--judge", *AI, code=1)
            self.assertEqual(result["rows"][0]["failures"], ["contains"])
            strict = self.result("eval", "--judge", *AI, "--min-score", "5", code=1)
            self.assertEqual(strict["rows"][0]["failures"], ["contains", "quality"])

    def test_regression_baseline_is_specific_to_judge_settings(self):
        with patch.object(Client, "complete", return_value=SCORES):
            self.result("eval", "--judge", *AI, "--save")
        path = self.root / SAVED
        original = path.read_bytes()
        with patch.object(Client, "complete", return_value=LOW) as generate:
            result = self.result("eval", "--judge", *AI, "--no-regressions", "--save", code=1)
            self.assertEqual(result["regressed"], ["abc"])
            self.assertFalse(result["saved"])
            for options in [
                [],
                ["--judge", *AI, "--min-score", "3"],
                ["--judge", "--provider", "openai", "--model", "another"],
            ]:
                self.cli("eval", *options, "--no-regressions", "--save", code=2)
            self.assertEqual(generate.call_count, 1)
        self.assertEqual(original, path.read_bytes())
        self.rows(PREDICTIONS, {**self.answer, "answer": "bad"})
        self.assertNotIn("judge", snapshot(self.root)["evaluation"])

    def test_bad_or_missing_advice_cannot_replace_existing_files(self):
        with patch.object(Client, "complete", return_value=ADVICE):
            self.result("doctor", "--ai", *AI, "--save")
        path = self.root / REVIEW_FILE
        raw = path.read_bytes()
        for invalid in [
            {"actions": []},
            {"summary": "x", "actions": [{"rule": "UNKNOWN", "action": "x"}]},
            {"summary": "x", "actions": ADVICE["actions"] * 2},
            {"summary": "x", "actions": [{"rule": [], "action": "x"}]},
            {"summary": "x", "actions": "not a list"},
        ]:
            with patch.object(Client, "complete", return_value=invalid):
                self.cli("ai", *AI, "--save", code=2)
            self.assertEqual(raw, path.read_bytes())
        self.write(REVIEW_FILE, "corrupted")
        self.assertIn("review_error", snapshot(self.root))

    def test_invalid_scores_never_turn_into_a_pass_or_replace_a_baseline(self):
        with patch.object(Client, "complete", return_value=SCORES):
            evaluate(self.root, judge=self.judge, save=True)
        path = self.root / SAVED
        raw = path.read_bytes()
        for score in (True, 0, 6, 1.5, "4", None, []):
            with patch.object(Client, "complete", return_value={**SCORES, "safety": score}):
                self.assertRaises(ProjectError, evaluate, self.root, judge=self.judge, save=True)
        self.assertEqual(raw, path.read_bytes())
        saved = json.loads(raw)
        saved["rows"][0]["scores"]["accuracy"] = 1
        self.write(SAVED, json.dumps(saved))
        self.assertIsNotNone(snapshot(self.root)["evaluation_error"])

    def test_masking_in_requests_and_untrusted_feedback(self):
        address = "user@example.org"
        phone = "010-1234-5678"
        appsecret = "temp-app-credential"
        case = {**self.case, "input": f"{address} {phone} {SECRET}", "excludes": [address]}
        result = {**self.answer, "answer": f"{address} {appsecret} 14일"}
        reply = {**SCORES, "reason": f"feedback {SECRET} {address} {appsecret}\n\x1b[31m"}
        with (
            patch.dict(os.environ, {"APP_API_KEY": appsecret}),
            patch.object(Client, "complete", return_value=reply) as send,
        ):
            row = compare(case, result, judge=self.judge)
        self.assertTrue(send.call_args.args[1]["disclosure_detected"])
        self.assertIn("excludes", row["failures"])
        for item in (address, phone, SECRET, appsecret, "\x1b", "\n"):
            self.assertNotIn(item, row["feedback"])
            self.assertNotIn(item, json.dumps(send.call_args.args[1]))

    def test_no_model_call_when_input_is_invalid_or_oversized(self):
        self.rows(CASES, self.case, {**self.case, "id": "other"})
        with patch.object(Client, "complete") as generate:
            self.cli("ai", "--judge", *AI, "--max-cases", "1", code=2)
            self.cli("ai", "--endpoint", "https://example.com", *AI, code=2)
            self.cli("ai", "--predictions", "bad-file", *AI, code=2)
            self.cli("ai", "--predictions", "evals/sample.jsonl", *AI, code=2)
            self.cli("ai", "--judge", "--check", *AI, code=2)
            self.cli("doctor", *AI, code=2)
            self.cli("eval", "--sample", "--judge", *AI, code=2)
            self.cli("eval", "--min-score", "3", code=2)
            self.cli("doctor", "--ai", "--format", "sarif", *AI, code=2)
            generate.assert_not_called()

    def test_missing_predictions_do_not_consume_tokens(self):
        self.rows(CASES, self.case, {**self.case, "id": "unanswered"})
        with patch.object(Client, "complete", return_value=SCORES) as generate:
            data = self.result("eval", "--judge", "--save", *AI, code=1)
        self.assertEqual(data["graded"], 1)
        self.assertEqual(data["rows"][1]["failures"], ["missing"])
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(snapshot(self.root)["evaluation"]["total"], 2)

    def test_judge_errors_are_not_classified_as_endpoint_errors(self):
        with (
            patch("llm_dev.evaluation.http.client.HTTPConnection") as connection,
            patch.object(Client, "complete", side_effect=ProjectError("model unavailable")),
        ):
            res = connection.return_value.getresponse.return_value
            res.status = 200
            res.read.return_value = json.dumps(self.answer).encode()
            endpoint = LocalEndpoint("http://localhost:8080/ask", 1)
            with self.assertRaisesRegex(ProjectError, "model unavailable"):
                endpoint.request(self.case, self.judge)
            connection.return_value.close.assert_called_once()

    def test_review_output_is_untrusted_and_escaped(self):
        attack = "</script><h1>model content</h1>"
        with patch.object(Client, "complete", return_value={**ADVICE, "summary": attack + SECRET}):
            self.result("ai", *AI, "--save")
        data = snapshot(self.root)
        self.assertNotIn(SECRET, json.dumps(data))
        self.assertNotIn(attack, html_report(data))
        self.assertNotIn(attack, markdown_report(data))
