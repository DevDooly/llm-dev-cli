"""Loopback-first dashboard. No arbitrary file service, command execution or uploads."""

from __future__ import annotations

import ipaddress
import os
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .dashboard import snapshot
from .files import Conflict, ProjectError, as_json, decode, parse_object, resource
from .inspection import redact
from .tasks import collect, public_path, set_task

ASSETS = {
    "/": ("index.html", "text/html"),
    "/assets/app.css": ("app.css", "text/css"),
    "/assets/app.js": ("app.js", "text/javascript"),
}


class Dashboard(ThreadingHTTPServer):
    def __init__(self, root: Path, host: str, port: int, edit: bool, demo: bool):
        host = "127.0.0.1" if host == "localhost" else host
        try:
            address = ipaddress.IPv4Address(host)
        except ValueError:
            raise ProjectError("--host에는 localhost 또는 IPv4 주소를 지정하세요.") from None
        if not 0 <= port <= 65535:
            raise ProjectError("--port는 0~65535 범위에서 선택하세요.")
        self.token = ""
        if not address.is_loopback:
            if edit:
                raise ProjectError("체크박스 수정은 로컬 루프백에서만 허용됩니다.")
            self.token = os.environ.get("LLM_DEV_VIEW_TOKEN", "")
            if (
                len(self.token) < 16
                or not self.token.isascii()
                or not self.token.isprintable()
                or " " in self.token
            ):
                raise ProjectError(
                    "외부 읽기 전용 접속에는 LLM_DEV_VIEW_TOKEN 환경변수(공백 없는 영문, 숫자, 기호 16자 이상)가 필요합니다."
                )
        self.edit_key = secrets.token_urlsafe(32) if edit else None
        self.root = root
        self.demo = demo
        self.lock = threading.Lock()
        self.cached: dict | None = None
        self.expires = 0.0
        self.assets = {
            route: (resource(f"assets/{name}").encode(), mime)
            for route, (name, mime) in ASSETS.items()
        }
        super().__init__((host, port), Handler)
        self.hosts = {f"{host}:{self.server_port}"}
        if address.is_loopback:
            self.hosts.add(f"localhost:{self.server_port}")

    def report(self):
        with self.lock:
            if self.cached is None or time.monotonic() >= self.expires:
                self.cached = snapshot(self.root, demo=self.demo)
                self.expires = time.monotonic() + 0.75
            return {**self.cached, "edit_key": self.edit_key}


class Handler(BaseHTTPRequestHandler):
    server_version = "llm-dev"
    sys_version = ""
    timeout = 8
    server: Dashboard

    def log_message(self, fmt, *args):
        # Request lines may contain project data. Never write them to the console.
        return

    def _send(self, status: int, body: bytes, mime: str):
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            (
                "default-src 'none'; style-src 'self'; script-src 'self'; "
                "connect-src 'self'; img-src data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
            ),
        )
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj):
        self._send(status, as_json(obj, compact=True).encode(), "application/json")

    def _error(self, status, reason):
        self._json(status, {"error": reason})

    def _allowed(self, path: str) -> bool:
        host = self.headers.get("Host", "").lower()
        if not self.server.token and host not in self.server.hosts:
            self._error(403, "호스트를 확인하세요.")
            return False
        if self.server.token and path not in ASSETS:
            provided = self.headers.get("Authorization", "")
            expected = "Bearer " + self.server.token
            if not secrets.compare_digest(provided.encode(), expected.encode()):
                self._error(401, "접속 토큰을 확인하세요.")
                return False
        return True

    def do_GET(self):
        try:
            url = urlsplit(self.path)
            if url.scheme or url.netloc:
                return self._error(400, "상대 요청 경로를 사용하세요.")
            if not self._allowed(url.path):
                return
            if url.path in self.server.assets:
                return self._send(200, *self.server.assets[url.path])
            if url.path in ("/api/snapshot", "/api/diagnostics", "/api/tasks"):
                data = self.server.report()
                key = {"/api/diagnostics": "diagnostics", "/api/tasks": "checklist"}.get(url.path)
                return self._json(200, data[key] if key else data)
            if url.path == "/api/doc":
                query = parse_qs(url.query, max_num_fields=2)
                requested = (query.get("path") or query.get("name") or [""])[0]
                with self.server.lock:
                    docs = collect(self.server.root)
                    exact = [d for d in docs.documents if public_path(d.path) == requested]
                    if "path" not in query and not exact:
                        exact = [
                            d for d in docs.documents if Path(public_path(d.path)).name == requested
                        ]
                    if len(exact) != 1:
                        return self._error(404, "목록에 없는 문서입니다.")
                    doc = exact[0]
                    return self._json(
                        200,
                        {
                            "path": public_path(doc.path),
                            "content": redact(doc.content),
                            "revision": doc.revision,
                        },
                    )
            return self._error(404, "요청한 항목을 찾을 수 없습니다.")
        except (ConnectionError, TimeoutError):
            return
        except (ProjectError, OSError, ValueError):
            return self._error(400, "프로젝트 경로, 설정과 요청 형식을 확인하세요.")

    def do_POST(self):
        if not self._allowed(self.path):
            return
        if self.path != "/api/task" or not self.server.edit_key:
            return self._error(403, "작업 수정이 허용되지 않았습니다.")
        origin = self.headers.get("Origin")
        provided = self.headers.get("X-LLM-Dev", "").encode()
        if origin != "http://" + self.headers.get("Host", "") or not secrets.compare_digest(
            provided, self.server.edit_key.encode()
        ):
            return self._error(403, "세션을 확인하세요. 새로고침이 필요합니다.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (
                not 1 <= length <= 1024
                or self.headers.get_content_type() != "application/json"
                or self.headers.get("Transfer-Encoding")
            ):
                return self._error(400, "요청 본문 형식을 확인하세요.")
            data = parse_object(decode(self.rfile.read(length), "request"), "request")
            if (
                set(data) != {"id", "done", "revision"}
                or type(data["done"]) is not bool
                or not isinstance(data["revision"], str)
                or not isinstance(data["id"], str)
            ):
                return self._error(400, "작업 ID, 상태와 문서 버전을 확인하세요.")
            with self.server.lock:
                self.server.cached = None
                set_task(self.server.root, data["id"], data["done"], data["revision"])
            return self._json(200, self.server.report())
        except Conflict:
            return self._error(409, "다른 곳에서 문서가 변경됐습니다. 새로고침 후 다시 선택하세요.")
        except (ConnectionError, TimeoutError):
            return
        except (ValueError, ProjectError, OSError):
            return self._error(400, "요청 또는 문서를 확인하세요.")


def serve(
    root: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8899,
    edit: bool = False,
    auto_open: bool = False,
    demo: bool = False,
):
    with Dashboard(root, host, port, edit, demo) as server:
        server.report()
        local = "127.0.0.1" if host in ("localhost", "0.0.0.0") else host
        url = f"http://{local}:{server.server_port}/"
        mode = "체크박스 수정 가능" if edit else "읽기 전용"
        print(f"llm-dev  ·  {mode}  ·  {url}  ·  Ctrl+C로 종료", flush=True)
        if server.token:
            print(f"외부 바인딩 {host}  ·  HTTP 연결입니다. 신뢰할 수 있는 경로에서만 열어 주세요.")
        if auto_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n대시보드를 종료했습니다.")
