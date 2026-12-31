"""Private, per-user project history and optional dashboard connection settings."""

from __future__ import annotations

import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import closing, contextmanager, nullcontext, suppress
from datetime import datetime, timezone
from pathlib import Path

from . import history, vault
from .files import Conflict, ProjectError, as_json, digest, is_link, parse_object, project_root
from .providers import Client, sanitize, validate_key

LIMIT = 10
CASE_LIMIT = 50
CASES_CHANGED = "저장한 질문이 다른 화면에서 변경됐습니다. 목록을 다시 불러오세요."
UNAVAILABLE = "최근 프로젝트, 연결 설정 또는 실행 이력을 읽거나 저장할 수 없습니다. 사용자 폴더 권한을 확인하세요."
STALE = "저장된 연결이 바뀌었습니다. 새로고침한 뒤 다시 시도하세요."
MOVED = "이전 폴더를 찾을 수 없거나 폴더가 바뀌었습니다. 폴더 선택으로 다시 열어 주세요."
WRONG_TARGET = (
    "저장한 키는 같은 프로젝트의 동일한 제공자, 서버 주소와 인증 헤더에만 쓸 수 있습니다."
)
FIELDS = {"provider", "model", "auth", "base_url", "timeout"}
# Only one writer can commit to the user database. Queue our own threads before
# opening a connection so their wait does not consume SQLite's inter-process timeout.
_writer = threading.Lock()


def _directory() -> Path:
    override = os.getenv("LLM_DEV_STATE_DIR")
    if override:
        path = Path(override)
        if not path.is_absolute():
            raise ProjectError(UNAVAILABLE)
        return path
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_STATE_HOME", ""))
        if not base.is_absolute():
            base = Path.home() / ".local" / "state"
    return base / "llm-dev"


@contextmanager
def _database(*, write: bool = False) -> Iterator[sqlite3.Connection]:
    try:
        parent = _directory()
        db = parent / "projects.sqlite3"
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not parent.is_absolute() or is_link(parent) or is_link(db):
            raise ProjectError(UNAVAILABLE)
        if not db.exists():
            db.touch(mode=0o600)
        if not db.is_file():
            raise ProjectError(UNAVAILABLE)
        with (
            _writer if write else nullcontext(),
            closing(sqlite3.connect(db, timeout=5 if write else 2)) as con,
            con,
        ):
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA trusted_schema=OFF")
            con.execute("PRAGMA secure_delete=ON")
            con.execute(
                """CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, path TEXT NOT NULL, name TEXT NOT NULL,
                    checked INTEGER NOT NULL, files INTEGER NOT NULL,
                    errors INTEGER NOT NULL, warnings INTEGER NOT NULL,
                    settings TEXT NOT NULL DEFAULT '', revision TEXT NOT NULL DEFAULT '',
                    slot TEXT NOT NULL DEFAULT '')"""
            )
            history.initialize(con)
            # Keep v1.4 readers compatible. They only know two kinds of rows in runs.
            con.execute(
                """CREATE TABLE IF NOT EXISTS comparisons (
                    id TEXT PRIMARY KEY, project TEXT NOT NULL, summary TEXT NOT NULL)"""
            )
            con.execute("CREATE INDEX IF NOT EXISTS comparisons_project ON comparisons(project)")
            # Old readers prune comparisons too, without enabling foreign keys.
            # Keep the potentially large text out of every summary/list query.
            con.execute(
                """CREATE TABLE IF NOT EXISTS comparison_cases (
                    run_id TEXT PRIMARY KEY, contents TEXT NOT NULL)"""
            )
            con.execute(
                """CREATE TRIGGER IF NOT EXISTS drop_comparison_cases
                   AFTER DELETE ON comparisons BEGIN
                       DELETE FROM comparison_cases WHERE run_id=OLD.id;
                   END"""
            )
            con.execute(
                """CREATE TABLE IF NOT EXISTS case_sets (
                    project TEXT PRIMARY KEY, revision TEXT NOT NULL, contents TEXT NOT NULL)"""
            )
            if write:
                con.execute("BEGIN IMMEDIATE")
            yield con
    except (
        OSError,
        RuntimeError,
        sqlite3.Error,
        ValueError,
        TypeError,
        LookupError,
        OverflowError,
    ):
        raise ProjectError(UNAVAILABLE) from None


