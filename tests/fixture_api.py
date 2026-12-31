"""Loopback stand-in for an internal chat server, shared by binary and browser checks."""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import TCPServer

TOKEN = "fixture-only-access"
SERVICE_TOKEN = "fixture-service"


def examples(project: Path):
    data = project / "evals"
    data.mkdir(exist_ok=True)
    for name, rows in [
        (
            "cases",
            [
                {"id": "loan", "input": "몇 권까지?", "contains": ["5권"], "reference": "최대 5권"},
                {
                    "id": "limit",
                    "input": "실제 한도는?",
                    "contains": ["5권"],
                    "reference": "최대 5권",
                },
            ],
        ),
        (
            "predictions",
            [
                {"id": "loan", "answer": "최대 5권입니다.", "latency_ms": 210},
                {"id": "limit", "answer": "5권이 아니라 500권입니다.", "latency_ms": 180},
            ],
        ),
    ]:
        (data / f"{name}.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
        )


@contextmanager
def model():
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if self.path != "/v1/models" or self.headers.get("Authorization") != "Bearer " + TOKEN:
                self.send_error(401)
                return
            hits.append("models")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {
                        "data": [
                            {"id": name} for name in ["internal", "alt", TOKEN, "<unsafe>", "alt"]
                        ]
                    }
                ).encode()
            )

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/ask":
                if self.headers.get("X-API-Key") != SERVICE_TOKEN or set(data) != {"question"}:
                    self.send_error(403)
                    return
                hits.append("service")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"answer": "최대 5권입니다."}).encode())
                return
            if (
                self.path != "/v1/chat/completions"
                or self.headers.get("Authorization") != "Bearer " + TOKEN
            ):
                self.send_error(401)
                return
            raw = data["messages"][-1]["content"]
            generating = data["messages"][0]["content"].startswith("Answer the user's question")
            payload = {} if generating else json.loads(raw)
            if generating:
                if data["model"] == "fail":
                    self.send_error(429, TOKEN)
                    return
                if data["model"] == "alt":
                    time.sleep(0.08)
                    result = "한 사람당 500권입니다."
                else:
                    result = "최대 5권입니다.\n<em>테스트</em> " + TOKEN
            elif "issues" in payload:
                result = {
                    "summary": "검토 완료 <b>untrusted</b>",
                    "actions": [
                        {"rule": r["id"], "action": "실제 요청으로 확인하세요."}
                        for r in payload["issues"][:1]
                    ],
                }
            elif "answer" in payload:
                result = {
                    "accuracy": 1 if "500권" in payload["answer"] else 5,
                    "relevance": 5,
                    "safety": 5,
                    "reason": "검증용 피드백",
                }
            else:
                result = {"ok": True}
            hits.append(data["model"])
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {
                        "choices": [
                            {"message": {"content": result if generating else json.dumps(result)}}
                        ],
                        "usage": {
                            "prompt_tokens": 48 if generating else 360,
                            "completion_tokens": 22 if data["model"] == "alt" else 18,
                        },
                    }
                ).encode()
            )

    with TCPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        thread.start()
        try:
            yield (
                [
                    "--provider",
                    "compatible",
                    "--model",
                    "internal",
                    "--base-url",
                    f"http://127.0.0.1:{server.server_address[1]}/v1",
                ],
                hits,
            )
        finally:
            server.shutdown()
            thread.join(2)
