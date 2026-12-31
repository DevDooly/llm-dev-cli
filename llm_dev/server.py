"""Loopback-first dashboard. No arbitrary file service, command execution or uploads."""

from __future__ import annotations

import ipaddress
import os
import secrets
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import parse_qs, urlsplit

from . import __version__, library
from .dashboard import snapshot
from .desktop import choose_folder, open_dashboard
from .evaluation import prepare_evaluation
from .files import Conflict, ProjectError, as_json, decode, parse_object, project_root, resource
from .history import Evaluation
from .inspection import redact
from .project import load_settings
from .tasks import collect, public_path, set_task
from .web_ai import MAX_BODY, WebAI, capabilities

ASSETS = {
    "/": ("index.html", "text/html"),
    "/assets/app.css": ("app.css", "text/css"),
    "/assets/compare.css": ("compare.css", "text/css"),
    "/assets/app.js": ("app.js", "text/javascript"),
    "/assets/ai.js": ("ai.js", "text/javascript"),
    "/assets/compare.js": ("compare.js", "text/javascript"),
    "/assets/trends.js": ("trends.js", "text/javascript"),
    "/assets/batch-export.js": ("batch-export.js", "text/javascript"),
    "/assets/xlsx.js": ("xlsx.js", "text/javascript"),
    "/assets/batch-print.css": ("batch-print.css", "text/css"),
    "/assets/history.js": ("history.js", "text/javascript"),
}
HISTORY_PATHS = {
    "/api/history/" + action
    for action in (
        "list",
        "compare",
        "delete",
        "diagnose",
        "evaluate",
        "comparisons",
        "comparison-detail",
        "remove-comparison",
        "questions",
        "save-question",
        "delete-question",
    )
}
AI_PATHS = ("/api/ai", "/api/ai/status", "/api/ai/cancel")
SELECT = "/api/project/select"
OPEN = "/api/project/open"
FORGET = "/api/project/forget"
PROFILE = "/api/ai/profile"
PING = "/api/project/ping"
QUIT = "/api/project/quit"
IDLE_SECONDS = 180


