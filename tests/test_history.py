"""Cross-session history, privacy boundaries and comparison semantics."""

import json
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

from llm_dev import history, library
from llm_dev.dashboard import html_report
from llm_dev.doctor import diagnose
from llm_dev.evaluation import SAVED, prepare_evaluation
from llm_dev.files import Conflict, ProjectError
from llm_dev.server import HISTORY_PATHS, Dashboard
from tests.fixture_api import SERVICE_TOKEN, TOKEN, examples, model
from tests.support import ProjectTest
from tests.test_dashboard import request, running
from tests.test_desktop import post
from tests.test_library import MemoryVault, save_data
from tests.test_web_ai import MANUAL, session


class HistoryTests(ProjectTest):
    def setUp(self):
        super().setUp()
        self.uid = library.identity(self.root)
        self.db = self.base / "user-state" / "projects.sqlite3"
        self.vault = MemoryVault()
        guard = patch("llm_dev.vault._access", self.vault)
        guard.start()
        self.addCleanup(guard.stop)
        examples(self.root)

    def runs(self, action="list", **params):
        return library.runs(self.root, action, {"project": self.uid, **params})

    def compare(self, current, previous=""):
        return self.runs("compare", current=current, previous=previous)

    def test_diagnosis_and_comparison_writes_queue_before_sqlite_timeout(self):
        diag = diagnose(self.root)
        self.assertTrue(library.record(self.root, "project", diag))
        connect = sqlite3.connect
        append = history.append
        start = threading.Barrier(4, timeout=5)

        def fast_timeout(db, *, timeout):
            # Expose overlapping writers deterministically even on a fast disk.
            return connect(db, timeout=0.005)

        def slow_append(*args):
            time.sleep(0.04)
            return append(*args)

        def store(index):
            start.wait()
            if index % 2:
                return library.record_comparison(self.root, self.uid, {"stamp": index})
            return library.record(self.root, "project", diag)

        with (
            patch.object(sqlite3, "connect", fast_timeout),
            patch.object(history, "append", slow_append),
            ThreadPoolExecutor(4) as pool,
        ):
            results = list(pool.map(store, range(12)))
        self.assertTrue(all(results))
        self.assertEqual(len(self.runs()["diagnosis"]), 7)
        self.assertEqual(
            {r["stamp"] for r in self.runs("comparisons")["items"]}, set(range(1, 12, 2))
        )

    def test_open_refresh_and_explicit_diagnosis(self):
        self.write("private-filename.py", "eval(data)")
        with running(self.root) as server:
            state = request(server)[1]
            ws = state["workspace"]
            key = ws["session"]
            old = self.runs()["diagnosis"][0]
            self.assertEqual(old["origin"], "open")
            self.write("private-filename.py", "print('ok')")
            server.expires = 0
            self.assertEqual(request(server)[1]["diagnostics"]["counts"]["error"], 0)
            self.assertEqual(self.runs()["diagnosis"], [old])
            status, data, _ = post(server, key, "/api/history/diagnose", {"project": self.uid})
            self.assertEqual(status, 200)
            current = data["diagnosis"]
            pair = self.compare(current, old["id"])
            self.assertEqual(pair["changes"]["RUN001"], "resolved")
            self.assertNotIn("private-filename", json.dumps(pair))
            self.assertNotIn("scope", pair["current"])
            self.assertEqual(self.compare(old["id"], current)["changes"]["RUN001"], "new")
            self.assertNotEqual(
                request(server)[1]["workspace"]["history_revision"], ws["history_revision"]
            )
        with running(self.root) as server:
            state = request(server)[1]
            self.assertNotEqual(key, state["workspace"]["session"])
            self.assertEqual(
                [d["origin"] for d in self.runs()["diagnosis"]], ["open", "web", "open"]
            )
            self.assertEqual(self.compare(current, old["id"]), pair)

    def test_cli_and_dashboard_share_real_results_not_samples_or_exports(self):
        self.result("doctor")
        self.result("eval")
        self.assertEqual(len(self.runs()["diagnosis"]), 1)
        first = self.runs()["evaluation"][0]
        self.assertEqual(first["origin"], "cli")
        self.assertTrue(first["ok"])
        self.assertEqual(first["p95_ms"], 210)
        self.write("evals/sample.jsonl", (self.root / "evals/predictions.jsonl").read_bytes())
        self.result("eval", "--sample")
        self.result("eval", "--predictions", "evals/sample.jsonl")
        self.cli("report", "--output", str(self.base / "report.html"))
        self.assertEqual(self.runs()["evaluation"], [first])
        self.write("evals/predictions.jsonl", '{"id":"loan","answer":"none"}')
        self.result("eval", code=1)
        second = self.runs()["evaluation"][0]
        self.assertFalse(second["ok"])
        self.assertEqual(
            self.compare(second["id"], first["id"])["changes"],
            {"loan": "regressed", "limit": "regressed"},
        )
        examples(self.root)
        with running(self.root) as server:
            key = request(server)[1]["workspace"]["session"]
            status, data, _ = post(server, key, "/api/history/evaluate", {"project": self.uid})
            self.assertEqual(status, 200)
            final = self.compare(data["evaluation"], second["id"])
            self.assertEqual(final["current"]["origin"], "web")
            self.assertEqual(final["changes"]["loan"], "recovered")
            self.assertFalse((self.root / SAVED).exists())
            self.assertEqual(len(self.runs()["evaluation"]), 3)
            self.write("evals/predictions.jsonl", "invalid")
            self.assertEqual(
                post(server, key, "/api/history/evaluate", {"project": self.uid})[0], 400
            )
            self.assertEqual(len(self.runs()["evaluation"]), 3)

    def test_ai_history_preserves_scores_and_review_without_raw_content(self):
        with session(self.root) as (server, send, hits, url):
            self.assertEqual(send("check")[0], 200)
            self.assertEqual(send("models")[0], 200)
            self.assertEqual(len(self.runs()["diagnosis"]), 1)
            self.assertEqual(self.runs()["evaluation"], [])
            status, result = send("both", source="file")
            self.assertEqual(status, 200)
            ids = result["history"]
            self.assertEqual(set(ids), set(history.KINDS))
            review = self.compare(ids["diagnosis"])["current"]
            self.assertEqual(review["review"]["summary"], result["review"]["summary"])
            self.assertEqual(review["origin"], "web")
            self.assertEqual(review["at"], self.runs()["evaluation"][0]["at"])
            failed = send("judge", **MANUAL)[1]["history"]["evaluation"]
            passed = send("judge", **{**MANUAL, "answer": "비공개 정답 5권"})[1]["history"][
                "evaluation"
            ]
            num_requests = len(hits)
            pair = self.compare(passed, failed)
            self.assertEqual(pair["changes"], {"manual": "recovered"})
            self.assertEqual(pair["previous"]["means"]["accuracy"], 1)
            self.assertEqual(pair["current"]["means"]["accuracy"], 5)
            self.assertEqual(pair["current"]["graded"], 1)
            self.assertEqual(pair["previous"]["rows"][0]["failures"], ["quality"])
            self.assertEqual(pair["notes"], [])
            file = self.compare(ids["evaluation"])["current"]
            self.assertEqual(file["quality_failed"], 1)
            self.assertNotIn("rows", self.runs()["evaluation"][0])
            self.assertNotIn("review", self.runs()["diagnosis"][0])
            data = request(server)[1]
            exported = html_report(data)
            self.assertEqual(len(hits), num_requests)
        self.assertNotIn("/assets/history.js", exported)
        self.assertNotIn(passed, exported + json.dumps(data))
        body = json.dumps([review, pair, file, self.runs()], ensure_ascii=False)
        for field in ("signatures", "criteria", "feedback", "server", "scope", "evidence"):
            self.assertNotIn(f'"{field}":', body)
        self.assertFalse((self.root / ".llm-dev").exists())
        content = self.db.read_bytes() + body.encode()
        for secret in (
            TOKEN,
            SERVICE_TOKEN,
            url,
            MANUAL["question"],
            MANUAL["answer"],
            "비공개 정답",
            "최대 5권",
            "검증용 피드백",
        ):
            self.assertNotIn(secret.encode(), content)

    def test_criteria_questions_and_model_changes_do_not_create_fake_recoveries(self):
        with session(self.root) as (_, send, _, _):

            def run(**options):
                return send("judge", **{**MANUAL, **options})[1]["history"]["evaluation"]

            before = run()
            for key, value in (
                ("question", "다른 질문"),
                ("reference", "다른 기준"),
                ("model", "alt"),
                ("min_score", 3),
            ):
                after = run(answer="5권", **{key: value})
                pair = self.compare(after, before)
                self.assertTrue(pair["notes"])
                self.assertEqual(
                    pair["changes"]["manual"],
                    "case" if key in ("question", "reference") else "criteria",
                )
            with session(self.root) as (_, other, _, _):
                # Same model ID, different server.
                actual = other("judge", **{**MANUAL, "answer": "5권"})[1]["history"]["evaluation"]
                self.assertEqual(self.compare(actual, before)["changes"], {"manual": "criteria"})

    def test_added_removed_and_reused_ids(self):
        self.result("eval")
        self.write(
            "evals/cases.jsonl",
            "\n".join(
                json.dumps({"id": i, "input": "new question", "equals": "ok"})
                for i in ("limit", "__proto__")
            ),
        )
        self.write("evals/predictions.jsonl", '{"id":"__proto__","answer":"ok"}')
        self.result("eval", "--min-pass", "40")
        current, previous = self.runs()["evaluation"]
        pair = self.compare(current["id"], previous["id"])
        self.assertEqual(
            pair["changes"], {"loan": "removed", "limit": "case", "__proto__": "added"}
        )
        self.assertEqual(len(pair["notes"]), 2)
        self.assertNotEqual(current["group"], previous["group"])

    def test_saved_project_baseline_available_without_creating_or_restoring_a_run(self):
        self.result("eval", "--save")
        saved = self.root / SAVED
        original = saved.read_bytes()
        initial = self.runs()["evaluation"][0]
        self.runs("delete", kind="evaluation", ids=[initial["id"]])
        self.assertEqual(self.runs()["evaluation"], [])
        self.write("evals/predictions.jsonl", '{"id":"loan","answer":"5권","latency_ms":250}')
        self.result("eval", "--min-pass", "50", "--no-regressions", code=1)
        index = self.runs()
        self.assertEqual(len(index["evaluation"]), 1)
        current = index["evaluation"][0]
        self.assertEqual(current["blocked_regressions"], 1)
        base = index["baseline"]
        self.assertNotIn("rows", base)
        pair = self.compare(current["id"], base["id"])
        self.assertEqual(pair["changes"], {"limit": "regressed", "loan": "metrics"})
        self.assertEqual(pair["previous"]["origin"], "baseline")
        self.assertNotIn("signatures", pair["previous"])
        self.assertEqual(saved.read_bytes(), original)
        with self.assertRaises(ProjectError):
            self.runs("delete", kind="evaluation", ids=[base["id"]])
        self.result("eval", "--save", code=1)
        with self.assertRaises(Conflict):
            self.compare(current["id"], base["id"])
        self.write("evals/cases.jsonl", '{"id":"new","input":"x","equals":"y"}')
        self.assertNotIn("baseline", self.runs())
        self.write(SAVED, "invalid")
        self.assertEqual(len(self.runs()["evaluation"]), 2)
        self.assertNotIn("baseline", self.runs())

    def test_cli_judge_and_service_key_as_case_id_refused_before_persisting(self):
        with (
            model() as (options, hits),
            patch.dict(os.environ, {"APP_API_KEY": SERVICE_TOKEN, "LLM_DEV_API_KEY": TOKEN}),
        ):
            self.result("ai", *options, "--judge", code=1)
            self.result("eval", *options, "--judge", code=1)
            recent = self.runs()
            self.assertEqual(len(recent["diagnosis"]), 1)
            self.assertEqual(len(recent["evaluation"]), 2)
            self.assertEqual(recent["evaluation"][0]["group"], recent["evaluation"][1]["group"])
            self.assertEqual(len(hits), 5)
            for key in (TOKEN, SERVICE_TOKEN):
                self.write(
                    "evals/cases.jsonl",
                    json.dumps({"id": key, "input": "test", "equals": "result"}),
                )
                self.write("evals/predictions.jsonl", json.dumps({"id": key, "answer": "result"}))
                self.cli("eval", *options, "--judge", code=2)
                self.assertNotIn(key.encode(), self.db.read_bytes())
            self.assertEqual(self.runs(), recent)
            self.assertEqual(len(hits), 5)

    def test_migrate_v13_counts_once_preserve_profile_after_history_deletion(self):
        # The v1.3 database has the projects table with no runs table and version 0.
        with patch("llm_dev.history.initialize"), library._database(write=True) as con:
            library._record(con, self.root, self.uid, self.root.name, diagnose(self.root))
            con.execute(
                "UPDATE projects SET settings=?,revision='previous'",
                (json.dumps({"provider": "ollama", "model": "gemma:4b"}),),
            )
        first = self.runs()
        self.assertEqual(len(first["diagnosis"]), 1)
        legacy = first["diagnosis"][0]
        self.assertEqual(legacy["origin"], "legacy")
        self.assertEqual(self.runs(), first)
        self.result("doctor")
        pair = self.compare(self.runs()["diagnosis"][0]["id"], legacy["id"])
        self.assertEqual(pair["changes"], {})
        self.assertEqual(pair["previous"]["checks"], [])
        self.assertIn("v1.3", pair["notes"][0])
        self.runs("delete", kind="diagnosis", ids=[r["id"] for r in self.runs()["diagnosis"]])
        self.assertEqual(self.runs()["diagnosis"], [])
        self.assertEqual(library.workspace(self.root)["profile"]["revision"], "previous")
        with closing(sqlite3.connect(self.db)) as con:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_diagnosis_tracks_issue_counts_and_newly_applicable_rules(self):
        def capture():
            return library.record(self.root, self.root.name, diagnose(self.root))["diagnosis"]

        first = capture()
        self.write(".env", "EXAMPLE=demo")
        self.write("one.py", "eval(data)")
        second = capture()
        self.assertEqual(self.compare(second, first)["changes"]["SEC002"], "new")
        self.assertEqual(self.compare(first, second)["changes"]["SEC002"], "scope")
        self.write("two.py", "eval(data)")
        third = capture()
        self.assertEqual(self.compare(third, second)["changes"]["RUN001"], "worse")
        self.assertEqual(self.compare(second, third)["changes"]["RUN001"], "better")

    def test_scope_changes_and_gate_are_explained(self):
        old = library.record(self.root, "first", diagnose(self.root))["diagnosis"]
        new = library.record(
            self.root, "after", diagnose(self.root, fail_on="warning", ignore=("private/**",))
        )["diagnosis"]
        pair = self.compare(new, old)
        self.assertEqual(len(pair["notes"]), 2)
        self.assertNotIn("private/", json.dumps(pair))

    def test_private_mutations_require_workspace_origin_and_matching_project(self):
        with running(self.root) as server:
            state = request(server)[1]
            key = state["workspace"]["session"]
            payload = {"project": self.uid}
            for path in HISTORY_PATHS:
                self.assertEqual(request(server, path)[0], 404)
                self.assertEqual(post(server, state["ai"]["session"], path, payload)[0], 403)
                self.assertEqual(
                    post(server, key, path, payload, Origin="https://example.invalid")[0], 403
                )
                self.assertEqual(post(server, key, path, {"project": "wrong"})[0], 409)
            self.assertEqual(
                post(server, key, "/api/history/list", {**payload, "path": str(self.root)})[0], 400
            )
            with server.operation:
                self.assertEqual(post(server, key, "/api/history/list", payload)[0], 200)
                self.assertEqual(post(server, key, "/api/history/diagnose", payload)[0], 409)
            other = self.base / "elsewhere"
            other.mkdir()
            with patch("llm_dev.server.choose_folder", return_value=other):
                self.assertTrue(server.select_project())
            self.assertEqual(post(server, key, "/api/history/list", payload)[0], 403)
            self.assertEqual(
                post(server, server.workspace_key, "/api/history/list", payload)[0], 409
            )

    def test_no_demo_lan_or_empty_launcher_access(self):
        with (
            patch.dict(os.environ, {"LLM_DEV_VIEW_TOKEN": "test-token-for-lan"}),
            Dashboard(self.root, "127.0.0.1", 0, False, True) as demo,
            Dashboard(self.root, "0.0.0.0", 0, False, False) as remote,
            Dashboard(None, "127.0.0.1", 0, False, False) as launcher,
        ):
            for server in (demo, remote, launcher):
                server.report()
                for path in HISTORY_PATHS:
                    self.assertIsNone(server.post_key(path))
            self.assertFalse(demo.ai.history)
        self.assertEqual(self.runs()["diagnosis"], [])

    def test_deletion_atomicity_isolation_and_forget(self):
        other = self.base / "elsewhere" / self.root.name
        other.mkdir(parents=True)
        foreign = library.record(other, other.name, diagnose(other))["diagnosis"]
        with running(self.root) as server:
            state = request(server)[1]
            profile = library.connection(self.root, save_data(state), state)
            self.result("eval")
            index = self.runs()
            own, grade = (index[k][0]["id"] for k in history.KINDS)
            with self.assertRaises(Conflict):
                self.compare(foreign)
            for previous in (own, grade, True, None, "../root"):
                with self.assertRaises(ProjectError):
                    self.compare(own, previous)
            for ids in (
                [own, foreign],
                [own, grade],
                [own, own],
                [],
                False,
                [{}],
                [own, "x"],
                [own] * 101,
            ):
                with self.assertRaises(ProjectError):
                    self.runs("delete", kind="diagnosis", ids=ids)
                self.assertEqual(self.runs(), index)
            self.runs("delete", kind="diagnosis", ids=[own])
            self.assertEqual(self.runs()["evaluation"], index["evaluation"])
            self.assertEqual(self.runs()["diagnosis"], [])
            self.assertEqual(library.workspace(self.root)["profile"], profile)
            self.assertTrue(self.vault.keys)
            self.assertEqual(self.vault.reads, [])
            library.forget(self.uid, profile["revision"])
            self.assertFalse(self.vault.keys)
            self.assertEqual(self.runs()["evaluation"], [])
            self.assertEqual(
                library.runs(other, "list", {"project": library.identity(other)})["diagnosis"][0][
                    "id"
                ],
                foreign,
            )

    def test_independent_limits_and_batch_delete_keep_newer_runs(self):
        plan = prepare_evaluation(self.root)
        batch = history.Evaluation(plan.run(), plan.cases)
        diag = diagnose(self.root)
        with library._database(write=True) as con:
            batches = [
                history.append(con, self.uid, "cli", diag, None, batch)
                for _ in range(history.LIMIT + 2)
            ]
        index = self.runs()
        self.assertEqual(index["limit"], 100)
        for kind in history.KINDS:
            self.assertEqual(
                [r["id"] for r in index[kind]], [batch[kind] for batch in batches[:1:-1]]
            )
            with self.assertRaises(Conflict):
                self.compare(batches[1][kind])
        with running(self.root) as server:
            state = request(server)[1]
            # One record was evicted on open. Delete exactly those in the UI snapshot.
            keys = [r["id"] for r in self.runs()["diagnosis"]]
            status, out, _ = post(
                server,
                state["workspace"]["session"],
                "/api/history/delete",
                {"project": self.uid, "kind": "diagnosis", "ids": keys},
            )
            self.assertEqual(status, 200)
            self.assertEqual(out["diagnosis"], [])
            self.assertEqual(out["evaluation"], index["evaluation"])
            subset = [r["id"] for r in index["evaluation"][:10]]
            newer = library.record(self.root, self.root.name, None, evaluation=batch)["evaluation"]
            self.runs("delete", kind="evaluation", ids=subset)
            self.assertEqual(self.runs()["evaluation"][0]["id"], newer)

    def test_simultaneous_recording_and_fresh_database(self):
        diag = diagnose(self.root)
        with ThreadPoolExecutor(5) as workers:
            ids = list(
                workers.map(
                    lambda _: library.record(self.root, "test", diag)["diagnosis"], range(14)
                )
            )
        self.assertEqual(set(ids), {d["id"] for d in self.runs()["diagnosis"]})
        self.assertEqual(len(set(ids)), 14)

    def test_failed_or_cancelled_request_and_partial_write_leave_no_history(self):
        with session(self.root) as (_, send, _, url):
            old = self.runs()
            self.assertEqual(send("judge", key="wrong-key", **MANUAL)[0], 400)

            def cancel(case, judge):
                from llm_dev.evaluation import compare

                self.assertTrue(send("cancel")[1]["cancelled"])
                return compare(case, {"answer": "5권"}, judge=judge)

            with patch("llm_dev.evaluation.LocalEndpoint.request", side_effect=cancel):
                self.assertEqual(
                    send("both", source="endpoint", endpoint=url.removesuffix("/v1") + "/ask")[0],
                    400,
                )
            with patch("llm_dev.history._evaluation", side_effect=sqlite3.OperationalError("full")):
                status, result = send("both", source="file")
                self.assertEqual(status, 200)
                self.assertEqual(result["history"], {})
                self.assertEqual(result["evaluation"]["graded"], 2)
            self.assertEqual(self.runs(), old)
