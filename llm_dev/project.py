"""Project settings and the public guide catalogue."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .files import ProjectError, as_json, decode, inside, parse_object, read_bytes

CONFIG = ".llm-dev.json"
DOCS = "docs/llm-development"
STACKS = ("fastapi", "spring", "none")
PRESETS = ("standard", "minimal")
MODES = ("local_efk", "remote_es", "vector_only", "none")
GATES = ("error", "warning")
PHASES = ("기반 준비", "문제 정의", "프롬프트와 검색", "구현", "평가", "운영")


@dataclass(frozen=True)
class Guide:
    filename: str
    title: str
    phase: int


GUIDES = {
    "foundation": Guide("llm-foundation-setup.md", "첫 요청 전 준비", 0),
    "auth": Guide("llm-auth-and-security.md", "인증, 권한과 개인정보", 0),
    "docker": Guide("llm-docker-and-sandbox.md", "로컬 인프라와 실행 격리", 0),
    "architecture": Guide("llm-architecture-design.md", "RAG 설계와 검색 범위", 1),
    "prompts": Guide("prompt-templates-catalog.md", "프롬프트 실험 노트", 2),
    "guidelines": Guide("llm-guidelines.md", "구현과 코드 리뷰", 3),
    "agents": Guide("llm-agent-and-tools.md", "에이전트와 도구 실행", 3),
    "eval": Guide("llm-eval-and-benchmarks.md", "답변 회귀 테스트", 4),
    "automation": Guide("llm-automation-tool-spec.md", "자동화와 CI", 4),
    "logging": Guide("llm-logging-and-observability.md", "로그와 운영 지표", 5),
    "roadmap": Guide("llm-roadmap.md", "단계별 출시 기준", 5),
}
MINIMAL = ("foundation", "guidelines")
HOST = re.compile(
    r"(?=.{1,253}$)[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*"
)


def selection(items: list[str]) -> tuple[str, ...]:
    lookup = {}
    for key, guide in GUIDES.items():
        stem = guide.filename.removesuffix(".md")
        for alias in (key, stem, stem.removeprefix("llm-"), guide.filename):
            lookup[alias] = key
    result = []
    for item in items:
        name = item.strip()
        if name in ("README.md", "README"):
            continue
        if name not in lookup:
            raise ProjectError(
                f"문서 이름을 확인하세요. 선택 가능 항목은 {', '.join(GUIDES)}입니다."
            )
        if lookup[name] not in result:
            result.append(lookup[name])
    return tuple(result)


@dataclass(frozen=True)
class Settings:
    name: str
    version: int = 1
    stack: str = "fastapi"
    preset: str = "standard"
    docker_mode: str = "local_efk"
    es_host: str = "elasticsearch"
    es_port: int = 9200
    rules: bool = True
    docs: tuple[str, ...] = tuple(GUIDES)
    ignore: tuple[str, ...] = ()
    fail_on: str = "error"
    min_pass: int = 100

    def validated(self) -> Settings:
        if type(self.version) is not int or self.version != 1:
            raise ProjectError(f"{CONFIG}의 version은 1이어야 합니다.")
        if (
            not isinstance(self.name, str)
            or not re.fullmatch(r"[\w.() -]{1,80}", self.name)
            or not self.name.strip(" .")
        ):
            raise ProjectError(
                "프로젝트 이름은 글자, 숫자, 공백, 괄호, 점, 밑줄, 하이픈을 사용해 1~80자로 입력하세요."
            )
        for field, options in (
            ("stack", STACKS),
            ("preset", PRESETS),
            ("docker_mode", MODES),
            ("fail_on", GATES),
        ):
            if getattr(self, field) not in options:
                raise ProjectError(f"{field} 값은 {', '.join(options)} 중에서 지정하세요.")
        if type(self.rules) is not bool:
            raise ProjectError("rules는 true 또는 false여야 합니다.")
        if not isinstance(self.es_host, str) or not HOST.fullmatch(self.es_host):
            raise ProjectError("es_host에는 스킴과 포트를 제외한 호스트명을 입력하세요.")
        if type(self.es_port) is not int or not 1 <= self.es_port <= 65535:
            raise ProjectError("es_port는 1~65535 범위여야 합니다.")
        if self.docker_mode == "remote_es" and self.es_host == "elasticsearch":
            raise ProjectError("remote_es 모드에서는 --es-host로 원격 호스트명을 지정하세요.")
        if type(self.min_pass) is not int or not 0 <= self.min_pass <= 100:
            raise ProjectError("min_pass는 0~100 사이의 정수여야 합니다.")
        for items in (self.docs, self.ignore):
            if not isinstance(items, (list, tuple)) or not all(isinstance(i, str) for i in items):
                raise ProjectError("docs와 ignore는 문자열 목록이어야 합니다.")
        if len(self.ignore) > 100 or any(
            not item
            or item.startswith("/")
            or len(item) > 200
            or "\\" in item
            or ".." in item.split("/")
            for item in self.ignore
        ):
            raise ProjectError("ignore는 프로젝트 기준 상대 경로 또는 패턴으로 지정하세요.")
        return replace(
            self, name=self.name.strip(), docs=selection(list(self.docs)), ignore=tuple(self.ignore)
        )

    def render(self) -> str:
        fields = asdict(self)
        if self.docker_mode != "remote_es":
            del fields["es_host"], fields["es_port"]
        return as_json(fields) + "\n"


def load_settings(root: Path) -> Settings | None:
    path = inside(root, CONFIG)
    if not path.exists():
        return None
    obj = parse_object(decode(read_bytes(path, 32 * 1024), CONFIG), CONFIG)
    if obj.get("preset") == "minimal":
        obj.setdefault("docs", MINIMAL)
        obj.setdefault("docker_mode", "none")
    try:
        return Settings(**obj).validated()
    except TypeError:
        raise ProjectError(f"{CONFIG}의 필드와 name 값을 확인하세요.") from None


def configure(root: Path, current: Settings | None, **overrides) -> Settings:
    """Apply explicit options over existing project choices, then preset defaults."""
    base = current or Settings(name=root.name)
    values = {key: value for key, value in overrides.items() if value is not None}
    if "preset" in values:
        minimal = values["preset"] == "minimal"
        values.setdefault("docs", MINIMAL if minimal else tuple(GUIDES))
        values.setdefault("docker_mode", "none" if minimal else "local_efk")
    mode = values.get("docker_mode", base.docker_mode)
    if mode != "remote_es":
        if "es_host" in values or "es_port" in values:
            raise ProjectError("--es-host와 --es-port는 remote_es 모드에서만 사용할 수 있습니다.")
        values.update(es_host="elasticsearch", es_port=9200)
    return replace(base, **values).validated()