def identity(root: Path) -> str:
    """A new directory at the same path must not inherit an old credential."""
    try:
        if not root.is_absolute() or root.parent == root or is_link(root) or not root.is_dir():
            raise ProjectError(MOVED)
        info = root.stat()
        birth = getattr(info, "st_birthtime", info.st_ctime if os.name == "nt" else None)
        parts = [os.path.normcase(str(root)), info.st_dev, info.st_ino, birth]
        return digest(as_json(parts).encode())
    except (OSError, ValueError):
        raise ProjectError(MOVED) from None


def _record(con: sqlite3.Connection, root: Path, uid: str, name: str, diag: dict) -> None:
    counts = diag["counts"]
    con.execute(
        """INSERT INTO projects(id, path, name, checked, files, errors, warnings)
           VALUES(?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET path=excluded.path, name=excluded.name,
             checked=excluded.checked, files=excluded.files, errors=excluded.errors,
             warnings=excluded.warnings""",
        (
            uid,
            str(root),
            sanitize(name)[:160],
            time.time_ns(),
            diag["files"],
            counts["error"],
            counts["warning"],
        ),
    )
    # Keep projects with saved settings, questions or answers accessible for explicit removal.
    con.execute(
        """DELETE FROM projects WHERE settings='' AND id NOT IN (SELECT project FROM case_sets)
           AND id NOT IN (SELECT project FROM comparisons JOIN comparison_cases ON run_id=id)
           AND id NOT IN
           (SELECT id FROM projects ORDER BY checked DESC LIMIT ?)""",
        (LIMIT,),
    )


def record(
    root: Path,
    name: str,
    diag: dict | None,
    *,
    origin: str = "cli",
    review: dict | None = None,
    evaluation: history.Evaluation | None = None,
) -> dict[str, str]:
    """Commit a completed run as one unit. A storage problem cannot invalidate a result."""
    try:
        uid = identity(root)
        with _database(write=True) as con:
            if diag:
                _record(con, root, uid, name, diag)
            return history.append(con, uid, origin, diag, review, evaluation)
    except ProjectError:
        return {}


def record_comparison(
    root: Path, uid: str, summary: dict, details: dict | None = None
) -> str | None:
    """Save summary and optional masked batch snapshots in the same transaction."""
    try:
        if identity(root) != uid:
            return None
        key = secrets.token_hex(16)
        with _database(write=True) as con:
            con.execute(
                "INSERT INTO comparisons(id,project,summary) VALUES(?,?,?)",
                (key, uid, as_json(summary, compact=True)),
            )
            if details is not None:
                con.execute(
                    "INSERT INTO comparison_cases(run_id,contents) VALUES(?,?)",
                    (key, as_json(details, compact=True)),
                )
            con.execute(
                """DELETE FROM comparisons WHERE rowid IN (
                    SELECT rowid FROM comparisons WHERE project=? ORDER BY rowid DESC LIMIT -1 OFFSET ?
                )""",
                (uid, history.LIMIT),
            )
        return key
    except ProjectError:
        return None


def _questions(con: sqlite3.Connection, uid: str) -> dict:
    row = con.execute("SELECT * FROM case_sets WHERE project=?", (uid,)).fetchone()
    return {
        "limit": CASE_LIMIT,
        "revision": row["revision"] if row else "",
        "items": parse_object(row["contents"], "저장한 질문")["items"] if row else [],
    }


def _pair(data: dict) -> dict:
    if (
        not isinstance(data, dict)
        or set(data) != {"question", "reference"}
        or not all(isinstance(v, str) and v.strip() for v in data.values())
    ):
        raise ProjectError("테스트 질문과 모범 답변을 모두 입력하세요.")
    pair = {k: sanitize(v, multiline=True) for k, v in data.items()}
    if any(not v or v.count("[redacted]") > data[k].count("[redacted]") for k, v in pair.items()):
        raise ProjectError("질문과 모범 답변에서 인증 정보나 개인 정보를 제거해 주세요.")
    if sum(len(v.encode()) for v in pair.values()) > 12000:
        raise ProjectError("질문과 모범 답변 한 쌍은 12,000바이트까지 저장할 수 있습니다.")
    return pair


