"""Exercise the dashboard over real HTTP, including the request boundary and cancellation."""

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest.mock import patch

from llm_dev.dashboard import html_report, snapshot
from llm_dev.evaluation import SAVED
from llm_dev.files import ProjectError
from llm_dev.insights import REVIEW_FILE
from llm_dev.providers import Client
from llm_dev.web_ai import MAX_BODY, WebAI
from tests.fixture_api import SERVICE_TOKEN, TOKEN, examples, model
from tests.support import ProjectTest
from tests.test_dashboard import request, running
from tests.test_providers import response

JOB = "1234567890abcdef" * 2
OTHER = "a" * 32
MANUAL = {
    "source": "manual",
    "question": "몇 권까지?",
    "answer": "500권입니다.",
    "reference": "5권",
}


@contextmanager
def session(root, edit=False):
    with running(root, edit) as server, model() as (options, hits):
        data = request(server)[1]
        default = {
            "Origin": f"http://127.0.0.1:{server.server_port}",
            "X-LLM-Dev": data["ai"]["session"],
            "Content-Type": "application/json",
        }

        def send(op="check", *, extra=None, headers=None, path="/api/ai", raw=None, **opts):
            body = {
                "job": JOB,
                "provider": "compatible",
                "base_url": options[-1],
                "model": "internal",
                "key": TOKEN,
                "op": op,
                **opts,
            }
            if op in ("cancel", "status"):
                path = "/api/ai/" + op
                body = {"job": opts.get("job", JOB)}
            return request(
                server,
                path,
                verb="POST",
                headers={**default, **(headers or {})},
                body=raw if raw is not None else json.dumps(body if extra is None else extra),
            )[:2]

        yield server, send, hits, options[-1]


