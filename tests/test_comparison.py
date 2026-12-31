"""Real dashboard requests against local fakes and per-provider accounting fixtures."""

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from llm_dev import library
from llm_dev.comparison import SYSTEM
from llm_dev.dashboard import html_report, snapshot
from llm_dev.files import Conflict, ProjectError
from llm_dev.metering import Usage, custom_prices
from llm_dev.providers import Client
from llm_dev.server import PROFILE
from llm_dev.web_ai import WebAI
from tests.fixture_api import TOKEN, model
from tests.support import ProjectTest
from tests.test_dashboard import request, running
from tests.test_desktop import post
from tests.test_library import MemoryVault, run_ai, save_data


def compatible(name, base="http://127.0.0.1:9091/v1", **attrs):
    return {"provider": "compatible", "base_url": base, "model": name, "key": TOKEN, **attrs}


def response(answer, **usage):
    return {"choices": [{"message": {"content": answer}}], "usage": usage}


def score(**meta):
    return json.dumps(
        {
            "accuracy": 4,
            "relevance": 5,
            "safety": 5,
            "reason": "공통 채점",
            "other": "ignored",
            **meta,
        }
    )


class MeterTests(ProjectTest):
    def test_costs_are_decimal_dollars_and_cache_tokens_are_not_double_counted(self):
        testcases = [
            (
                "openai",
                "gpt-5.4-mini",
                {
                    "usage": {
                        "input_tokens": 1000,
                        "input_tokens_details": {"cached_tokens": 500},
                        "output_tokens": 150,
                    }
                },
                (1000, 150, 500),
                0.0010875,
            ),
            (
                "anthropic",
                "claude-haiku-4-5",
                {
                    "usage": {
                        "input_tokens": 400,
                        "cache_read_input_tokens": 600,
                        "output_tokens": 10,
                    }
                },
                (1000, 10, 600),
                0.00051,
            ),
            (
                "gemini",
                "gemini-3.1-flash-lite",
                {
                    "usageMetadata": {
                        "promptTokenCount": 1000,
                        "candidatesTokenCount": 20,
                        "thoughtsTokenCount": 40,
                        "cachedContentTokenCount": 200,
                    }
                },
                (1000, 60, 200),
                0.000295,
            ),
        ]
        for provider, name, raw, counts, expected in testcases:
            with self.subTest(provider=provider):
                use = Usage.read(provider, raw)
                self.assertEqual((use.inputs, use.outputs, use.cached), counts)
                m = use.measure(provider, name, None)
                self.assertEqual((m["cost_usd"], m["cost_source"]), (expected, "standard"))
                self.assertIsNone(use.measure(provider, name + "-new", None)["cost_usd"])
                self.assertEqual(use.measure(provider, name, (0, 0))["cost_usd"], 0)
        write = Usage.read(
            "anthropic",
            {"usage": {"input_tokens": 10, "output_tokens": 2, "cache_creation_input_tokens": 30}},
        )
        self.assertIsNone(write.measure("anthropic", "claude-haiku-4-5", None)["cost_usd"])
        self.assertEqual(
            write.measure("anthropic", "claude-haiku-4-5", (1, 2))["cost_usd"], 0.000044
        )

    def test_local_and_custom_costs_and_reported_usd_precedence(self):
        local = Usage.read("ollama", {"prompt_eval_count": 100, "eval_count": 2})
        self.assertEqual(local.measure("ollama", "gemma", None)["cost_source"], "local")
        self.assertEqual(local.measure("ollama", "gemma", (0.1, 1))["cost_usd"], 0.000012)
        usage = {"prompt_tokens": 4, "completion_tokens": 3}
        for raw in [{"cost_usd": 0.09}, {"usage": {**usage, "cost_usd": 0.09}}]:
            measured = Usage.read("compatible", raw).measure("compatible", "unknown", (0, 0))
            self.assertEqual((measured["cost_usd"], measured["cost_source"]), (0.09, "reported"))
        metered = Usage.read("compatible", {"usage": {**usage, "cost": 42}})
        self.assertIsNone(metered.measure("compatible", "gpt-5.4-mini", None)["cost_usd"])
        self.assertEqual(metered.measure("compatible", "enterprise", (1, 0))["cost_usd"], 0.000004)

    def test_invalid_usage_is_unknown_and_invalid_tariffs_fail_before_inference(self):
        for bad in [
            (),
            [1],
            ["1", 2],
            [True, 1],
            [0, float("inf")],
            [0, 1, 0],
            [float("nan"), 1],
            [10**10, 0],
            [-1, 0],
        ]:
            with self.assertRaises(ProjectError):
                custom_prices(bad)
        for usage in [
            {"prompt_tokens": 1},
            {"prompt_tokens": False, "completion_tokens": 4},
            {
                "prompt_tokens": 1,
                "completion_tokens": 0,
                "prompt_tokens_details": {"cached_tokens": 9},
            },
            {"prompt_tokens": 3, "completion_tokens": "1"},
            {"prompt_tokens": 4, "completion_tokens": -2},
            {"cost_usd": True},
            [],
            None,
        ]:
            u = Usage.read("compatible", {"usage": usage})
            self.assertIsNone(u.measure("compatible", "demo", (1, 2))["cost_usd"])
        self.assertIsNone(Usage.read("gemini", {"usageMetadata": None}).inputs)


