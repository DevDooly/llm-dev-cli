import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from app.main import app
from app.service import RateLimiter, mask_pii


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        environment = patch.dict(os.environ, {"APP_API_KEY": "", "OLLAMA_MODEL": ""})
        environment.start()
        self.addCleanup(environment.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    async def test_cases(self):
        cases = Path(__file__).resolve().parents[1] / "evals" / "cases.jsonl"
        for line in cases.read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            with self.subTest(case=case["id"]):
                reply = await self.client.post("/ask", json={"question": case["input"]})
                self.assertEqual(reply.status_code, 200)
                self.assertTrue(reply.headers["X-Trace-Id"])
                result = reply.json()["data"]
                for term in case.get("contains", []):
                    self.assertIn(term, result["answer"])
                for term in case.get("excludes", []):
                    self.assertNotIn(term, result["answer"])
                if "sources" in case:
                    self.assertCountEqual(case["sources"], result["sources"])

    async def test_errors_do_not_echo_the_input(self):
        result = await self.client.post("/ask", json={"unexpected": "private"})
        self.assertEqual(result.status_code, 422)
        self.assertNotIn("private", result.text)
        with patch.dict(os.environ, {"APP_API_KEY": "local"}):
            result = await self.client.post("/ask", json={"question": "대출"})
            self.assertEqual(result.status_code, 401)
            self.assertFalse(result.json()["success"])

    async def test_quota_and_privacy(self):
        limiter = RateLimiter(limit=1)
        self.assertTrue(limiter.allow())
        self.assertFalse(limiter.allow())
        self.assertEqual(mask_pii("sample@example.org 010-0000-0000"), "[가림] [가림]")

    async def test_local_llm_sees_masked_input_and_reports_usage(self):
        body = {"response": "5권까지", "prompt_eval_count": 15, "eval_count": 8}
        reply = httpx.Response(200, json=body, request=httpx.Request("POST", "http://test"))
        with patch.dict(os.environ, {"OLLAMA_MODEL": "local"}), patch(
            "app.service.httpx.AsyncClient.post", return_value=reply
        ) as send:
            result = await self.client.request("POST", "/ask", json={"question": "sample@example.org 대출"})
            self.assertEqual(result.json()["data"]["tokens"], 23)
            self.assertEqual(result.json()["data"]["mode"], "ollama")
            self.assertNotIn("sample@example.org", send.call_args.kwargs["json"]["prompt"])

    async def test_provider_timeout_uses_the_source(self):
        with patch.dict(os.environ, {"OLLAMA_MODEL": "local"}), patch(
            "app.service.generate", side_effect=httpx.ReadTimeout("timeout")
        ):
            result = await self.client.post("/ask", json={"question": "대출"})
            self.assertEqual(result.json()["data"]["mode"], "fallback")