class DashboardAITests(ProjectTest):
    def setUp(self):
        super().setUp()
        examples(self.root)

    def test_only_operator_can_supply_ca_and_only_for_internal_https(self):
        ca = self.write("authority.pem", "not a CA")
        with self.assertRaises(ProjectError):
            WebAI(str(ca))
        with (
            patch("llm_dev.web_ai.ssl.create_default_context") as ssl_context,
            patch("llm_dev.providers.http.client.HTTPSConnection") as https,
        ):
            api = WebAI(str(ca))
            load = ssl_context.return_value.load_verify_locations
            load.assert_called_once_with(cafile=str(ca.resolve()))
            load.reset_mock()
            response(https.return_value, {"data": [{"id": "internal"}]})
            body = {"op": "models", "job": JOB, "provider": "openai", "key": TOKEN}
            api.handle(self.root, "/api/ai", body, editable=False)
            load.assert_not_called()
            body.update(provider="compatible", base_url="https://models.example.test/v1")
            api.handle(self.root, "/api/ai", body, editable=False)
            load.assert_called_once_with(cafile=str(ca.resolve()))
            with self.assertRaises(ProjectError):
                api.handle(self.root, "/api/ai", {**body, "ca_file": str(ca)}, editable=True)

    def test_cancel_during_local_answer_prevents_forwarding_to_model(self):
        with session(self.root, True) as (_, send, hits, url):

            def cancel_before_grading(case, judge):
                from llm_dev.evaluation import compare

                self.assertTrue(send("cancel")[1]["cancelled"])
                return compare(case, {"answer": "5권"}, judge=judge)

            with patch(
                "llm_dev.evaluation.LocalEndpoint.request", side_effect=cancel_before_grading
            ):
                status, out = send(
                    "judge", source="endpoint", endpoint=url.removesuffix("/v1") + "/ask", save=True
                )
            self.assertEqual(status, 400)
            self.assertIn("중단", out["error"])
            self.assertEqual(hits, [])
            self.assertFalse((self.root / SAVED).exists())

    def test_cases_only_have_an_accurate_preview_without_a_prediction_file(self):
        (self.root / "evals/predictions.jsonl").unlink()
        with session(self.root) as (server, send, hits, _):
            current = request(server)[1]
            self.assertIsNone(current["evaluation"])
            self.assertEqual(current["ai"]["count"], 2)
            self.assertFalse(current["ai"]["predictions"])
            self.assertEqual(send("both", source="file")[0], 400)
            self.assertFalse(hits)

    def test_sessions_only_exist_on_local_view(self):
        with session(self.root) as (server, send, hits, _):
            live = request(server)[1]
            self.assertIsNone(live["edit_key"])
            self.assertEqual(live["ai"]["count"], 2)
            self.assertTrue(live["ai"]["predictions"])
            self.assertEqual(request(server, "/assets/ai.js")[0], 200)
            self.assertEqual(request(server, "/api/ai")[0], 404)
            exported = snapshot(self.root)
            self.assertNotIn("ai", exported)
            html = html_report(exported)
            self.assertNotIn(live["ai"]["session"], html)
            self.assertNotIn("/assets/ai.js", html)
            server.token = "remote-read-only"
            headers = {"Authorization": "Bearer " + server.token}
            self.assertNotIn("ai", request(server, headers=headers)[1])
            for op in ("models", "check", "review", "status", "cancel"):
                self.assertEqual(send(op, headers=headers)[0], 403)
            self.assertEqual(hits, [])

    def test_origin_session_host_and_content_type_are_enforced(self):
        with session(self.root, True) as (server, send, hits, _):
            for headers in (
                {"Host": "elsewhere.invalid"},
                {"Origin": "null"},
                {"Origin": "http://evil.invalid"},
                {"Sec-Fetch-Site": "cross-site"},
                {"X-LLM-Dev": ""},
                {"X-LLM-Dev": request(server)[1]["edit_key"]},
            ):
                self.assertEqual(send(headers=headers)[0], 403)
            self.assertEqual(send(path="/api/ai?key=mistake")[0], 403)
            self.assertEqual(send(headers={"Content-Type": "text/plain"})[0], 400)
            for raw in (b"{}", b"\xff", b'{"x":1,"x":2}', b"." * (MAX_BODY + 1)):
                self.assertEqual(send(raw=raw)[0], 400)
            self.assertEqual(hits, [])

    def test_strict_schema_and_explicit_destinations_before_inference(self):
        with session(self.root) as (_, send, hits, _url):
            for data in (
                {"op": "unknown"},
                {"op": "review", "save": True},
                {"op": "review", "save": "false"},
                {"op": "both", "source": "file", "max_cases": 1},
                {"op": "judge", "source": "sample"},
                {"op": "judge", "source": "file", "min_score": True},
                {"op": "judge", "source": "endpoint", "endpoint": "https://example.org/ask"},
                {"op": "judge", "source": "file", "predictions": "other.jsonl"},
                {"op": "judge", "source": "file", "endpoint": "http://localhost:1"},
                {"op": "judge", "source": "manual", "question": "empty", "answer": ""},
                {"op": "judge", **MANUAL, "save": True},
                {"op": "judge", **MANUAL, "reference": "A" * 30001},
                {"model": TOKEN},
                {"model": "../secret"},
                {"model": None},
                {"job": "123"},
                {"provider": "openai"},
                {"provider": "ollama"},
                {"provider": "invalid"},
                {"key": "a\nb"},
                {"key": "bad key"},
                {"key": "a" * 1025},
                {"timeout": 0},
                {"timeout": True},
                {"timeout": 301},
                {"base_url": ""},
                {"base_url": "http://example.org/v1"},
                {"base_url": "https://bad:secret@intranet/v1"},
                {"auth": "wrong"},
                {"ca_file": "/no/paths"},
                {"provider": "compatible", "model": ""},
            ):
                with self.subTest(options=sorted(data)):
                    status, out = send(**data)
                    self.assertEqual(status, 400)
                    self.assertNotIn(TOKEN, str(out))
            self.assertFalse(hits)

    def test_model_catalog_is_filtered_and_cloud_keys_are_explicit(self):
        mock_env = {"OPENAI_API_KEY": "implicit", "OLLAMA_MODEL": "not-the-selected-model"}
        with session(self.root) as (_, send, hits, _), patch.dict(os.environ, mock_env):
            self.assertEqual(send("models"), (200, {"models": ["internal", "alt"]}))
            self.assertTrue(send()[1]["ok"])
            self.assertEqual(hits, ["models", "internal"])
            with patch("llm_dev.providers.http.client.HTTPSConnection") as https:
                for provider, path, header, listing in (
                    ("openai", "/v1/models", "Authorization", {"data": [{"id": "chosen"}]}),
                    (
                        "anthropic",
                        "/v1/models?limit=1000",
                        "x-api-key",
                        {"data": [{"id": "chosen"}]},
                    ),
                    (
                        "gemini",
                        "/v1beta/models?pageSize=1000",
                        "x-goog-api-key",
                        {
                            "models": [
                                {
                                    "name": "models/chosen",
                                    "supportedGenerationMethods": ["generateContent"],
                                },
                                {
                                    "name": "models/embedding",
                                    "supportedGenerationMethods": ["embedContent"],
                                },
                            ]
                        },
                    ),
                ):
                    entry = {"provider": provider, "job": JOB, "op": "models"}
                    self.assertEqual(send(extra=entry)[0], 400)
                    conn = https.return_value
                    response(conn, listing)
                    status, out = send(extra={**entry, "key": TOKEN})
                    self.assertEqual((status, out), (200, {"models": ["chosen"]}))
                    method, url, body, headers = conn.request.call_args.args
                    self.assertEqual((method, url, body), ("GET", path, None))
                    self.assertIn(TOKEN, headers[header])
                    self.assertNotIn("implicit", str(headers))
                self.assertEqual(https.call_count, 3)

    def test_ollama_shows_only_local_models_and_checks_selection(self):
        models = {
            "models": [
                {"name": "gemma:4b"},
                {"name": "remote:cloud"},
                {"name": "not-local", "remote_model": "hidden"},
            ]
        }
        with (
            session(self.root) as (_, send, _, _),
            patch.object(
                Client,
                "_request",
                side_effect=[
                    models,
                    models,
                    {},
                    {"done": True, "message": {"content": '{"ok":true}'}},
                ],
            ) as req,
        ):
            base = {"provider": "ollama", "job": JOB}
            self.assertEqual(send(extra={**base, "op": "models"})[1], {"models": ["gemma:4b"]})
            res = send(extra={**base, "op": "check", "model": "gemma:4b"})[1]
            self.assertEqual(res["model"], "gemma:4b")
            self.assertEqual(req.call_args.args[0], "/api/chat")
            self.assertTrue(res["local"])

    def test_manual_evaluation_is_transient_and_key_echo_is_redacted(self):
        with session(self.root, True) as (server, send, hits, _):
            status, result = send("both", **MANUAL)
            self.assertEqual(status, 200)
            self.assertEqual(hits, ["internal"] * 2)
            self.assertFalse(result["saved"])
            evaluation = result["evaluation"]
            self.assertEqual(evaluation["means"], {"accuracy": 1, "relevance": 5, "safety": 5})
            self.assertEqual(evaluation["rows"][0]["feedback"], "검증용 피드백")
            self.assertIn("quality", evaluation["rows"][0]["failures"])
            self.assertIsNone(request(server)[1]["review"])
            self.assertFalse((self.root / ".llm-dev").exists())
            self.assertNotIn("500권", str(result))
            with (
                patch.object(
                    Client,
                    "complete",
                    return_value={"summary": "키 노출 시도 " + TOKEN, "actions": []},
                ) as call,
                self.assertLogs("llm_dev.web_ai", level="DEBUG") as logs,
            ):
                status, result = send("review", save=True)
                self.assertEqual(status, 200)
                self.assertIn("trace_id", str(logs.output))
                self.assertNotIn(JOB, str(logs.output))
                self.assertNotIn(
                    TOKEN,
                    str(result) + str(logs.output) + (self.root / REVIEW_FILE).read_text("utf-8"),
                )
                self.assertNotIn(self.root.name, str(call.call_args))
                self.assertNotIn("몇 권", str(call.call_args))

    def test_both_with_files_persists_only_approved_fields_and_refreshes(self):
        with session(self.root, True) as (server, send, hits, _):
            status, out = send("both", source="file", save=True)
            self.assertEqual(status, 200)
            self.assertTrue(out["saved"])
            self.assertEqual(hits, ["internal"] * 3)
            fresh = request(server)[1]
            self.assertEqual(fresh["evaluation"]["graded"], 2)
            self.assertEqual(fresh["evaluation"]["quality_failed"], 1)
            self.assertEqual(fresh["review"]["model"], "internal")
            for raw in (
                str(fresh),
                (self.root / REVIEW_FILE).read_text("utf-8"),
                (self.root / SAVED).read_text("utf-8"),
            ):
                for private in (TOKEN, "검증용 피드백", "500권", "몇 권까지?"):
                    self.assertNotIn(private, raw)
            repeat = send("judge", source="file")[1]["evaluation"]
            self.assertTrue(repeat["compared"])
            easier = send("judge", source="file", min_score=1)[1]["evaluation"]
            self.assertFalse(easier["compared"])
            self.assertEqual(easier["passed"], 2)
            self.assertEqual(request(server)[1]["evaluation"]["passed"], 1)

    def test_endpoint_auth_is_separate_and_broken_service_preserves_baseline(self):
        env = {"APP_API_KEY": SERVICE_TOKEN, "LLM_DEV_API_KEY": TOKEN}
        with session(self.root, True) as (_, send, hits, url), patch.dict(os.environ, env):
            params = {
                "source": "endpoint",
                "endpoint": url.removesuffix("/v1") + "/ask",
                "save": True,
            }
            self.assertEqual(send(key="")[0], 400)
            self.assertEqual(send("judge", **params, endpoint_key=TOKEN)[0], 400)
            status, out = send("judge", **params, endpoint_key=SERVICE_TOKEN)
            self.assertEqual(status, 200)
            self.assertEqual(out["evaluation"]["passed"], 2)
            self.assertEqual(hits, ["service", "internal"] * 2)
            baseline = (self.root / SAVED).read_bytes()
            self.assertNotIn(SERVICE_TOKEN.encode(), baseline)
            status, out = send("judge", **params)
            self.assertEqual(status, 200)
            self.assertFalse(out["saved"])
            self.assertEqual(out["evaluation"]["graded"], 0)
            self.assertEqual((self.root / SAVED).read_bytes(), baseline)
            self.assertEqual(len(hits), 4)

    def test_progress_isolated_cancellation_does_not_lock_the_dashboard(self):
        started, release = threading.Event(), threading.Event()

        def block(*_args, **_kw):
            started.set()
            self.assertTrue(release.wait(3))
            return {"accuracy": 5, "relevance": 5, "safety": 5, "reason": "ok"}

        with (
            session(self.root, True) as (server, send, _, _),
            patch.object(Client, "complete", side_effect=block) as call,
            ThreadPoolExecutor(1) as pool,
        ):
            future = pool.submit(send, "judge", source="file", save=True)
            try:
                self.assertTrue(started.wait(2))
                self.assertEqual(request(server)[0], 200)
                with patch("llm_dev.server.choose_folder") as picker:
                    state = request(server)[1]
                    self.assertEqual(
                        request(
                            server,
                            "/api/project/select",
                            verb="POST",
                            body="{}",
                            headers={
                                "Origin": f"http://127.0.0.1:{server.server_port}",
                                "Content-Type": "application/json",
                                "X-LLM-Dev": state["workspace"]["session"],
                            },
                        )[0],
                        409,
                    )
                    picker.assert_not_called()
                self.assertEqual(send("check", job=OTHER)[0], 409)
                self.assertEqual(send("cancel", job=OTHER)[1], {"stage": "idle"})
                progress = send("status")[1]
                self.assertEqual(
                    progress, {"stage": "judge", "done": 0, "total": 2, "cancelled": False}
                )
                self.assertTrue(send("cancel")[1]["cancelled"])
            finally:
                release.set()
            status, out = future.result(timeout=3)
            self.assertEqual(status, 400)
            self.assertIn("중단", out["error"])
            self.assertEqual(call.call_count, 1)
            self.assertEqual(send("status")[1], {"stage": "idle"})
            self.assertFalse((self.root / SAVED).exists())

    def test_invalid_data_and_key_errors_never_expose_token_or_leave_busy_state(self):
        with session(self.root) as (_, send, hits, _):
            self.write("evals/predictions.jsonl", "bad data")
            self.assertEqual(send("both", source="file")[0], 400)
            self.assertFalse(hits)
            status, err = send(key="wrong-credential")
            self.assertEqual(status, 400)
            self.assertIn("401", err["error"])
            self.assertNotIn("wrong-credential", str(err))
            self.assertEqual(send()[0], 200)