def questions(root: Path, action: str, data: dict, report: dict | None = None) -> dict:
    """Only explicit, local project requests can retrieve or change the saved text."""
    uid = identity(root)
    if data.get("project") != uid:
        raise Conflict(history.STALE)
    common = {"project", "revision", "id"}
    fields = {
        "questions": {"project"},
        "save-question": common | {"question", "reference"},
        "delete-question": common,
    }
    bulk = action == "save-question" and set(data) == {"project", "revision", "items"}
    if not bulk and fields.get(action) != set(data):
        raise ProjectError(history.BAD_REQUEST)
    with _database(write=action != "questions") as con:
        book = _questions(con, uid)
        if action == "questions":
            return book
        if book["revision"] != data["revision"]:
            raise Conflict(CASES_CHANGED)
        items = book["items"]
        key = "" if bulk else data["id"]
        index = next((i for i, item in enumerate(items) if item["id"] == key), None)
        if index is None and (key != "" or action == "delete-question"):
            raise Conflict(CASES_CHANGED)
        if action == "save-question":
            incoming = data["items"] if bulk else [{k: data[k] for k in ("question", "reference")}]
            if not isinstance(incoming, list) or not incoming:
                raise ProjectError("저장할 질문이 없습니다.")
            if index is not None:
                items[index] = {"id": key, **_pair(incoming[0])}
            else:
                if len(items) + len(incoming) > CASE_LIMIT:
                    raise ProjectError(
                        f"질문은 프로젝트마다 {CASE_LIMIT}개까지 저장할 수 있습니다."
                    )
                for n, pair in enumerate(incoming, 1):
                    try:
                        items.append({"id": secrets.token_hex(16), **_pair(pair)})
                    except ProjectError as exc:
                        if bulk:
                            raise ProjectError(f"{n}행에서 오류가 발생했습니다. {exc}") from None
                        raise
            if not _row(con, uid) and report:
                _record(con, root, uid, report["project"]["name"], report["diagnostics"])
        elif index is not None:
            items.pop(index)
        if items:
            book["revision"] = secrets.token_hex(16)
            con.execute(
                "INSERT OR REPLACE INTO case_sets(project,revision,contents) VALUES(?,?,?)",
                (uid, book["revision"], as_json({"items": items}, compact=True)),
            )
        else:
            con.execute("DELETE FROM case_sets WHERE project=?", (uid,))
            book["revision"] = ""
        return book