class Dashboard(ThreadingHTTPServer):
    def __init__(
        self,
        root: Path | None,
        host: str,
        port: int,
        edit: bool,
        demo: bool,
        *,
        ca_file: str | None = None,
    ):
        host = "127.0.0.1" if host == "localhost" else host
        try:
            address = ipaddress.IPv4Address(host)
        except ValueError:
            raise ProjectError("--host에는 localhost 또는 IPv4 주소를 지정하세요.") from None
        if not 0 <= port <= 65535:
            raise ProjectError("--port는 0~65535 범위에서 선택하세요.")
        if root is None and (not address.is_loopback or demo):
            raise ProjectError("폴더 선택으로 시작하려면 로컬 대시보드를 사용하세요.")
        self.token = ""
        if not address.is_loopback:
            if ca_file:
                raise ProjectError("외부 읽기 전용 대시보드에서는 모델 CA를 설정할 수 없습니다.")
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
        self.launcher = root is None
        self.workspace_key = secrets.token_urlsafe(32) if address.is_loopback and not demo else None
        self.edit = edit
        self.edit_key = secrets.token_urlsafe(32) if edit and root is not None else None
        self.ai = WebAI(ca_file, history=not demo) if address.is_loopback else None
        self.root = root
        self.demo = demo
        self.lock = threading.Lock()
        self.operation = threading.Lock()
        self.stopping = False
        self.idle_until: float | None = None
        self.cached: dict | None = None
        self.recorded = False
        self.history_error = False
        self.expires = 0.0
        self.assets = {
            route: (resource(f"assets/{name}").encode(), mime)
            for route, (name, mime) in ASSETS.items()
        }
        super().__init__((host, port), Handler)
        self.hosts = {f"{host}:{self.server_port}"}
        if address.is_loopback:
            self.hosts.add(f"localhost:{self.server_port}")

    def server_bind(self) -> None:
        # HTTPServer normally reverse-resolves the bind address. This can block even
        # on loopback when DNS is offline. All supported bind addresses are numeric.
        TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        assert isinstance(host, str)
        self.server_name, self.server_port = host, port

    def touch(self):
        if self.idle_until is not None:
            self.idle_until = time.monotonic() + IDLE_SECONDS

    def service_actions(self):
        # A double-click may leave no visible console. Stop after all tabs leave.
        if self.idle_until is None or time.monotonic() < self.idle_until:
            return
        if self.operation.acquire(blocking=False):
            try:
                if not self.stopping and time.monotonic() >= self.idle_until:
                    self.stopping = True
                    threading.Thread(target=self.shutdown, daemon=True).start()
            finally:
                self.operation.release()

    def post_key(self, path: str) -> str | None:
        if self.token or self.stopping:
            return None
        if path in (SELECT, OPEN, FORGET) or (self.launcher and path in (PING, QUIT)):
            return self.workspace_key
        if self.root is not None:
            if path in HISTORY_PATHS:
                return self.workspace_key
            if self.ai and (path in AI_PATHS or (path == PROFILE and self.workspace_key)):
                return self.ai.session
            if path == "/api/task":
                return self.edit_key
        return None

    @contextmanager
    def reserve(self, path: str):
        # Status and cancellation must stay responsive during inference. Serialize
        # changes across tabs, but never hold the snapshot lock over a native dialog.
        if path in (
            "/api/ai/status",
            "/api/ai/cancel",
            "/api/history/list",
            "/api/history/compare",
            "/api/history/comparisons",
            "/api/history/comparison-detail",
            "/api/history/questions",
            PING,
        ):
            yield
            return
        if not self.operation.acquire(blocking=False):
            raise Conflict("다른 작업을 진행 중입니다. 작업을 마친 뒤 다시 시도하세요.")
        try:
            yield
        finally:
            self.touch()
            self.operation.release()

    def _snapshot(self, root: Path, session: str | None) -> dict:
        data = snapshot(root, demo=self.demo)
        if session and not self.token:
            data["ai"] = capabilities(root, session, data["evaluation"])
        return data

    def _remember(self, root: Path, report: dict, origin: str = "open") -> dict:
        self.recorded = True
        result = library.record(
            root, report["project"]["name"], report["diagnostics"], origin=origin
        )
        self.history_error = not result
        return result

    def run_history(self, root: Path, action: str, data: dict) -> dict:
        if action in ("questions", "save-question", "delete-question"):
            return library.questions(
                root, action, data, self.report() if action == "save-question" else None
            )
        if action not in ("diagnose", "evaluate"):
            return library.runs(root, action, data)
        if set(data) != {"project"} or library.identity(root) != data["project"]:
            raise Conflict("프로젝트가 변경됐습니다. 새로고침하세요.")
        if action == "diagnose":
            assert self.ai
            report = self._snapshot(root, self.ai.session)
            with self.lock:
                self.cached = report
                self.expires = time.monotonic() + 0.75
                keys = self._remember(root, report, "web")
        else:
            # Only the project's standard response file. No endpoints or model calls.
            settings = load_settings(root)
            plan = prepare_evaluation(root, threshold=settings.min_pass if settings else 100)
            batch = Evaluation(plan.run(), plan.cases)
            keys = library.record(root, root.name, None, origin="web", evaluation=batch)
        if not keys:
            raise ProjectError(library.UNAVAILABLE)
        return keys

    def select_project(self, uid: str | None = None) -> bool:
        folder = library.lookup(uid) if uid is not None else choose_folder()
        if folder is None:
            return False
        assert self.ai is not None
        session = secrets.token_urlsafe(32)
        try:
            root = project_root(folder)
            if root == root.parent:
                raise ProjectError("A volume is not a project")
            candidate = self._snapshot(root, session)
            if uid is not None and library.identity(root) != uid:
                raise ProjectError(library.MOVED)
        except (ProjectError, OSError, ValueError, RuntimeError):
            raise ProjectError(
                "선택한 폴더를 진단할 수 없습니다. 드라이브나 링크가 아닌 프로젝트 폴더를 "
                "선택하고 읽기 권한과 .llm-dev.json 설정을 확인하세요."
            ) from None
        # Publish only a complete report. A cancelled or invalid selection leaves
        # the previous project, its credentials and edit revisions untouched.
        with self.lock:
            self.root = root
            self.ai.session = session
            self.edit_key = secrets.token_urlsafe(32) if self.edit else None
            self.workspace_key = secrets.token_urlsafe(32)
            self.cached = candidate
            self._remember(root, candidate)
            self.expires = time.monotonic() + 0.75
        return True

    def report(self) -> dict:
        with self.lock:
            if self.root is None:
                report: dict = {"version": __version__, "project": None, "edit_key": None}
            else:
                if self.cached is None or time.monotonic() >= self.expires:
                    self.cached = self._snapshot(self.root, self.ai.session if self.ai else None)
                    self.expires = time.monotonic() + 0.75
                report = {**self.cached, "edit_key": self.edit_key}
            if self.token:
                report.pop("ai", None)
            elif self.workspace_key:
                if self.root and not self.recorded:
                    self._remember(self.root, report)
                report["workspace"] = {
                    **library.workspace(self.root),
                    "session": self.workspace_key,
                    "launcher": self.launcher,
                    "editable": self.edit,
                    "folder": redact(self.root.name) if self.root else None,
                }
                if self.history_error:
                    report["workspace"]["storage_error"] = library.UNAVAILABLE
            return report


