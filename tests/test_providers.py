import getpass
import io
import json
import os
import ssl
import threading
from contextlib import redirect_stderr
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from llm_dev.cli import main
from llm_dev.files import ProjectError
from llm_dev.providers import MAX_RESPONSE, Client, Target
from tests.support import ProjectTest

KEY = "unit-test-" + "opaque" * 4
OK = '{"ok":true}'


def response(conn, obj, status=200):
    res = conn.getresponse.return_value
    res.status = status
    res.read.return_value = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
    return res


class ProviderTests(ProjectTest):
    def setUp(self):
        super().setUp()
        # Keep the Windows system environment needed by OpenSSL at startup.
        env = patch.dict(
            os.environ,
            {
                key: ""
                for key in (
                    "OPENAI_API_KEY",
                    "ANTHROPIC_API_KEY",
                    "GEMINI_API_KEY",
                    "LLM_DEV_API_KEY",
                    "LLM_DEV_PROVIDER",
                    "LLM_DEV_MODEL",
                    "OLLAMA_MODEL",
                    "LLM_DEV_BASE_URL",
                )
            },
        )
        env.start()
        self.addCleanup(env.stop)

    def test_provider_routes_headers_and_envelopes(self):
        for provider, env, host, path, header, result in [
            (
                "openai",
                "OPENAI_API_KEY",
                "api.openai.com",
                "/v1/responses",
                "Authorization",
                {
                    "status": "completed",
                    "output": [
                        {"type": "reasoning"},
                        {"type": "message", "content": [{"type": "output_text", "text": OK}]},
                    ],
                },
            ),
            (
                "claude",
                "ANTHROPIC_API_KEY",
                "api.anthropic.com",
                "/v1/messages",
                "x-api-key",
                {
                    "content": [
                        {"type": "thinking", "thinking": "hidden"},
                        {"type": "text", "text": "```json\n" + OK + "\n```"},
                    ]
                },
            ),
            (
                "gemini",
                "GEMINI_API_KEY",
                "generativelanguage.googleapis.com",
                "/v1beta/models/test-model:generateContent",
                "x-goog-api-key",
                {
                    "candidates": [
                        {"content": {"parts": [{"thought": True, "text": "hidden"}, {"text": OK}]}}
                    ]
                },
            ),
        ]:
            with (
                self.subTest(provider=provider),
                patch.dict(os.environ, {env: KEY}),
                patch("llm_dev.providers.http.client.HTTPSConnection") as connection,
            ):
                conn = connection.return_value
                response(conn, result)
                client = Client.connect(provider, "test-model")
                data = client.check()
                self.assertTrue(data["ok"])
                self.assertFalse(data["local"])
                self.assertNotIn(KEY, repr(client) + str(data))
                self.assertEqual(connection.call_args.args, (host, 443))
                self.assertEqual(
                    connection.call_args.kwargs["context"].verify_mode, ssl.CERT_REQUIRED
                )
                method, url, body, headers = conn.request.call_args.args
                self.assertEqual((method, url), ("POST", path))
                self.assertEqual(headers[header], ("Bearer " if provider == "openai" else "") + KEY)
                self.assertNotIn(KEY, url + body.decode())
                if provider == "openai":
                    self.assertIs(json.loads(body)["store"], False)
                if provider == "claude":
                    self.assertEqual(headers["anthropic-version"], "2023-06-01")
                conn.close.assert_called_once()

    def test_cli_reads_one_secret_from_stdin_not_argv(self):
        with (
            patch("sys.stdin", io.StringIO(KEY + "\nother line\n")) as stream,
            patch("llm_dev.providers.http.client.HTTPSConnection") as connection,
        ):
            conn = connection.return_value
            response(conn, {"content": [{"type": "text", "text": OK}]})
            result = self.result("ai", "--provider", "anthropic", "--key-stdin", "--check")
            self.assertEqual(stream.readline(), "other line\n")
            self.assertNotIn(KEY, json.dumps(result))
            self.assertEqual(conn.request.call_args.args[3]["x-api-key"], KEY)
            self.assertEqual(list(self.root.iterdir()), [])
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            main(["ai", "--provider", "openai", "--api-key", KEY])
        self.assertNotIn(KEY, err.getvalue())

    def test_hidden_prompt_precedence_and_no_echo_fallback(self):
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "from-env"}),
            patch("sys.stdin.isatty", return_value=True),
            patch("getpass.getpass", return_value=KEY) as ask,
        ):
            self.assertEqual(Client.connect("openai").secret, "from-env")
            ask.assert_not_called()
            self.assertEqual(Client.connect("openai", ask=True).secret, KEY)
            ask.side_effect = getpass.GetPassWarning("will echo")
            self.assertRaises(ProjectError, Client.connect, "openai", ask=True)
            self.assertRaises(ProjectError, Client.connect, "openai", stdin=True)
        for value in ("", " \n", "value with spaces\n", "a" * 1025, "header\x01value"):
            with patch("sys.stdin", io.StringIO(value)):
                self.assertRaises(ProjectError, Client.connect, "openai", stdin=True)

    def test_connections_are_explicit_and_checked_before_use(self):
        with (
            patch("sys.stdin", io.StringIO("")),
            patch("llm_dev.providers.http.client.HTTPSConnection") as connection,
        ):
            self.assertRaises(ProjectError, Client.connect, "gemini")
            for opts in [
                {"provider": "openai", "base_url": "https://unrelated.invalid"},
                {"provider": "anthropic", "ca_file": "some.pem"},
                {"provider": "ollama", "base_url": "https://other.example"},
                {"provider": "ollama", "stdin": True},
                {"provider": "compatible", "model": "m"},
                {"provider": "compatible", "base_url": "https://corp.example/v1"},
                {"provider": "other"},
                {"provider": "openai", "model": "bad name"},
                {"provider": "openai", "timeout": float("nan")},
                {"provider": "openai", "timeout": 301},
            ]:
                self.assertRaises(ProjectError, Client.connect, **opts)
            connection.assert_not_called()

    def test_urls_do_not_allow_credentials_queries_or_remote_http(self):
        for url in (
            "http://intranet.local/v1",
            "https://user@example.org/v1",
            "https://outside.example/path?q=1",
            "https://example.org/a#key",
            "https://example.org/..",
            "https://example.org/../b",
            "http://localhost:0/v1",
            "http://localhost:99999/v1",
            "http://[::1",
            "https://host/a\\b",
            "https://example.org/%2e%2e",
            "https://host\n",
            "file:///tmp/rows",
            "https://host:",
        ):
            with self.subTest(url=url):
                self.assertRaises(ProjectError, Target.parse, url, "compatible")
        self.assertEqual(Target.parse("http://localhost:11434/", "ollama").host, "127.0.0.1")
        self.assertTrue(Target.parse("http://[::1]:1234/v1", "compatible").local)
        self.assertFalse(Target.parse("https://private.example:443/gateway/v1", "compatible").local)

    def test_private_server_ca_and_headers_are_separate_from_cloud(self):
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": KEY, "GEMINI_API_KEY": KEY}),
            patch("llm_dev.providers.ssl.create_default_context") as ctx,
            patch("llm_dev.providers.http.client.HTTPSConnection") as connection,
        ):
            url = "https://llm.example.net/internal/v1/"
            client = Client.connect("compatible", "corp:model", url, ca_file="root.pem")
            conn = connection.return_value
            response(conn, {"choices": [{"message": {"content": OK}}]})
            self.assertTrue(client.check()["ok"])
            ctx.return_value.load_verify_locations.assert_called_once_with(cafile="root.pem")
            self.assertEqual(conn.request.call_args.args[1], "/internal/v1/chat/completions")
            self.assertNotIn(KEY, str(conn.request.call_args))
            for mode in ("x-api-key", "api-key", "bearer"):
                with patch.dict(os.environ, {"LLM_DEV_API_KEY": "example-company-key"}):
                    client = Client.connect("compatible", "test", url, auth=mode)
                    client.check()
                    headers = conn.request.call_args.args[-1]
                    if mode == "bearer":
                        self.assertEqual(headers["Authorization"], "Bearer example-company-key")
                    else:
                        self.assertEqual(headers[mode], "example-company-key")

    def test_ollama_local_only_and_active_model_selection(self):
        responses = [
            {"models": [{"name": "local:1"}, {"name": "local:2"}, {"name": "other:cloud"}]},
            {"models": [{"name": "local:2"}]},
            {"capabilities": ["completion"]},
            {"message": {"content": OK}, "done": True},
        ]
        with (
            patch.object(Client, "_request", side_effect=responses) as req,
            patch.dict(os.environ, {"OPENAI_API_KEY": KEY, "LLM_DEV_API_KEY": KEY}),
        ):
            client = Client.connect()
            self.assertEqual(client.model, "local:2")
            self.assertFalse(client.secret)
            self.assertTrue(client.check()["ok"])
            self.assertEqual(
                [c.args[0] for c in req.call_args_list],
                ["/api/tags", "/api/ps", "/api/show", "/api/chat"],
            )
            self.assertFalse(req.call_args.args[1]["stream"])
            self.assertEqual(req.call_args.args[1]["format"], "json")
        with patch.object(
            Client, "_request", side_effect=[{"models": [{"name": "gemma:latest"}]}, {}]
        ):
            self.assertEqual(Client.connect("ollama", "gemma").model, "gemma:latest")

    def test_no_cloud_forwarding_or_auto_pull(self):
        for replies in (
            [{"models": []}],
            [{"models": [{"name": "thing:cloud"}]}],
            [{"models": [{"name": "other:2", "remote_model": "hosted"}]}],
            [{"models": [{"name": "local:1"}]}, {"remote_host": "https://outside.example"}],
            [{"models": [{"name": "local:1"}, {"name": "local:2"}]}, {"models": []}],
        ):
            with patch.object(Client, "_request", side_effect=replies) as req:
                self.assertRaises(ProjectError, Client.connect, "ollama")
                self.assertTrue(
                    all(
                        c.args[0] in ("/api/ps", "/api/tags", "/api/show")
                        for c in req.call_args_list
                    )
                )

    def test_status_errors_never_follow_redirects_or_show_secrets(self):
        for status in (301, 307, 400, 401, 403, 404, 422, 429, 500):
            with (
                self.subTest(status=status),
                patch.dict(os.environ, {"OPENAI_API_KEY": KEY}),
                patch("llm_dev.providers.http.client.HTTPSConnection") as connection,
            ):
                conn = connection.return_value
                reply = response(conn, {"error": {"message": KEY}}, status)
                out, err = self.cli("ai", "--provider", "openai", "--check", "--json", code=2)
                self.assertEqual(out, "")
                self.assertNotIn(KEY, err)
                self.assertIn(str(status), json.loads(err)["error"])
                reply.read.assert_not_called()
                conn.request.assert_called_once()
                conn.close.assert_called_once()

    def test_bad_payload_or_network_failure_is_bounded(self):
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": KEY}),
            patch("llm_dev.providers.http.client.HTTPSConnection") as connection,
        ):
            client = Client.connect("openai")
            conn = connection.return_value
            for bad in (
                b"x" * (MAX_RESPONSE + 1),
                b"non-json",
                {},
                {"status": "completed", "output": [None]},
                {"status": "incomplete", "output": []},
                {
                    "status": "completed",
                    "output": [
                        {"type": "message", "content": [{"type": "output_text", "text": "{}"}]}
                    ],
                },
            ):
                response(conn, bad)
                self.assertRaises(ProjectError, client.check)
            for failure in (TimeoutError(KEY), ssl.SSLError(KEY), OSError(KEY)):
                conn.request.side_effect = failure
                with self.assertRaises(ProjectError) as err:
                    client.check()
                self.assertNotIn(KEY, str(err.exception))
            self.assertRaises(ProjectError, client.complete, "s", {"value": "X" * 40000})

    def test_real_compatible_http_endpoint(self):
        calls = []

        class Local(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append((self.path, self.headers.get("Authorization"), body))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"message": {"content": OK}}]}).encode())

        with HTTPServer(("127.0.0.1", 0), Local) as server:
            thread = threading.Thread(
                target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
            )
            thread.start()
            try:
                with patch.dict(os.environ, {"LLM_DEV_API_KEY": KEY}):
                    result = self.result(
                        "ai",
                        "--provider",
                        "compatible",
                        "--model",
                        "my-model",
                        "--check",
                        "--base-url",
                        f"http://localhost:{server.server_port}/v1",
                    )
            finally:
                server.shutdown()
                thread.join(2)
        self.assertTrue(result["ok"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ("/v1/chat/completions", "Bearer " + KEY))
        self.assertEqual(calls[0][2]["model"], "my-model")
        self.assertNotIn(KEY, json.dumps(calls[0][2]))
