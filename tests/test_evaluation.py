import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from llm_dev.evaluation import (
    CASES,
    PREDICTIONS,
    SAVED,
    LocalEndpoint,
    compare,
    evaluate,
    evaluation_for_dashboard,
    load_rows,
    summarize,
)
from llm_dev.files import Conflict, ProjectError
from tests.support import ProjectTest


class EvaluationTests(ProjectTest):
    def rows(self, path, *rows):
        return self.write(path, "\n".join(json.dumps(r, ensure_ascii=False) for r in rows))

    def test_sample_is_explicit_and_excluded_from_saved_results(self):
        self.result("init", "--preset", "minimal")
        self.cli("eval", code=2)
        sample = self.result("eval", "--sample")
        self.assertEqual(sample["passed"], 6)
        self.assertEqual(sample["source"], "sample")
        self.assertFalse((self.root / SAVED).exists())
        self.cli("eval", "--sample", "--save", code=2)
        self.assertEqual(evaluation_for_dashboard(self.root, 100)["source"], "sample")

    def test_answers_join_by_id_all_comparisons_and_budget_boundaries(self):
        self.rows(
            CASES,
            {
                "id": "A",
                "input": "q",
                "contains": ["Hello", "문구"],
                "excludes": ["금지"],
                "sources": ["2", "1"],
                "max_latency_ms": 10,
                "max_tokens": 100,
                "max_cost_usd": 0.01,
            },
            {"id": "B", "input": "q2", "equals": "정답", "sources": []},
        )
        self.rows(
            PREDICTIONS,
            {"id": "B", "answer": "정답", "sources": [], "cost_usd": 0.02},
            {
                "id": "A",
                "answer": "hello 문구",
                "sources": ["1", "2"],
                "latency_ms": 10,
                "tokens": 100,
                "cost_usd": 0.01,
            },
        )
        result = evaluate(self.root)
        self.assertEqual(result["cost_usd"], 0.03)
        self.assertEqual(result["passed"], 2)
        self.assertEqual([r["id"] for r in result["rows"]], ["A", "B"])

    def test_failures_include_no_sensitive_criteria_or_responses(self):
        self.rows(
            CASES,
            {
                "id": "case",
                "input": "private",
                "contains": ["secret term"],
                "excludes": ["hidden"],
                "sources": ["source id"],
                "max_latency_ms": 100,
                "max_tokens": 4,
                "max_cost_usd": 0.001,
            },
        )
        self.rows(
            PREDICTIONS,
            {
                "id": "case",
                "answer": "hidden answer",
                "sources": [],
                "latency_ms": 1000,
                "tokens": 56,
            },
        )
        result = self.result("eval", "--save", code=1)
        self.assertEqual(
            result["rows"][0]["failures"],
            ["contains", "excludes", "sources", "max_latency_ms", "max_tokens", "cost_usd"],
        )
        text = (self.root / SAVED).read_text(encoding="utf-8") + json.dumps(result)
        for value in ("private", "hidden", "secret term", "source id"):
            self.assertNotIn(value, text)

    def test_failure_on_missing_case_and_threshold_precision(self):
        self.rows(CASES, *[{"id": str(i), "input": "query", "equals": "yes"} for i in range(3)])
        self.rows(PREDICTIONS, {"id": "0", "answer": "yes"}, {"id": "2", "answer": "yes"})
        self.assertTrue(evaluate(self.root, threshold=66)["ok"])
        report = self.result("eval", "--min-pass", "67", code=1)
        self.assertFalse(report["ok"])
        self.assertEqual(report["rows"][1]["failures"], ["missing"])
        self.cli("eval", "--min-pass", "101", code=2)

    def test_p95_nearest_rank_and_missing_metric(self):
        rows = [compare({"id": str(i)}, {"answer": "", "latency_ms": i}) for i in range(1, 21)]
        summary = summarize(rows, source="file", threshold=90)
        self.assertEqual(summary["p95_ms"], 19)
        self.assertIsNone(summary["cost_usd"])
        self.assertEqual(
            compare({"id": "x", "sources": []}, {"answer": "hi"})["failures"], ["sources"]
        )

    def test_invalid_data_duplicate_ids_duplicate_keys_nonfinite_numbers(self):
        for content in [
            "",
            "[]",
            "null",
            '{"id":"A","id":"B","answer":"x"}',
            '{"id":"A","answer":"x","tokens":false}',
            '{"id":"A","answer":"x","latency_ms":NaN}',
            '{"id":"A","answer":"x","cost_usd":1e9999}',
            '{"id":"A","answer":"x","tokens":-1}',
            '{"id":"A","answer":"x","sources":"wrong"}',
            '{"id":"A","answer":"X","typo":50}',
            '{"id":"A","answer":"x"}\n{"id":"A","answer":"y"}',
            '{"id":"\\uD800","answer":"example"}',
        ]:
            with self.subTest(content=content):
                self.assertRaises(ProjectError, load_rows, self.write(PREDICTIONS, content))

    def test_unknown_case_fields_fail_instead_of_skipping_an_assertion(self):
        for row in [
            {"input": "ok"},
            {"input": "ok", "contain": ["test"]},
            {"input": "ok", "excludes": []},
            {"equals": "answer"},
            {"input": "ok", "max_tokens": 2.5},
            {"input": "ok", "contains": [None]},
            {"input": "ok", "sources": ["dup", "dup"]},
        ]:
            with self.subTest(row=row):
                self.assertRaises(
                    ProjectError, load_rows, self.rows(CASES, {"id": "abc", **row}), case=True
                )
        self.rows(CASES, {"id": "A", "input": "test", "equals": "answer"})
        self.rows(PREDICTIONS, {"id": "B", "answer": "answer"})
        self.assertRaises(ProjectError, evaluate, self.root)

    def test_baseline_regressions_and_recoveries(self):
        self.rows(
            CASES,
            {"id": "A", "input": "1", "equals": "x"},
            {"id": "B", "input": "2", "equals": "y"},
        )
        self.rows(PREDICTIONS, {"id": "A", "answer": "x"}, {"id": "B", "answer": "x"})
        self.assertRaises(ProjectError, evaluate, self.root, no_regressions=True)
        self.assertTrue(evaluate(self.root, threshold=50, save=True)["ok"])
        before = (self.root / SAVED).read_bytes()
        self.rows(PREDICTIONS, {"id": "B", "answer": "y"}, {"id": "A", "answer": "bad"})
        check = self.result("eval", "--min-pass", "50", "--no-regressions", "--save", code=1)
        self.assertEqual(check["regressed"], ["A"])
        self.assertEqual(check["recovered"], ["B"])
        self.assertEqual(before, (self.root / SAVED).read_bytes())
        self.rows(
            CASES,
            {"id": "A", "input": "changed", "equals": "x"},
            {"id": "B", "input": "2", "equals": "y"},
        )
        self.assertFalse(evaluate(self.root)["compared"])

    def test_concurrent_evaluation_cannot_overwrite_a_newer_baseline(self):
        self.rows(CASES, {"id": "qa", "input": "question", "equals": "yes"})
        self.rows(PREDICTIONS, {"id": "qa", "answer": "yes"})

        def while_waiting(case):
            self.write(SAVED, b"newer result")
            return compare(case, {"answer": "yes"})

        for existing in (False, True):
            path = self.root / SAVED
            path.unlink(missing_ok=True)
            if existing:
                evaluate(self.root, save=True)
            with patch.object(LocalEndpoint, "request", side_effect=while_waiting):
                self.assertRaises(
                    Conflict, evaluate, self.root, endpoint="http://localhost/ask", save=True
                )
            self.assertEqual(path.read_bytes(), b"newer result")

    def test_credential_like_ids_do_not_enter_reports_or_baselines(self):
        token = "sk-proj-" + "r7k" * 10
        self.rows(CASES, {"id": token, "input": "question", "equals": "yes"})
        _, err = self.cli("eval", "--json", "--save", code=2)
        self.assertNotIn(token, err)
        self.assertFalse((self.root / SAVED).exists())

    def test_does_not_read_outside_project_or_write_for_dry_evaluation(self):
        self.assertRaises(ProjectError, evaluate, self.root, cases_path="../outside.jsonl")
        self.assertIsNone(evaluation_for_dashboard(self.root, 100))
        self.assertFalse((self.root / ".llm-dev").exists())

    def test_unsupported_endpoints_are_rejected_before_connection(self):
        for url in [
            "http://example.invalid/ask",
            "http://127.0.0.1:0",
            "file:///tmp/answers",
            "http://a@127.0.0.1:8000/",
            "http://127.0.0.1:8000/ask?key=foo",
            "http://localhost:99999",
            "http://localhost/ask\n",
        ]:
            with self.subTest(url=url):
                self.assertRaises(ProjectError, LocalEndpoint, url, 2)
        for timeout in (float("nan"), float("inf"), 0, 121):
            self.assertRaises(ProjectError, LocalEndpoint, "http://localhost", timeout)

    def test_actual_local_http_contract_and_no_redirects(self):
        requests = []

        class Local(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((body, self.headers.get("X-API-Key")))
                question = body["question"]
                if question == "redirect":
                    self.send_response(302)
                    self.send_header("Location", "/other")
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                obj = {"answer": "yes", "sources": ["docs"]}
                if question == "envelope":
                    obj = {"success": True, "data": obj, "error": None}
                if question == "invalid":
                    obj = {"success": False, "error": "internal"}
                if question == "ambiguous":
                    obj = {"success": True, "data": obj, "error": "internal"}
                if question == "invalid-mode":
                    obj["mode"] = "unrecognized"
                self.wfile.write(json.dumps(obj).encode())

        questions = ["envelope", "plain", "redirect", "invalid", "ambiguous", "invalid-mode"]
        self.rows(
            CASES, *[{"id": q, "input": q, "equals": "yes", "sources": ["docs"]} for q in questions]
        )
        with HTTPServer(("127.0.0.1", 0), Local) as server:
            thread = threading.Thread(
                target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
            )
            thread.start()
            try:
                endpoint = f"http://localhost:{server.server_port}/ask"
                with patch.dict(os.environ, {"APP_API_KEY": "temporary"}):
                    data = evaluate(self.root, endpoint=endpoint, save=True)
            finally:
                server.shutdown()
                thread.join(2)
        self.assertEqual(data["passed"], 2)
        self.assertEqual(data["rows"][2]["failures"], ["http"])
        for row in data["rows"][3:]:
            self.assertEqual(row["failures"], ["invalid"])
        self.assertEqual(requests, [({"question": q}, "temporary") for q in questions])
        saved = evaluation_for_dashboard(self.root, 100)
        self.assertEqual(saved["source"], "endpoint")
        self.assertEqual(saved["rows"], data["rows"])
        self.assertNotIn("temporary", (self.root / SAVED).read_text(encoding="utf-8"))
        self.assertNotIn("internal", json.dumps(saved))

    def test_mode_conditions_distinguish_fallbacks_from_generation(self):
        self.rows(
            CASES,
            {
                "id": "mode",
                "input": "query",
                "contains": ["answer"],
                "allowed_modes": ["ollama", "model"],
            },
        )
        self.rows(PREDICTIONS, {"id": "mode", "answer": "answer", "mode": "fallback"})
        data = self.result("eval", code=1)
        self.assertEqual(data["fallbacks"], 1)
        self.assertEqual(data["rows"][0]["failures"], ["allowed_modes"])
        self.rows(PREDICTIONS, {"id": "mode", "answer": "answer", "mode": "ollama", "tokens": 100})
        report = self.result("eval", "--predictions", str(self.root / PREDICTIONS), "--save")
        self.assertTrue(report["ok"])
        self.assertEqual(report["rows"][0]["tokens"], 100)
        self.assertEqual(report["rows"][0]["mode"], "ollama")

    def test_explicit_sample_path_is_still_labeled_sample(self):
        self.result("init", "--stack", "none")
        report = self.result("eval", "--predictions", "evals/sample.jsonl")
        self.assertEqual(report["source"], "sample")
        self.cli("eval", "--predictions", "evals/sample.jsonl", "--save", code=2)
