"""Saved comparison cases are user data, separate from project files and metrics."""

import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from llm_dev import library
from llm_dev.files import Conflict, ProjectError
from llm_dev.providers import Client
from llm_dev.web_ai import WebAI
from tests.support import ProjectTest
from tests.test_comparison import compatible, response, score
from tests.test_dashboard import request, running
from tests.test_desktop import post


class BatchTests(ProjectTest):
    def setUp(self):
        super().setUp()
        self.project = {"project": library.identity(self.root)}
        self.ai = WebAI(history=True)

    def book(self):
        return library.questions(self.root, "questions", self.project)

    def add(self, q="질문 가", ref="모범 가", key="", revision=None):
        if revision is None:
            revision = self.book()["revision"]
        return library.questions(
            self.root,
            "save-question",
            {**self.project, "id": key, "revision": revision, "question": q, "reference": ref},
        )

    def payload(self):
        book = self.book()
        return {
            **self.project,
            "job": "f" * 32,
            "op": "compare",
            "models": [compatible("first"), compatible("second")],
            "judge": compatible("separate"),
            "case_ids": [r["id"] for r in book["items"]],
            "revision": book["revision"],
        }

    def compare(self, data):
        return self.ai.handle(self.root, "/api/ai", data, editable=False)

    def history(self):
        return library.runs(self.root, "comparisons", self.project)["items"]

    def test_saved_cases_survive_edits_and_restart_but_are_not_in_the_index(self):
        book = self.add()
        opts = {**self.payload(), "save_details": True}
        secret = opts["models"][0]["key"]
        replies = [
            response(f"실제 답변 {secret}", cost_usd=0.012),
            ProjectError("내부 오류 메시지"),
            response(score(reason=f"평가 이유 {secret}"), cost_usd=0.002),
        ]
        with patch.object(Client, "_request", side_effect=replies):
            result = self.compare(opts)
        self.add("수정", "바뀜", book["items"][0]["id"])
        (summary,) = self.history()
        self.assertTrue(summary["has_details"])
        self.assertEqual(summary["id"], result["id"])
        url = "/api/history/comparison-detail"
        body = {**self.project, "id": result["id"]}
        with running(self.root) as server:
            state = request(server)[1]
            token = state["workspace"]["session"]
            self.assertEqual(post(server, state["ai"]["session"], url, body)[0], 403)
            self.assertEqual(post(server, token, url, {**body, "project": "bad"})[0], 409)
            status, data, _ = post(server, token, url, body)
            self.assertEqual(status, 200)
        (case,) = data["cases"]
        self.assertEqual((case["question"], case["reference"]), ("질문 가", "모범 가"))
        first, failed = case["rows"]
        self.assertIn("실제 답변", first["answer"])
        self.assertIn("평가 이유", first["reason"])
        self.assertEqual(first["grading"]["cost_usd"], 0.002)
        self.assertEqual(first["usage"]["cost_usd"], 0.012)
        self.assertEqual(first["scores"], result["cases"][0]["rows"][0]["scores"])
        self.assertFalse(failed["ok"])
        for text in ("질문 가", "모범 가", "실제 답변", "평가 이유"):
            self.assertNotIn(text, str([summary, state]))
        for text in (secret, "127.0.0.1", "내부 오류 메시지"):
            self.assertNotIn(text, str([summary, data]))
        other = self.base / "second"
        other.mkdir()
        with self.assertRaises(Conflict):
            library.runs(other, "comparison-detail", {**body, "project": library.identity(other)})
        with self.assertRaises(ProjectError):
            library.runs(self.root, "comparison-detail", {**body, "id": None})

    def test_pruning_delete_and_forget_also_remove_cases(self):
        self.add()
        with running(self.root) as server:
            request(server)
        uid = self.project["project"]

        def keys():
            with library._database() as con:
                return [row[0] for row in con.execute("SELECT run_id FROM comparison_cases")]

        def record():
            return library.record_comparison(self.root, uid, {}, {"cases": [{"question": "가"}]})

        with patch.object(library.history, "LIMIT", 1):
            old, recent = record(), record()
        self.assertEqual(keys(), [recent])
        with self.assertRaises(Conflict):
            library.runs(self.root, "comparison-detail", {**self.project, "id": old})
        library.runs(self.root, "remove-comparison", {**self.project, "ids": [recent]})
        self.assertEqual(keys(), [])
        self.assertTrue(record())
        library.forget(uid, "")
        self.assertEqual(keys(), [])

    def test_archive_preference_and_model_mapping(self):
        self.add()
        self.add("나", "두 번째")
        opts = {**self.payload(), "judge": None}
        with patch.object(Client, "_request", return_value=response("가")) as generate:
            with self.assertRaises(ProjectError):
                self.compare({**opts, "save_details": "yes"})
            generate.assert_not_called()
            a = self.compare({**opts, "save_details": False})
            opts["models"][0]["base_url"] = "http://127.0.0.1:9092/v1"
            b = self.compare({**opts, "case_ids": opts["case_ids"][::-1], "save_details": True})
        self.assertEqual(a["suite_id"], b["suite_id"])
        self.assertNotEqual(a["servers"][0], b["servers"][0])
        self.assertEqual(a["servers"][1], b["servers"][1])
        self.assertFalse(a["has_details"])
        legacy = library.record_comparison(self.root, self.project["project"], {"case_count": 1})
        for key in (a["id"], legacy):
            data = library.runs(self.root, "comparison-detail", {**self.project, "id": key})
            self.assertEqual(data, {"cases": []})

    def test_local_only_project_binding_restart_and_removal(self):
        payload = {
            **self.project,
            "id": "",
            "revision": "",
            "question": "개별 시험 문항",
            "reference": "기밀 정답",
        }
        url = "/api/history/save-question"
        with running(self.root) as server:
            state = request(server)[1]
            token = state["workspace"]["session"]
            self.assertEqual(post(server, state["ai"]["session"], url, payload)[0], 403)
            self.assertEqual(post(server, token, url, {**payload, "project": "bad"})[0], 409)
            status, book, _ = post(server, token, url, payload)
            self.assertEqual(status, 200)
            self.assertEqual(post(server, token, url, payload)[0], 409)
        with running(self.root) as server:
            state = request(server)[1]
            self.assertNotIn("기밀 정답", str(state))
            token = state["workspace"]["session"]
            status, restored, _ = post(server, token, "/api/history/questions", self.project)
            self.assertEqual((status, restored), (200, book))
            self.assertNotIn("개별 시험 문항", str(request(server)[1]))
        other = self.base / "other"
        other.mkdir()
        second = {"project": library.identity(other)}
        self.assertEqual(library.questions(other, "questions", second)["items"], [])
        with self.assertRaises(Conflict):
            library.selected_questions(other, {**self.payload(), **second})
        with patch.object(library, "LIMIT", 1), running(other) as server:
            state = request(server)[1]
            self.assertEqual(len(state["workspace"]["recent"]), 2)
        library.forget(self.project["project"], "")
        self.assertFalse(self.book()["items"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_case_changes_are_atomic_and_validated(self):
        for q, ref in [
            ("", "value"),
            ("q", " "),
            ("가" * 4000, "x"),
            ("q", True),
            ("bad@example.com", "x"),
        ]:
            with self.assertRaises(ProjectError):
                self.add(q, ref)

        def save(i):
            try:
                return self.add(str(i), revision="")
            except Conflict:
                return None

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(bool(r) for r in pool.map(save, range(4))), 1)
        first = self.book()
        key = first["items"][0]["id"]
        with patch.object(library, "CASE_LIMIT", 1):
            with self.assertRaises(ProjectError):
                self.add()
            current = self.add(key=key)
        self.assertEqual(
            current["items"], [{"id": key, "question": "질문 가", "reference": "모범 가"}]
        )
        self.assertNotEqual(first["revision"], current["revision"])

        def remove(book):
            return library.questions(
                self.root,
                "delete-question",
                {**self.project, "revision": book["revision"], "id": key},
            )

        with self.assertRaises(Conflict):
            remove(first)
        self.assertFalse(remove(current)["items"])

    def test_bulk_add_is_all_or_nothing(self):
        before = self.add()
        item = {"question": "둘째 질문", "reference": "둘째 모범 답변"}

        def save(items):
            return library.questions(
                self.root,
                "save-question",
                {**self.project, "revision": before["revision"], "items": items},
            )

        for bad in [
            [],
            [item, None],
            [item, {**item, "reference": " "}],
            [item, {**item, "key": "secret"}],
            [item] * 50,
        ]:
            with self.assertRaises(ProjectError):
                save(bad)
            self.assertEqual(self.book(), before)
        final = save([item, {"question": "세 번째", "reference": "셋"}])
        self.assertEqual(len({x["id"] for x in final["items"]}), 3)
        self.assertEqual(final["items"][0], before["items"][0])
        self.assertEqual(final["items"][2]["reference"], "셋")

    def test_invalid_stale_and_mixed_inputs_never_call_a_provider(self):
        self.add()
        valid = self.payload()
        with patch.object(Client, "_request") as send:
            for bad in [
                {"question": "extra"},
                {"reference": ""},
                {"revision": "stale"},
                *[{"case_ids": v} for v in ([], None, ["bad"], [{}], valid["case_ids"] * 2)],
            ]:
                with self.assertRaises(ProjectError):
                    self.compare({**valid, **bad})
            self.add("new")
            with self.assertRaises(Conflict):
                self.compare(valid)
            send.assert_not_called()

    def test_same_order_across_models_blind_judge_weighted_cost_and_history(self):
        self.add()
        self.add("질문 나", "모범 나")
        self.add("제외", "전송 금지")
        opts = self.payload()
        opts["case_ids"] = opts["case_ids"][1::-1]
        generated = []
        judged = []

        def simulate(client, path, body):
            raw = body["messages"][-1]["content"]
            if client.model == "separate":
                pair = json.loads(raw)
                judged.append(pair)
                self.assertIn(pair["reference"], ["모범 나", "모범 가"])
                self.assertEqual(pair["answer"], pair["question"] + " 생성")
                self.assertEqual(pair["reference"][-1], pair["question"][-1])
                return response(score(accuracy=5 if len(judged) == 1 else 2), cost_usd=0.02)
            self.assertNotIn("모범", str(body))
            generated.append(raw)
            return response(raw + " 생성", prompt_tokens=12, completion_tokens=3, cost_usd=0.1)

        with (
            patch.object(Client, "_request", simulate),
            patch(
                "llm_dev.comparison.perf_counter_ns",
                side_effect=[0, 100_000_000, 0, 250_000_000, 0, 100_000_000, 0, 101_000_000],
            ),
        ):
            result = self.compare(opts)
        self.assertEqual(generated, ["질문 나", "질문 가"] * 2)
        self.assertEqual(len(judged), 4)
        self.assertEqual([c["question"] for c in result["cases"]], generated[:2])
        a, b = result["rows"]
        self.assertEqual((a["scores"]["accuracy"], b["scores"]["accuracy"]), (3.5, 2))
        self.assertEqual((a["latency_ms"], b["latency_ms"]), (175, 100.5))
        self.assertEqual(a["total"]["cost_usd"], 0.24)
        self.assertEqual(a["usage"]["input_tokens"], 24)
        self.assertEqual(b["grading"]["cost_usd"], 0.04)
        (saved,) = self.history()
        self.assertEqual(saved["rows"], result["rows"])
        for token in (
            "질문",
            "모범",
            "생성",
            "공통 채점",
            "127.0.0.1",
            "cases",
            opts["case_ids"][0],
        ):
            self.assertNotIn(token, str(saved))

    def test_partial_failures_are_never_zero_cost_or_zero_score(self):
        self.add()
        self.add("질문 나", "모범 나")
        replies = [
            response("답변", cost_usd=0.1),
            ProjectError("실패"),
            response("C", cost_usd=0.2),
            response("D", cost_usd=0.2),
            response(score(), cost_usd=0.01),
            response("bad", cost_usd=0.02),
            response(score(), cost_usd=0.03),
        ]
        with patch.object(Client, "_request", side_effect=replies):
            a, b = self.compare(self.payload())["rows"]
        self.assertEqual((a["answered"], a["graded"], a["count"]), (1, 1, 2))
        self.assertEqual(
            a["total"], {"cost_usd": None, "missing": 1, "requests": 3, "known_usd": 0.11}
        )
        self.assertEqual((b["answered"], b["graded"], b["scores"]["accuracy"]), (2, 1, 4))
        self.assertEqual(b["total"]["cost_usd"], 0.45)

    def test_skip_grading_and_cancel_mid_batch(self):
        self.add()
        self.add("질문 나", "모범 나")
        with patch.object(Client, "_request", return_value=response("정답", cost_usd=0.01)) as send:
            run = self.compare({**self.payload(), "judge": None})
            self.assertEqual(send.call_count, 4)
            self.assertFalse(run["reference_used"])
            self.assertIsNone(run["rows"][0]["scores"])
            self.assertEqual(run["rows"][0]["total"]["cost_usd"], 0.02)

        def cancel(*args):
            self.ai.active.control(True)
            return response("answer")

        with (
            patch.object(Client, "_request", side_effect=cancel) as send,
            self.assertRaises(ProjectError),
        ):
            self.compare(self.payload())
        self.assertEqual(send.call_count, 1)
        self.assertEqual(len(self.history()), 1)
