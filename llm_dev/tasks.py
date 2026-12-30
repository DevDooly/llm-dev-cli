"""Read checklist evidence from Markdown and update only the chosen marker."""

from __future__ import annotations

import codecs
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from .files import Conflict, ProjectError, atomic_write, decode, digest, inside, is_link, read_bytes
from .inspection import redact
from .project import DOCS, GUIDES, PHASES

DOCUMENT_DIRS = (DOCS, "llm-development", "docs", "")
MAX_DOCUMENTS = 256
MAX_TOTAL = 16 * 1024 * 1024
TASK = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\[([ xX])\][ \t]+(\S[^\r\n]*?)\s*$")
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
PHASE = re.compile(r"(?:\b(?:day|phase)\s*[-·:]?\s*([0-5])(?!\d)|(?<!\d)([0-5])\s*단계)", re.I)
LEGACY = {g.filename: g.phase for g in GUIDES.values()}
GUIDE_ORDER = {name: i for i, name in enumerate(["README.md", *LEGACY])}


def public_path(path: str) -> str:
    """Provide a stable document key if the filename contains credential-like text."""
    if redact(path) == path:
        return path
    return f"redacted-{digest(path.encode())[:12]}.md"


@dataclass(frozen=True)
class Task:
    id: str
    path: str
    line: int
    phase: int | None
    label: str
    done: bool

    def summary(self) -> dict:
        return {**asdict(self), "path": public_path(self.path), "label": redact(self.label)}


@dataclass
class Document:
    path: str
    title: str
    revision: str
    tasks: list[Task]
    content: str

    def summary(self) -> dict:
        return {
            "path": public_path(self.path),
            "title": redact(self.title),
            "revision": self.revision,
            **progress(self.tasks),
        }


def progress(items: list[Task]) -> dict:
    done = sum(t.done for t in items)
    total = len(items)
    return {
        "done": done,
        "total": total,
        "remaining": total - done,
        "percent": 100 * done // total if total else None,
    }


def plain(text: str) -> str:
    text = re.sub(r"\[([^\]\n]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"\*\*|`|~~", "", text).strip()


def parse_document(path: str, raw: bytes) -> Document:
    content = decode(raw, path)
    filename = Path(path).name
    title = None
    tasks = []
    headings: dict[int, int] = {}
    occurrences: dict[tuple, int] = {}
    fence = ""
    comment = False
    for line_no, line in enumerate(content.splitlines(), 1):
        if fence:
            marker = line.strip()
            if len(marker) >= len(fence) and not marker.strip(fence[0]):
                fence = ""
            continue
        if comment or line.lstrip().startswith("<!--"):
            comment = "-->" not in line
            continue
        opener = FENCE.match(line)
        if opener:
            fence = opener[1]
            continue
        heading = HEADING.match(line)
        if heading:
            level = len(heading[1])
            if title is None and level == 1:
                title = plain(heading[2])
            headings = {n: p for n, p in headings.items() if n < level}
            phase_match = PHASE.search(heading[2])
            if phase_match:
                headings[level] = int(phase_match[1] or phase_match[2])
            continue
        match = TASK.match(line)
        if match:
            phase = headings[max(headings)] if headings else LEGACY.get(filename)
            label = plain(match[2])
            key = (phase, match[2])
            occurrences[key] = occurrences.get(key, 0) + 1
            identity = f"{path}\0{phase}\0{match[2]}\0{occurrences[key]}"
            tasks.append(
                Task(digest(identity.encode())[:10], path, line_no, phase, label, match[1] != " ")
            )
    return Document(path, title or Path(path).stem, digest(raw), tasks, content)


@dataclass
class Checklist:
    documents: list[Document]
    notices: list[str]

    def summary(self, phase: int | None = None) -> dict:
        tasks = [
            t for doc in self.documents for t in doc.tasks if phase is None or t.phase == phase
        ]
        phases = []
        for index, name in enumerate((*PHASES, "기타")):
            key = index if index < len(PHASES) else None
            group = [t for t in tasks if t.phase == key]
            if (phase is not None and phase != key) or (not group and key is None):
                continue
            phases.append({"id": key, "name": name, **progress(group)})
        files = []
        for doc in self.documents:
            if phase is None:
                files.append(doc.summary())
            else:
                selected = [t for t in doc.tasks if t.phase == phase]
                if selected:
                    files.append({**doc.summary(), **progress(selected)})
        tasks.sort(key=lambda t: t.phase if t.phase is not None else 6)
        return {
            **progress(tasks),
            "phases": phases,
            "files": files,
            "tasks": [t.summary() for t in tasks],
            "notices": [redact(notice) for notice in self.notices],
        }

    def document(self, relative: str) -> Document:
        for doc in self.documents:
            if doc.path == relative:
                return doc
        raise ProjectError("목록에 없는 문서입니다.")


def collect(root: Path) -> Checklist:
    documents: list[Document] = []
    notices: list[str] = []
    total_size = 0
    for folder in DOCUMENT_DIRS:
        try:
            directory = inside(root, folder) if folder else root
            if not directory.is_dir():
                continue
            paths = sorted(
                (p for p in directory.iterdir() if p.suffix.lower() == ".md"),
                key=lambda p: (
                    GUIDE_ORDER.get(p.name, len(GUIDE_ORDER)),
                    p.name.casefold(),
                    p.name,
                ),
            )
        except (ProjectError, OSError):
            notices.append(f"경로를 확인할 수 없습니다. {folder or '.'}")
            continue
        for path in paths:
            relative = path.relative_to(root).as_posix()
            if len(documents) >= MAX_DOCUMENTS:
                notices.append(f"문서가 {MAX_DOCUMENTS}개를 초과해 집계를 중단했습니다.")
                return Checklist(documents, notices)
            try:
                if is_link(path) or not path.is_file():
                    continue
                raw = read_bytes(path)
                total_size += len(raw)
                if total_size > MAX_TOTAL:
                    notices.append("문서 용량이 16 MiB를 초과해 집계를 중단했습니다.")
                    return Checklist(documents, notices)
                documents.append(parse_document(relative, raw))
            except (ProjectError, OSError):
                notices.append(f"문서를 읽지 못했습니다. {relative}")
    return Checklist(documents, notices)


def set_task(root: Path, task_id: str, done: bool, revision: str | None = None) -> dict:
    matches = [(doc, t) for doc in collect(root).documents for t in doc.tasks if t.id == task_id]
    if len(matches) != 1:
        raise Conflict("작업을 식별할 수 없습니다. status에서 최신 ID를 확인하세요.")
    doc, task = matches[0]
    if revision is not None and doc.revision != revision:
        raise Conflict("문서가 변경됐습니다. 새로고침 후 다시 선택하세요.")
    path = inside(root, doc.path)
    raw = read_bytes(path)
    if digest(raw) != doc.revision:
        raise Conflict("문서가 변경됐습니다. 다시 확인하세요.")
    if task.done != done:
        lines = doc.content.splitlines(keepends=True)
        line = lines[task.line - 1]
        match = TASK.match(line.rstrip("\r\n"))
        if not match:
            raise Conflict("체크박스 위치가 변경됐습니다.")
        pos = match.start(1)
        lines[task.line - 1] = line[:pos] + ("x" if done else " ") + line[pos + 1 :]
        encoding = "utf-8-sig" if raw.startswith(codecs.BOM_UTF8) else "utf-8"
        atomic_write(path, "".join(lines).encode(encoding), expected=raw)
    return {**task.summary(), "done": done, "changed": task.done != done}
