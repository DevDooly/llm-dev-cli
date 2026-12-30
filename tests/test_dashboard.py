import http.client
import json
import os
import re
import threading
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import quote

from llm_dev.dashboard import html_report, markdown_report, snapshot
from llm_dev.files import ProjectError
from llm_dev.server import Dashboard
from tests.support import ProjectTest


@contextmanager
def running(root, edit=False):
    with Dashboard(root, "127.0.0.1", 0, edit, False) as server:
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(2)


def request(server, path="/api/snapshot", *, verb="GET", headers=None, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)
    try:
        conn.request(verb, path, body=body, headers=headers or {})
        response = conn.getresponse()
        content = response.read()
        if "application/json" in response.getheader("Content-Type", ""):
            content = json.loads(content)
        return response.status, content, dict(response.getheaders())
    finally:
        conn.close()


class DashboardTests(ProjectTest):
    def test_local_startup_does_not_require_reverse_dns(self):
        with patch("socket.getfqdn", side_effect=AssertionError("unexpected DNS lookup")):
            with running(self.root) as server:
                self.assertEqual(server.server_name, "127.0.0.1")
                self.assertGreater(server.server_port, 0)
                self.assertEqual(request(server)[0], 200)

    def test_read_only_dashboard_and_assets(self):
        self.result("init", "--preset", "minimal")
        with running(self.root) as server:
            status, data, headers = request(server)
            self.assertEqual(status, 200)
            self.assertIsNone(data["edit_key"])
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertNotIn("documents", data)
            self.assertEqual(data["checklist"], self.result("status"))
            self.assertEqual(data["diagnostics"], self.result("doctor"))
            self.assertEqual(request(server, "/api/tasks")[1], data["checklist"])
            self.assertEqual(request(server, "/api/diagnostics")[1], data["diagnostics"])
            self.assertEqual(request(server, "/api/task", verb="POST")[0], 403)
            for path in ("/", "/assets/app.js", "/assets/app.css"):
                status, contents, headers = request(server, path)
                self.assertEqual(status, 200)
                self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
                self.assertGreater(len(contents), 1200)

    def test_only_known_documents_are_exposed(self):
        self.write(".env", "PRIVATE")
        self.write("README.md", "# root")
        self.write("docs/README.md", "# docs")
        self.write("docs/한글.md", "# sample")
        self.write("docs/sub/private.md", "PRIVATE")
        (self.base / "outside.md").write_bytes(b"PRIVATE")
        with running(self.root) as server:
            for name in (
                "../outside.md",
                "/etc/hosts",
                ".env",
                "docs/sub/private.md",
                "..\\outside.md",
                "docs/../.env",
                "not-found.md",
            ):
                status, result, _ = request(server, "/api/doc?path=" + quote(name))
                self.assertEqual(status, 404)
                self.assertNotIn("PRIVATE", str(result))
            for name, body in [
                ("README.md", "# root"),
                ("docs/README.md", "# docs"),
                ("docs/한글.md", "# sample"),
            ]:
                status, result, _ = request(server, "/api/doc?path=" + quote(name))
                self.assertEqual(status, 200)
                self.assertEqual(result["content"], body)
            self.assertEqual(request(server, "/assets/../.env")[0], 404)
            self.assertEqual(request(server, "/api/doc?name=.env")[0], 404)
            self.assertEqual(request(server, headers={"Host": "unrelated.invalid"})[0], 403)

    def test_links_are_not_in_the_document_allowlist(self):
        private = self.base / "secret.md"
        private.write_bytes(b"secret")
        self.link(self.root / "notes.md", private)
        with running(self.root) as server:
            self.assertEqual(request(server, "/api/doc?path=notes.md")[0], 404)
            self.assertEqual(request(server)[1]["diagnostics"]["skipped_links"], 1)

    def test_local_edit_origin_key_and_optimistic_revision_are_required(self):
        doc = self.write("README.md", b"- [ ] first\r\n")
        with running(self.root, True) as server:
            data = request(server)[1]
            task = data["checklist"]["tasks"][0]
            revision = data["checklist"]["files"][0]["revision"]
            payload = {"id": task["id"], "revision": revision, "done": True}
            headers = {
                "Content-Type": "application/json",
                "X-LLM-Dev": data["edit_key"],
                "Origin": f"http://127.0.0.1:{server.server_port}",
            }

            def update(options, obj=payload):
                return request(
                    server, "/api/task", verb="POST", headers=options, body=json.dumps(obj)
                )

            for invalid in [
                {"X-LLM-Dev": "bad"},
                {"Origin": "http://third-party.invalid"},
                {"Origin": ""},
            ]:
                self.assertEqual(update({**headers, **invalid})[0], 403)
            self.assertEqual(update({**headers, "Content-Type": "text/plain"})[0], 400)
            self.assertEqual(update(headers, {**payload, "done": "false"})[0], 400)
            self.assertEqual(update(headers, {**payload, "path": "README.md"})[0], 400)
            self.assertEqual(doc.read_bytes(), b"- [ ] first\r\n")
            status, updated, _ = update(headers)
            self.assertEqual(status, 200)
            self.assertEqual(updated["checklist"]["done"], 1)
            self.assertEqual(doc.read_bytes(), b"- [x] first\r\n")
            self.assertEqual(update(headers)[0], 409)
            self.assertEqual(doc.read_bytes(), b"- [x] first\r\n")

    def test_external_binding_requires_token_and_is_read_only(self):
        with patch.dict(os.environ, {"LLM_DEV_VIEW_TOKEN": ""}):
            self.assertRaises(ProjectError, Dashboard, self.root, "0.0.0.0", 0, False, False)
        with patch.dict(os.environ, {"LLM_DEV_VIEW_TOKEN": "temporary-local-test"}):
            self.assertRaises(ProjectError, Dashboard, self.root, "0.0.0.0", 0, True, False)
        # Test the authenticated handler locally without opening a LAN listener.
        with running(self.root) as server:
            server.token = "temporary-local-test"
            self.assertEqual(request(server)[0], 401)
            self.assertEqual(request(server, "/api/doc?path=README.md")[0], 401)
            self.assertEqual(
                request(server, headers={"Authorization": "Bearer " + server.token})[0], 200
            )
            self.assertEqual(request(server, "/")[0], 200)

    def test_html_is_self_contained_and_never_breaks_out_of_data(self):
        payload = "</script><script>window.shouldNeverRun = 1</script>"
        token = "sk-proj-" + "h9z" * 12
        self.write("guide.md", f"# 제목\n- [ ] {payload}\nprivate body {token}")
        public = snapshot(self.root)
        self.assertNotIn("private body", json.dumps(public))
        with_docs = snapshot(self.root, include_docs=True)
        html = html_report(with_docs)
        self.assertNotIn(payload, html)
        self.assertNotIn(token, html)
        self.assertNotIn('<script defer src="/', html)
        self.assertNotIn('rel="stylesheet"', html)
        self.assertIn("Content-Security-Policy", html)
        match = re.search(r'id="snapshot">(.*?)</script>', html)
        self.assertEqual(json.loads(match[1]), with_docs)
        self.assertNotIn("edit_key", with_docs)
        self.assertNotIn(payload, markdown_report(with_docs))

    def test_masked_document_names_are_still_distinct_and_editable(self):
        markers = ["sk-proj-" + pair * 15 for pair in ("ab", "ac")]
        for value in markers:
            self.write(f"docs/{value}.md", f"# {value}\n- [ ] {value}")
        data = snapshot(self.root, include_docs=True)
        status = self.result("status")
        self.assertEqual(status, data["checklist"])
        self.assertEqual(len(data["documents"]), 2)
        with running(self.root) as server:
            for doc in status["files"]:
                path = doc["path"]
                self.assertIn(path, data["documents"])
                code, response, _headers = request(server, "/api/doc?path=" + quote(path))
                self.assertEqual(code, 200)
                self.assertEqual(response["path"], path)
                self.assertEqual(response["content"], data["documents"][path])
        change = self.result("task", status["tasks"][0]["id"], "--done")
        self.assertTrue(change["changed"])
        for value in markers:
            for output in (json.dumps(data), markdown_report(data), html_report(data), str(change)):
                self.assertNotIn(value, output)

    def test_report_export_format_and_overwrite_policy(self):
        self.result("init", "--stack", "none")
        path = self.base / "my-report.html"
        self.cli("report", "-o", str(path))
        self.assertIn(b'id="snapshot"', path.read_bytes())
        path.write_bytes(b"existing")
        self.cli("report", "-o", str(path), code=2)
        self.assertEqual(path.read_bytes(), b"existing")
        self.cli("report", "-o", str(path), "--force")
        self.assertGreater(path.stat().st_size, 5000)
        self.cli("report", "-o", str(path), "--format", "json", code=2)
        self.cli("report", "--format", "md", "--include-docs", code=2)
        self.assertNotIn("documents", self.result("report"))
        self.assertIn("documents", self.result("report", "--include-docs"))
        body, _ = self.cli("report", "--format", "md")
        self.assertIn("답변 평가", body)

    def test_bad_evaluation_does_not_take_down_diagnostics(self):
        self.result("init", "--stack", "none")
        self.write("evals/predictions.jsonl", "bad data")
        data = snapshot(self.root)
        self.assertTrue(data["evaluation_error"])
        self.assertIsNone(data["evaluation"])
        self.assertGreater(data["checklist"]["total"], 0)
