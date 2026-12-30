"""Build a complete plan before creating directories or changing any files."""

from __future__ import annotations

import re
import textwrap
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .files import Conflict, ProjectError, atomic_write, digest, inside, read_bytes, resource
from .project import CONFIG, DOCS, GUIDES, Settings, load_settings

LOCAL = ".llm-dev"
PROTECTED = {".gitignore", "README.md"}

STACK_FILES = {
    "fastapi": {
        "api.py": "app/main.py",
        "service.py": "app/service.py",
        "test_service.py": "tests/test_service.py",
        "requirements.txt": "requirements.txt",
    },
    "spring": {
        "pom.xml": "pom.xml",
        "Application.java": "src/main/java/dev/llm/starter/Application.java",
        "AnswerService.java": "src/main/java/dev/llm/starter/AnswerService.java",
        "ApplicationTests.java": "src/test/java/dev/llm/starter/ApplicationTests.java",
        "application.properties": "src/main/resources/application.properties",
    },
    "none": {},
}


def infrastructure(settings: Settings) -> dict[str, str]:
    if settings.docker_mode == "none":
        return {}
    files = {}
    local = settings.docker_mode == "local_efk"
    slug = re.sub("[^a-z0-9_-]+", "-", settings.name.lower()).strip("-_")[:48]
    if not slug or not settings.name.isascii():
        slug = (slug + "-" if slug else "") + digest(settings.name.encode())[:10]
    parts = [f"name: 'llm-{slug}'", "services:"]
    volumes = ["redis_data", "qdrant_data", "ollama_models"]
    if local:
        volumes.append("es_data")
        parts.append(textwrap.indent(resource("templates/docker/elastic.yml").rstrip(), "  "))
    if local or settings.docker_mode == "remote_es":
        forwarder = resource("templates/docker/forwarder.yml").rstrip()
        if local:
            forwarder += "\n  depends_on: [elasticsearch]"
        parts.append(textwrap.indent(forwarder, "  "))
        files["logging/fluent-bit.conf"] = (
            resource("templates/docker/fluent-bit.conf")
            .replace("@HOST@", settings.es_host)
            .replace("@PORT@", str(settings.es_port))
            .replace("@TLS@", "Off" if local else "On")
        )
    parts.append(textwrap.indent(resource("templates/docker/vector.yml").rstrip(), "  "))
    parts.append("volumes:\n" + "\n".join(f"  {name}:" for name in volumes))
    files["docker-compose.llm-dev.yml"] = "\n".join(parts) + "\n"
    return files


def render(settings: Settings) -> dict[str, bytes]:
    def template(name: str) -> str:
        return resource("templates/" + name).replace("@PROJECT@", settings.name)

    index = [f"# {settings.name} 개발 가이드", ""]
    for key in settings.docs:
        guide = GUIDES[key]
        index.append(f"- [Day {guide.phase} · {guide.title}](./{guide.filename})")
    index += [
        "",
        "각 문서의 체크박스는 팀의 검토 기록입니다. `llm-dev status`로 다음 작업을 찾고 "
        "`llm-dev task 작업ID --done`으로 해당 항목을 완료할 수 있습니다.",
    ]
    files = {
        "README.md": template("common/readme.md").replace(
            "@START@", template(f"{settings.stack}/start.md").strip()
        ),
        ".gitignore": template("common/gitignore.txt"),
        f"{DOCS}/README.md": "\n".join(index) + "\n",
        "evals/cases.jsonl": template("common/cases.jsonl"),
        "evals/sample.jsonl": template("common/sample.jsonl"),
        "prompts/answer.md": template("common/prompt.md"),
    }
    for key in settings.docs:
        filename = GUIDES[key].filename
        files[f"{DOCS}/{filename}"] = template(f"guides/{filename}")
    if settings.rules:
        files["AGENTS.md"] = files[".cursorrules"] = template("common/rules.md")
    for source, target in STACK_FILES[settings.stack].items():
        files[target] = template(f"{settings.stack}/{source}.tpl")
    if settings.stack != "none":
        files[".env.example"] = template("common/env.txt")
    if settings.stack == "fastapi":
        files["app/__init__.py"] = ""
    files.update(infrastructure(settings))
    # The config is published last, only after all the inputs it describes.
    files[CONFIG] = settings.render()
    return {name: content.encode("utf-8") for name, content in files.items()}


@dataclass(frozen=True)
class Change:
    path: str
    action: str
    content: bytes
    before: bytes | None


@dataclass
class Plan:
    root: Path
    settings: Settings
    changes: list[Change]
    backup: str | None = None

    def summary(self, dry_run: bool) -> dict:
        actions = [c.action for c in self.changes]
        return {
            "name": self.settings.name,
            "stack": self.settings.stack,
            "preset": self.settings.preset,
            "docker_mode": self.settings.docker_mode,
            "dry_run": dry_run,
            "counts": {a: actions.count(a) for a in ("create", "update", "keep", "same")},
            "backup": self.backup,
            "files": [{"path": c.path, "action": c.action} for c in self.changes],
        }

    def apply(self) -> None:
        if any(c.path == CONFIG and c.action == "keep" for c in self.changes):
            raise Conflict(
                f"선택한 옵션이 {CONFIG}와 다릅니다. 설정을 직접 수정하거나 --dry-run --force로 변경을 확인하세요."
            )
        updates = [c for c in self.changes if c.action == "update"]
        if updates:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            self.backup = f"{LOCAL}/backups/{stamp}-{uuid.uuid4().hex[:8]}"
            atomic_write(inside(self.root, f"{self.backup}/.gitignore"), b"*\n")
            for change in updates:
                if change.before is None:
                    raise Conflict(f"백업할 원본이 없습니다. {change.path}")
                atomic_write(inside(self.root, f"{self.backup}/{change.path}"), change.before)
        written = []
        try:
            for change in self.changes:
                if change.action in ("create", "update"):
                    target = inside(self.root, change.path)
                    atomic_write(target, change.content, expected=change.before)
                    written.append(change)
        except (OSError, ProjectError) as error:
            # Never undo a file that someone else changed after publication.
            incomplete = []
            for change in reversed(written):
                try:
                    target = inside(self.root, change.path)
                    if change.before is not None:
                        atomic_write(target, change.before, expected=change.content)
                    elif read_bytes(target) == change.content:
                        target.unlink()
                    else:
                        incomplete.append(change.path)
                except (OSError, ProjectError):
                    incomplete.append(change.path)
            if incomplete:
                raise Conflict(
                    f"자동 복구할 수 없는 파일이 있습니다. {', '.join(incomplete)}"
                ) from error
            raise


def plan(root: Path, settings: Settings, *, force: bool = False) -> Plan:
    changes = []
    for name, content in render(settings).items():
        target = inside(root, name)
        before = None
        action = "create"
        if target.exists():
            before = read_bytes(target)
            if name == CONFIG and load_settings(root) == settings:
                action = "same"
            elif before.replace(b"\r\n", b"\n") == content:
                action = "same"
            elif force and name not in PROTECTED:
                action = "update"
            else:
                action = "keep"
        changes.append(Change(name, action, content, before))
    return Plan(root, settings, changes)
