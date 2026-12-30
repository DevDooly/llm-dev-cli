"""Bounded reads and local writes shared by the CLI and the dashboard."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from importlib import resources
from pathlib import Path
from typing import Any

MAX_BYTES = 2 * 1024 * 1024


class ProjectError(Exception):
    """A recoverable problem with project data, arguments or permissions."""


class Conflict(ProjectError):
    """A file changed between preview and write."""


def resource(path: str) -> str:
    item = resources.files("llm_dev")
    for part in path.split("/"):
        item = item.joinpath(part)
    return item.read_text(encoding="utf-8").replace("\r\n", "\n")


def is_link(path: Path) -> bool:
    """Do not traverse symlinks or Windows junctions, including dangling links."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def project_root(directory: str | Path, *, create: bool = False) -> Path:
    root = Path(os.path.abspath(Path(directory).expanduser()))
    if is_link(root):
        raise ProjectError("프로젝트 루트에 링크를 사용할 수 없습니다. 실제 경로를 지정하세요.")
    if not root.is_dir() and (root.exists() or not create):
        raise ProjectError(f"프로젝트 디렉터리를 찾을 수 없습니다. {root}")
    return root.resolve()


def inside(root: Path, relative: str) -> Path:
    """Resolve only normalized, project-relative file names supplied by our code."""
    parts = relative.split("/")
    if any(part in ("", ".", "..") or "\\" in part or ":" in part for part in parts):
        raise ProjectError("잘못된 프로젝트 상대 경로입니다.")
    current = root
    for part in parts:
        current = current / part
        if is_link(current):
            raise ProjectError(f"링크를 따라갈 수 없습니다. {relative}")
        if current.exists() and current != root / relative and not current.is_dir():
            raise ProjectError(f"상위 경로가 디렉터리가 아닙니다. {relative}")
    return current


def read_bytes(path: Path, limit: int = MAX_BYTES) -> bytes:
    if is_link(path) or not path.is_file():
        raise ProjectError(f"일반 파일이 필요합니다. {path.name}")
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ProjectError(f"파일 크기 제한({limit // 1024} KiB)을 초과했습니다. {path.name}")
    return raw


def decode(raw: bytes, label: str) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ProjectError(f"UTF-8로 읽을 수 없습니다. {label}") from None


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def as_json(value: Any, *, compact: bool = False) -> str:
    kwargs = {"separators": (",", ":")} if compact else {"indent": 2}
    return json.dumps(value, ensure_ascii=False, allow_nan=False, **kwargs)


def parse_object(text: str, label: str) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError
            result[key] = value
        return result

    def invalid(_):
        raise ValueError

    try:
        value = json.loads(text, object_pairs_hook=unique, parse_constant=invalid)
        if not isinstance(value, dict):
            raise ValueError
        # Reject lone UTF-16 surrogates before printing or embedding user data.
        as_json(value, compact=True).encode("utf-8")
        return value
    except (ValueError, RecursionError):
        raise ProjectError(
            f"{label}에서 유효한 JSON 객체가 필요합니다. 중복 키도 확인하세요."
        ) from None


def atomic_write(path: Path, data: bytes, *, expected: bytes | None = None) -> None:
    """Publish a complete file, comparing the previously read bytes before replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if is_link(path):
        raise ProjectError(f"링크에 쓸 수 없습니다. {path.name}")
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".llm-dev-", delete=False) as tmp:
        temporary = Path(tmp.name)
        try:
            tmp.write(data)
        except BaseException:
            tmp.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        if expected is None:
            # Windows rename fails if the destination exists, also on non-NTFS volumes.
            try:
                if os.name == "nt":
                    os.rename(temporary, path)
                else:
                    os.link(temporary, path)
            except FileExistsError:
                raise Conflict(f"이미 있는 파일입니다. {path.name}") from None
        else:
            if not path.is_file() or read_bytes(path, max(len(expected), MAX_BYTES)) != expected:
                raise Conflict(f"파일이 변경됐습니다. 다시 확인하세요. {path.name}")
            os.chmod(temporary, stat.S_IMODE(path.stat().st_mode) & 0o777)
            os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