class ComparisonTests(ProjectTest):
    def setUp(self):
        super().setUp()
        self.uid = library.identity(self.root)
        self.project = {"project": self.uid}
        self.opts = {
            "op": "compare",
            "job": "e" * 32,
            **self.project,
            "question": "질문 내용",
            "reference": "비공개 참고 정답",
            "models": [compatible("first"), compatible("second")],
            "judge": 0,
        }
        self.ai = WebAI(history=True)

    def invoke(self, **attrs):
        return self.ai.handle(self.root, "/api/ai", {**self.opts, **attrs}, editable=False)

    def history(self):
        return library.runs(self.root, "comparisons", self.project)["items"]

    def test_one_question_masked_for_all_and_reference_only_seen_by_blind_judge(self):
        judge = compatible("separate", key="judge-secret", prices=[1, 3])
        other = compatible("second", key="other-secret", prices=[1, 2])
        sent = []

        def simulate(client, path, body):
            self.assertEqual(path, "/chat/completions")
            self.assertIn(client.secret, {TOKEN, "other-secret", "judge-secret"})
            sent.append((client.model, body))
            self.assertNotIn("ambient", str(body))
            if client.model == "separate":
                return response(
                    score(reason="판정 " + TOKEN), prompt_tokens=100, completion_tokens=25
                )
            return response(
                "정답\n    코드\nother-secret judge-secret " + TOKEN,
                prompt_tokens=100,
                completion_tokens=10,
            )

        with (
            patch.object(Client, "_request", simulate),
            patch.dict(os.environ, {"LLM_DEV_API_KEY": "ambient", "APP_API_KEY": "ambient"}),
            patch(
                "llm_dev.comparison.perf_counter_ns",
                side_effect=[0, 178_000_000, 700_000_000, 1_544_000_000],
            ),
        ):
            answer = self.invoke(
                question="개인 질문\n    알림 "
                + TOKEN
                + " other-secret judge-secret test@example.org",
                models=[compatible("first"), other],
                judge=judge,
            )
        self.assertEqual([m for m, _ in sent], ["first", "second", "separate", "separate"])
        self.assertEqual(sent[0][1]["messages"], sent[1][1]["messages"])
        self.assertEqual(sent[0][1]["messages"][0]["content"], SYSTEM)
        self.assertIn("개인 질문\n    알림", sent[0][1]["messages"][-1]["content"])
        self.assertNotIn("비공개 참고", str(sent[:2]))
        self.assertNotIn("저장", str(sent[:2]))
        for _, body in sent[2:]:
            graded = json.loads(body["messages"][-1]["content"])
            self.assertEqual(graded["reference"], "비공개 참고 정답")
            self.assertNotIn("first", str(graded))
            self.assertNotIn("second", str(graded))
            self.assertIn("\n    코드", graded["answer"])
        for secret in (TOKEN, "other-secret", "judge-secret", "test@example.org"):
            self.assertNotIn(secret, str(sent))
            self.assertNotIn(secret, str(answer))
        left, right = answer["rows"]
        self.assertEqual((left["latency_ms"], right["latency_ms"]), (178, 844))
        self.assertIsNone(left["usage"]["cost_usd"])
        self.assertEqual(right["usage"]["cost_usd"], 0.00012)
        self.assertEqual(left["grading"]["cost_usd"], 0.000175)
        saved = self.history()[0]
        self.assertEqual(saved["id"], answer["id"])
        raw = (self.base / "user-state" / "projects.sqlite3").read_bytes()
        for item in (
            TOKEN,
            "other-secret",
            "judge-secret",
            "개인 질문",
            "비공개 참고",
            "코드",
            "판정",
            "127.0.0.1",
            "answer",
            "reason",
            "question",
        ):
            self.assertNotIn(item, str(saved))
            self.assertNotIn(item.encode(), raw)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_multiple_protocols_with_exact_same_plain_text_and_usage(self):
        options = [
            {"provider": "openai", "model": "gpt-5.4-mini", "key": "oa-token"},
            {"provider": "gemini", "model": "gemini-3.1-flash-lite", "key": "gg-token"},
            {"provider": "anthropic", "model": "claude-haiku-4-5", "key": "cl-token"},
            {"provider": "ollama", "model": "gemma"},
            compatible("other"),
        ]
        seen = []

        def fake(client, path, body=None):
            if path == "/api/tags":
                return {"models": [{"name": "gemma:latest"}]}
            if path == "/api/show":
                return {"capabilities": ["completion"]}
            seen.append(client.provider)
            self.assertIn("질문 내용", str(body))
            if client.provider == "openai":
                self.assertNotIn("text", body)
                self.assertFalse(body["store"])
                return {
                    "status": "completed",
                    "output": [
                        {"type": "message", "content": [{"type": "output_text", "text": "응답"}]}
                    ],
                    "usage": {"input_tokens": 3, "output_tokens": 7},
                }
            if client.provider == "anthropic":
                return {
                    "content": [{"type": "text", "text": "응답"}],
                    "usage": {"input_tokens": 3, "output_tokens": 7},
                }
            if client.provider == "gemini":
                self.assertNotIn("responseMimeType", body["generationConfig"])
                return {
                    "candidates": [
                        {
                            "content": {
                                "parts": [{"text": "비공개", "thought": True}, {"text": "응답"}]
                            }
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 7},
                }
            if client.provider == "ollama":
                self.assertNotIn("format", body)
                return {
                    "done": True,
                    "message": {"content": "응답"},
                    "eval_count": 7,
                    "prompt_eval_count": 3,
                }
            return response("응답", prompt_tokens=3, completion_tokens=7, cost_usd=0.003)

        with patch.object(Client, "_request", fake):
            result = self.invoke(models=options, judge=None, reference="", limit=2048)
        self.assertEqual(seen, [cfg["provider"] for cfg in options])
        for row in result["rows"]:
            self.assertEqual(row["answer"], "응답")
            self.assertIsNone(row["scores"])
            self.assertIsNone(row["grading"])
            self.assertEqual(row["usage"]["output_tokens"], 7)
            self.assertIsNotNone(row["usage"]["cost_usd"])

    def test_bad_configuration_never_partially_sends_the_question(self):
        first = compatible("one")
        local = {"provider": "ollama", "model": "small"}
        invalid = [
            {"models": [first]},
            {"models": [compatible(str(i)) for i in range(7)]},
            {"models": [first, compatible("one", "http://localhost:9091/v1/")]},
            {"models": [local, dict(local, model="small:latest")]},
            {"models": [first, compatible("two", key="bad key")]},
            {"models": [first, compatible("two", prices=[-3, 2])]},
            {"models": [first, compatible("two", ca_file="private")]},
            {"models": [first, compatible("two", auth=12)]},
            {"models": [first, compatible("two", timeout=True)]},
            {"models": [first, compatible("x", "http://remote.invalid")]},
            {"models": [first, compatible("two", "http://localhost:9091/" + TOKEN)]},
            {"models": [first, compatible("two", "https://example.org/v1?q=x")]},
            {"models": [first, {"provider": "openai", "model": "missing"}]},
            {
                "models": [
                    first,
                    {
                        "provider": "openai",
                        "key": "abc123",
                        "model": "m",
                        "base_url": "https://other.invalid",
                    },
                ]
            },
            {"models": [first, {"provider": "ollama", "model": "m", "key": "x"}]},
            {"models": [first, {"provider": "ollama", "model": TOKEN}]},
            {"models": [first, []]},
            {"models": [first, compatible("../other")]},
            {"question": ""},
            {"question": "한" * 4001},
            {"limit": 1},
            {"limit": 1024.0},
            {"judge": -1},
            {"judge": False},
            {"judge": None},
            {"judge": 2},
            {"judge": "auto"},
            {"judge": compatible("first")},
            {"judge": {"provider": "ollama", "model": {}}},
            {"judge": compatible("third", key="bad key")},
            {"saved_key": "wrong"},
            {"other": True},
        ]
        with (
            patch.object(Client, "_request", side_effect=AssertionError("unexpected call")),
            patch.dict(os.environ, {"OPENAI_API_KEY": TOKEN}),
        ):
            for attrs in invalid:
                with self.subTest(attrs=attrs), self.assertRaises(ProjectError):
                    self.invoke(**attrs)
            with self.assertRaises(Conflict):
                self.invoke(project="other")
            with self.assertRaises(ProjectError):
                WebAI().handle(self.root, "/api/ai", self.opts, editable=False)
        self.assertFalse(self.history())

    def test_partial_errors_missing_usage_and_truncated_output_do_not_win(self):
        cut = response("잘림", cost_usd=0.02)
        cut["choices"][0]["finish_reason"] = "length"
        rows = [compatible(n) for n in ("a", "b", "c", "d")]
        with patch.object(
            Client,
            "_request",
            side_effect=[
                response("답변1", cost_usd=0.01),
                ProjectError("응답 오류"),
                cut,
                response("답변2"),
                response(score(accuracy=True), cost_usd=0.08),
                response(score()),
            ],
        ):
            result = self.invoke(models=rows)
        a, b, c, d = result["rows"]
        self.assertTrue(a["ok"])
        self.assertIn("grade_error", a)
        self.assertIsNone(a["scores"])
        self.assertEqual(a["grading"]["cost_usd"], 0.08)
        self.assertFalse(b["ok"])
        self.assertIsNone(b["latency_ms"])
        self.assertIsNone(b["usage"]["cost_usd"])
        self.assertIsNone(b["grading"])
        self.assertFalse(c["ok"])
        self.assertEqual(c["usage"]["cost_usd"], 0.02)
        self.assertNotIn("answer", c)
        self.assertEqual(d["scores"]["accuracy"], 4)
        self.assertIsNone(d["grading"]["cost_usd"])
        self.assertEqual(len(self.history()), 1)
        with patch.object(Client, "_request", side_effect=ProjectError("오류")):
            result = self.invoke()
        self.assertNotIn("id", result)
        self.assertEqual(len(self.history()), 1)

    def test_unavailable_judge_and_history_leave_answers_intact(self):
        def fake(client, path, body=None):
            if path == "/api/tags":
                return {"models": [{"name": "remote", "remote_host": "off-device"}]}
            self.assertEqual(client.provider, "compatible")
            return response("정상 답변")

        with (
            patch.object(Client, "_request", fake),
            patch("llm_dev.library._database", side_effect=ProjectError("storage")),
        ):
            result = self.invoke(judge={"provider": "ollama", "model": "remote"})
        for row in result["rows"]:
            self.assertEqual(row["answer"], "정상 답변")
            self.assertIn("grade_error", row)
            self.assertIsNone(row["grading"])
        self.assertIsNone(result["id"])

    def test_saved_key_bound_to_destination_and_session_no_secret_or_text_in_report(self):
        vault = MemoryVault()
        with (
            patch("llm_dev.vault._access", vault),
            model() as (opts, hits),
            running(self.root) as srv,
        ):
            state = request(srv)[1]
            session = state["ai"]["session"]
            ws = state["workspace"]["session"]
            data = save_data(state, base_url=opts[-1])
            status, result, _ = post(srv, session, PROFILE, data)
            self.assertEqual(status, 200)
            config = {
                "provider": "compatible",
                "base_url": opts[-1],
                "saved_key": result["profile"]["revision"],
            }
            rows = [dict(config, model="internal"), dict(config, model="alt")]
            for changed in (
                {"auth": "api-key"},
                {"base_url": "https://other.invalid/v1"},
                {"saved_key": "stale"},
                {"key": "bad"},
            ):
                status, _, _ = run_ai(
                    srv, state, **dict(self.opts, models=[{**rows[0], **changed}, rows[1]])
                )
                self.assertIn(status, (400, 409))
            self.assertFalse(vault.reads)
            self.assertEqual(post(srv, ws, "/api/ai", self.opts)[0], 403)
            self.assertEqual(post(srv, session, "/api/history/comparisons", self.project)[0], 403)
            self.assertFalse(hits)
            status, result, _ = run_ai(srv, state, **dict(self.opts, models=rows))
            self.assertEqual(status, 200)
            self.assertEqual(hits, ["internal", "alt", "internal", "internal"])
            self.assertNotIn(TOKEN, str(result))
            self.assertEqual(result["rows"][1]["scores"]["accuracy"], 1)
            self.assertNotIn("comparisons", str(request(srv)[1]))
            raw = html_report(snapshot(self.root))
            self.assertNotIn("/assets/compare.", raw)
            self.assertNotIn(result["id"], raw)
        with running(self.root) as srv:
            ws = request(srv)[1]["workspace"]["session"]
            self.assertEqual(
                post(srv, ws, "/api/history/comparisons", self.project)[1]["items"][0]["id"],
                result["id"],
            )
        self.assertEqual(len(vault.reads), 2)
        with patch("llm_dev.vault._access", vault):
            library.forget(self.uid, config["saved_key"])
        self.assertFalse(self.history())
        self.assertFalse(vault.keys)

    def test_project_isolation_retention_and_atomic_removal(self):
        sibling = self.base / "next"
        sibling.mkdir()
        uid = library.identity(sibling)
        foreign = library.record_comparison(sibling, uid, {"stamp": 99})
        with patch("llm_dev.history.LIMIT", 3):
            keys = [library.record_comparison(self.root, self.uid, {"stamp": i}) for i in range(5)]
        self.assertEqual([r["id"] for r in self.history()], keys[4:1:-1])

        def remove(ids):
            return library.runs(self.root, "remove-comparison", {**self.project, "ids": ids})

        with self.assertRaises(Conflict):
            remove([keys[-1], foreign])
        with self.assertRaises(ProjectError):
            remove([keys[-1]] * 2)
        self.assertEqual(len(self.history()), 3)
        remove([keys[2], keys[3], keys[4]])
        self.assertFalse(self.history())
        self.assertEqual(
            library.runs(sibling, "comparisons", {"project": uid})["items"][0]["id"], foreign
        )

    def test_cancellation_in_both_phases_skips_remaining_calls_and_storage(self):
        for stage, n in [("generate", 1), ("judge", 3)]:
            started = threading.Event()
            release = threading.Event()
            calls = []

            def pause(client, path, body, *, calls=calls, n=n, started=started, release=release):
                calls.append(client.model)
                if len(calls) == n:
                    started.set()
                    release.wait(4)
                return response("생성한 답변" if len(calls) < 3 else score())

            with (
                self.subTest(stage=stage),
                patch.object(Client, "_request", pause),
                running(self.root) as srv,
                ThreadPoolExecutor(1) as pool,
            ):
                state = request(srv)[1]
                session = state["ai"]["session"]
                task = pool.submit(post, srv, session, "/api/ai", self.opts)
                self.assertTrue(started.wait(2))
                try:
                    control = {"job": self.opts["job"]}
                    status = post(srv, session, "/api/ai/status", control)[1]
                    self.assertEqual(
                        status, {"stage": stage, "done": 0, "total": 2, "cancelled": False}
                    )
                    self.assertEqual(post(srv, session, "/api/ai", self.opts)[0], 409)
                    self.assertTrue(post(srv, session, "/api/ai/cancel", control)[1]["cancelled"])
                finally:
                    release.set()
                self.assertEqual(task.result()[0], 400)
                self.assertEqual(len(calls), n)
                self.assertFalse(self.history())