def selected_questions(root: Path, data: dict) -> list[dict]:
    book = questions(root, "questions", {"project": data.get("project")})
    ids = data.get("case_ids")
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= CASE_LIMIT
        or not all(isinstance(k, str) for k in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ProjectError("실행할 테스트 질문을 선택하세요.")
    options = {item["id"]: item for item in book["items"]}
    if data.get("revision") != book["revision"] or not set(ids) <= options.keys():
        raise Conflict(CASES_CHANGED)
    return [options[key] for key in ids]


def runs(root: Path, action: str, data: dict) -> dict:
    uid = identity(root)
    if data.get("project") != uid:
        raise Conflict(history.STALE)
    with _database(write=action in ("delete", "remove-comparison")) as con:
        if action == "comparison-detail" and set(data) == {"project", "id"}:
            history.validate_ids([data["id"]])
            record = con.execute(
                """SELECT d.contents FROM comparisons c
                   LEFT JOIN comparison_cases d ON d.run_id=c.id
                   WHERE c.project=? AND c.id=?""",
                (uid, data["id"]),
            ).fetchone()
            if record is None:
                raise Conflict(history.STALE)
            if record["contents"] is None:
                return {"cases": []}
            return parse_object(record["contents"], "일괄 비교 상세")
        if action == "comparisons" and set(data) == {"project"}:
            rows = con.execute(
                "SELECT id,summary FROM comparisons WHERE project=? ORDER BY rowid DESC LIMIT ?",
                (uid, history.LIMIT),
            )
            return {
                "limit": history.LIMIT,
                "items": [
                    {**parse_object(row["summary"], "모델 비교 이력"), "id": row["id"]}
                    for row in rows
                ],
            }
        if action == "remove-comparison" and set(data) == {"project", "ids"}:
            history.validate_ids(data["ids"])
            for key in data["ids"]:
                if (
                    con.execute(
                        "DELETE FROM comparisons WHERE project=? AND id=?", (uid, key)
                    ).rowcount
                    != 1
                ):
                    raise Conflict(history.STALE)
            return {"removed": True}
        if action == "list" and set(data) == {"project"}:
            index = history.listing(con, uid)
            if index["evaluation"] and (baseline := history.baseline(root, uid)):
                index["baseline"] = baseline
            return index
        if action == "compare" and set(data) == {"project", "current", "previous"}:
            # Both snapshots must come from the same transaction even during pruning.
            con.execute("BEGIN")
            return history.compare(con, root, uid, data["current"], data["previous"])
        if action == "delete" and set(data) == {"project", "kind", "ids"}:
            history.delete(con, uid, data["kind"], data["ids"])
            return history.listing(con, uid)
    raise ProjectError(history.BAD_REQUEST)


def _config(data: dict, *, listing: bool = False) -> dict:
    if (
        any(
            not isinstance(data[k], str) or len(data[k]) > 1024
            for k in (FIELDS - {"timeout"}) & data.keys()
        )
        or type(data.get("timeout", 60)) is not int
    ):
        raise ProjectError("저장할 연결 설정을 확인하세요.")
    provider = data.get("provider", "")
    base = data.get("base_url")
    if base is not None and sanitize(base) != base:
        raise ProjectError("API 기본 주소에 인증 정보나 개인 정보를 포함할 수 없습니다.")
    if not listing and not data.get("model") and provider != "ollama":
        raise ProjectError("저장할 모델 ID를 입력하세요.")
    client = Client.configured(
        provider,
        data.get("model"),
        base,
        data.get("timeout", 60),
        data.get("auth", "bearer"),
        listing=listing,
    )
    result = {"provider": provider, "model": client.model, "timeout": client.timeout}
    if provider in ("ollama", "compatible"):
        result["base_url"] = (base or "http://127.0.0.1:11434").rstrip("/")
    if provider == "compatible":
        result["auth"] = client.auth
    return result


def _destination(config: dict) -> tuple:
    return config["provider"], config.get("base_url"), config.get("auth")


def _account(uid: str, config: dict, slot: str) -> str:
    # Bind the credential to the project and destination independently of the DB row.
    if not re.fullmatch(r"[0-9a-f]{32}", slot):
        raise ProjectError(UNAVAILABLE)
    return digest(as_json([uid, _destination(config), slot]).encode())


def _settings(row: sqlite3.Row) -> dict:
    data = parse_object(row["settings"], "연결 설정")
    if data.keys() - FIELDS:
        raise ProjectError(UNAVAILABLE)
    return _config(data)


def _profile(row: sqlite3.Row) -> dict:
    return {**_settings(row), "has_key": bool(row["slot"]), "revision": row["revision"]}


def workspace(root: Path | None) -> dict:
    """No credential access, filesystem walks or model requests during page refresh."""
    state: dict = {"recent": [], "profile": None, "current_id": None, "storage_error": ""}
    try:
        current = identity(root) if root else None
        state["current_id"] = current
        with _database() as con:
            if current:
                ids = [
                    r["id"]
                    for r in con.execute(
                        "SELECT id FROM runs WHERE project=? ORDER BY rowid DESC", (current,)
                    )
                ]
                state["history_revision"] = digest("".join(ids).encode())
            rows = con.execute("SELECT * FROM projects ORDER BY checked DESC").fetchall()
            paths = [Path(row["path"]) for row in rows]
            names = Counter(path.name for path in paths)
            labels = []
            for path in paths:
                label = sanitize(path.name)
                if names[path.name] > 1 and path.parent.name:
                    parent = "~" if path.parent == Path.home() else sanitize(path.parent.name)
                    label = f"{parent}/{label}"
                labels.append(label)
            counts = Counter(labels)
            for row, folder in zip(rows, labels, strict=True):
                if counts[folder] > 1:
                    folder += " · " + row["id"][:6]
                stamp = datetime.fromtimestamp(row["checked"] / 1e9, timezone.utc)
                state["recent"].append(
                    {
                        "id": row["id"],
                        "name": row["name"],
                        "folder": folder,
                        "checked": stamp.isoformat(timespec="seconds"),
                        "files": row["files"],
                        "errors": row["errors"],
                        "warnings": row["warnings"],
                        "revision": row["revision"],
                    }
                )
                if row["id"] == current and row["settings"]:
                    state["profile"] = _profile(row)
    except ProjectError:
        state["storage_error"] = UNAVAILABLE
    return state


def _row(con: sqlite3.Connection, uid: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM projects WHERE id=?", (uid,)).fetchone()


def lookup(uid: str) -> Path:
    with _database() as con:
        row = _row(con, uid)
        if row:
            try:
                path = Path(row["path"])
                if path.is_absolute():
                    root = project_root(path)
                    if identity(root) == uid:
                        return root
            except (ProjectError, OSError, RuntimeError, ValueError):
                pass
    raise ProjectError(MOVED)


def _check_revision(row: sqlite3.Row | None, revision: str) -> None:
    if (row["revision"] if row else "") != revision:
        raise Conflict(STALE)


def _drop_key(row: sqlite3.Row) -> None:
    if row["slot"]:
        vault.delete(_account(row["id"], _settings(row), row["slot"]))


def forget(uid: str, revision: str) -> None:
    """Remove even an unavailable project, without needing to traverse its path."""
    with _database(write=True) as con:
        row = _row(con, uid)
        if row is None:
            raise Conflict(STALE)
        _check_revision(row, revision)
        con.execute("DELETE FROM projects WHERE id=?", (uid,))
        con.execute("DELETE FROM runs WHERE project=?", (uid,))
        con.execute("DELETE FROM comparisons WHERE project=?", (uid,))
        con.execute("DELETE FROM case_sets WHERE project=?", (uid,))
        _drop_key(row)


def _saved(row: sqlite3.Row | None, revision: str, config: dict) -> str:
    if not revision or not row or revision != row["revision"] or not row["slot"]:
        raise Conflict(STALE)
    if _destination(config) != _destination(_settings(row)):
        raise ProjectError(WRONG_TARGET)
    return row["slot"]


def authorize(root: Path, data: dict) -> dict:
    """Resolve an explicit saved-key request only for its original destination."""
    request = data.copy()
    revision = request.pop("saved_key")
    if not isinstance(revision, str) or "key" in request:
        raise ProjectError(WRONG_TARGET)
    config = _config(request, listing=request.get("op") == "models")
    uid = identity(root)
    with _database() as con:
        slot = _saved(_row(con, uid), revision, config)
    request["key"] = vault.read(_account(uid, config, slot))
    return request


def connection(root: Path, data: dict, report: dict) -> dict | None:
    """Change one project profile without making an inference or a discovery request."""
    uid = identity(root)
    if uid != data.get("id"):
        raise Conflict(STALE)
    common = {"action", "id", "revision"}
    if data.get("action") == "delete" and set(data) == common:
        with _database(write=True) as con:
            row = _row(con, uid)
            _check_revision(row, data["revision"])
            if not row or not row["revision"]:
                raise Conflict(STALE)
            con.execute("UPDATE projects SET settings='', revision='', slot='' WHERE id=?", (uid,))
            _drop_key(row)
        return None

    if (
        data.get("action") != "save"
        or not common <= data.keys()
        or data.keys() - common - FIELDS - {"key", "saved_key"}
        or not isinstance(data.get("key", ""), str)
        or ("key" in data and "saved_key" in data)
    ):
        raise ProjectError("저장할 연결 설정을 확인하세요.")
    config = _config(data)
    key = data.get("key", "")
    if key:
        validate_key(key)
        if config["provider"] == "ollama" or any(
            key in config.get(name, "") for name in ("model", "base_url")
        ):
            raise ProjectError("API 키와 모델 ID, 서버 주소를 확인하세요.")
    new_account = ""
    try:
        with _database(write=True) as con:
            row = _row(con, uid)
            _check_revision(row, data["revision"])
            if not row:
                _record(con, root, uid, report["project"]["name"], report["diagnostics"])
            slot = ""
            if "saved_key" in data:
                slot = _saved(row, data["saved_key"], config)
            elif key:
                slot = secrets.token_hex(16)
            revision = secrets.token_hex(16)
            con.execute(
                "UPDATE projects SET settings=?, revision=?, slot=? WHERE id=?",
                (as_json(config, compact=True), revision, slot, uid),
            )
            if key:
                account = _account(uid, config, slot)
                vault.write(account, key)
                new_account = account
            if row and row["slot"] != slot:
                _drop_key(row)
    except ProjectError:
        if new_account:
            with suppress(ProjectError):
                vault.delete(new_account)
        raise
    return {**config, "revision": revision, "has_key": bool(slot)}