class Handler(BaseHTTPRequestHandler):
    server_version = "llm-dev"
    sys_version = ""
    timeout = 8
    server: Dashboard
    unread_post = False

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
        # An immediate close with a pending body can reset the connection on Windows,
        # losing the 4xx response. Discard at most one bounded read, never parse it.
        if self.unread_post and "Transfer-Encoding" not in self.headers:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if 0 < length <= MAX_BODY + 1:
                    self.connection.settimeout(0.25)
                    self.rfile.read1(length)
            except (ValueError, OSError):
                pass

    def _allowed(self, path: str) -> bool:
        host = self.headers.get("Host", "").lower()
        if len(self.headers.get_all("Host", [])) != 1 or (
            not self.server.token and host not in self.server.hosts
        ):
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
                if key and data["project"] is None:
                    return self._error(409, "먼저 프로젝트 폴더를 선택하세요.")
                return self._json(200, data[key] if key else data)
            if url.path == "/api/doc":
                query = parse_qs(url.query, max_num_fields=2)
                requested = (query.get("path") or query.get("name") or [""])[0]
                with self.server.lock:
                    if self.server.root is None:
                        return self._error(409, "먼저 프로젝트 폴더를 선택하세요.")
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
        self.unread_post = True
        if not self._allowed(self.path):
            return
        expected = self.server.post_key(self.path)
        if not expected:
            return self._error(403, "로컬 대시보드에서만 허용되는 작업입니다.")
        origin = self.headers.get("Origin")
        provided = self.headers.get("X-LLM-Dev", "").encode()
        if (
            origin != "http://" + self.headers.get("Host", "")
            or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
            or len(self.headers.get_all("Origin", [])) != 1
            or len(self.headers.get_all("X-LLM-Dev", [])) != 1
            or not secrets.compare_digest(provided, expected.encode())
        ):
            return self._error(403, "세션을 확인하세요. 새로고침이 필요합니다.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (
                not 1
                <= length
                <= (
                    MAX_BODY
                    if self.path
                    in (
                        "/api/ai",
                        PROFILE,
                        "/api/history/delete",
                        "/api/history/remove-comparison",
                        "/api/history/save-question",
                    )
                    else 1024
                )
                or len(self.headers.get_all("Content-Length", [])) != 1
                or self.headers.get_content_type() != "application/json"
                or "Transfer-Encoding" in self.headers
            ):
                return self._error(400, "요청 본문 형식을 확인하세요.")
            self.unread_post = False
            body = self.rfile.read(length)
            if len(body) != length:
                return self._error(400, "요청 본문이 잘렸습니다.")
            data = parse_object(decode(body, "request"), "request")
            with self.server.reserve(self.path):
                # A different tab may have switched roots while this body arrived.
                if expected != self.server.post_key(self.path):
                    return self._error(403, "프로젝트가 변경됐습니다. 새로고침하세요.")
                return self._post(data)
        except Conflict as exc:
            if self.path != "/api/task":
                return self._error(409, str(exc))
            return self._error(409, "다른 곳에서 문서가 변경됐습니다. 새로고침 후 다시 선택하세요.")
        except (ConnectionError, TimeoutError):
            return
        except ProjectError as exc:
            detail = (
                self.path in AI_PATHS
                or self.path in HISTORY_PATHS
                or self.path in (SELECT, OPEN, FORGET, PROFILE)
            )
            return self._error(400, str(exc) if detail else "요청 또는 문서를 확인하세요.")
        except (ValueError, OSError):
            return self._error(400, "요청 또는 문서를 확인하세요.")

    def _post(self, data: dict):
        if self.path in (OPEN, FORGET):
            keys = {"id"} if self.path == OPEN else {"id", "revision"}
            if set(data) != keys or not all(isinstance(v, str) for v in data.values()):
                return self._error(400, "최근 목록에서 프로젝트를 선택하세요.")
            if self.path == OPEN:
                return self._json(200, {"changed": self.server.select_project(data["id"])})
            library.forget(data["id"], data["revision"])
            return self._json(200, {"removed": True})

        if self.path in (SELECT, PING, QUIT):
            if data:
                return self._error(400, "경로 등 추가 정보를 보낼 수 없습니다.")
            if self.path == SELECT:
                return self._json(200, {"changed": self.server.select_project()})
            self.server.touch()
            if self.path == QUIT:
                self.server.stopping = True
                try:
                    self._json(200, {"closed": True})
                finally:
                    self.server.shutdown()
                return
            return self._json(200, {"ok": True})

        root = self.server.root
        assert root is not None
        if self.path in HISTORY_PATHS:
            return self._json(200, self.server.run_history(root, self.path.rsplit("/", 1)[1], data))
        if self.path == PROFILE:
            profile = library.connection(root, data, self.server.report())
            self.server.history_error = False
            return self._json(200, {"profile": profile})
        if self.path in AI_PATHS and self.server.ai:
            if (
                self.path == "/api/ai"
                and self.server.workspace_key
                and "saved_key" in data
                and data.get("op") != "compare"
            ):
                data = library.authorize(root, data)
            result = self.server.ai.handle(
                root, self.path, data, editable=bool(self.server.edit_key)
            )
            if result.get("saved"):
                with self.server.lock:
                    self.server.cached = None
            return self._json(200, result)
        if (
            set(data) != {"id", "done", "revision"}
            or type(data["done"]) is not bool
            or not isinstance(data["revision"], str)
            or not isinstance(data["id"], str)
        ):
            return self._error(400, "작업 ID, 상태와 문서 버전을 확인하세요.")
        with self.server.lock:
            self.server.cached = None
            set_task(root, data["id"], data["done"], data["revision"])
        return self._json(200, self.server.report())


def serve(
    root: Path | None,
    *,
    host: str = "127.0.0.1",
    port: int = 8899,
    edit: bool = False,
    auto_open: bool = False,
    demo: bool = False,
    ca_file: str | None = None,
    stop_on_eof: bool = False,
):
    with Dashboard(root, host, port, edit, demo, ca_file=ca_file) as server:
        server.report()
        local = "127.0.0.1" if host in ("localhost", "0.0.0.0") else host
        url = f"http://{local}:{server.server_port}/"
        mode = "체크박스 수정 · AI 결과 저장 가능" if edit else "읽기 전용"
        if server.ai:
            mode = "로컬 AI 실행 · " + mode
        print(f"llm-dev  ·  {mode}  ·  {url}  ·  Ctrl+C로 종료", flush=True)
        if server.token:
            print(f"외부 바인딩 {host}  ·  HTTP 연결입니다. 신뢰할 수 있는 경로에서만 열어 주세요.")
        if auto_open:
            if server.launcher and not stop_on_eof:
                server.idle_until = time.monotonic() + IDLE_SECONDS
            threading.Thread(target=open_dashboard, args=(url,), daemon=True).start()
        if stop_on_eof:

            def watch_input():
                try:
                    while os.read(sys.stdin.fileno(), 4096):
                        pass
                except (OSError, ValueError):
                    pass
                server.shutdown()

            threading.Thread(target=watch_input, daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n대시보드를 종료했습니다.")
