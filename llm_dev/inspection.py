"""Collect file/line evidence without importing or executing a project's code."""

from __future__ import annotations

import ast
import fnmatch
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

from .files import ProjectError, decode, is_link, read_bytes

SKIP = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        ".tox",
        ".nox",
        ".mypy_cache",
        ".pytest_cache",
        ".cache",
        ".ruff_cache",
        "__pycache__",
        "node_modules",
        "vendor",
        "build",
        "dist",
        "target",
        ".gradle",
        ".next",
        ".idea",
        ".vscode",
        ".llm-dev",
    }
)
LANGUAGES = {".py", ".java", ".kt", ".kts", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"}
TEXT = LANGUAGES | {
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".toml",
    ".xml",
    ".properties",
    ".ini",
    ".cfg",
    ".conf",
    ".sh",
    ".env",
    ".md",
    ".rb",
    ".rs",
    ".go",
    ".php",
    ".cs",
    ".txt",
}
CREDENTIAL = re.compile(
    r"(?<![\w-])(?:sk-[a-zA-Z0-9_-]{20,}|AIza[\w-]{35}|gh[pousr]_[a-zA-Z0-9]{32,}|"
    r"github_pat_[a-zA-Z0-9_]{40,}|xox[baprs]-[a-zA-Z0-9-]{16,}|AKIA[A-Z0-9]{16})\b"
)
ASSIGNMENT = re.compile(
    r"""(?i)\b(?:[\w-]{0,40}[_-])?(?:api[_-]?key|access[_-]?token|password|client[_-]?secret|secret[_-]?key)"""
    r"""["']?\s*[:=]\s*["']?([a-z0-9_./+=!@%:-]{12,})"""
)
PLACEHOLDER = re.compile(
    r"(?i)^(?:your[-_]|example|placeholder|replace[-_]|change[-_]?me|dummy|x+$|os\.getenv|os\.environ|process\.env|system\.getenv)"
)
PRIVATE_HEADER = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")
PRIVATE_BLOCK = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----.*?(?:-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|\Z)",
    re.DOTALL,
)
TEST_SOURCE = re.compile(
    r"(?:^|/)(?:test|tests|__tests__)/|(?:^|/)test_[^/]+\.py$|(?:[._]test|\.spec)\.\w+$|Tests?\.(?:java|kt)$"
)
POSITIVE_SIGNALS = frozenset({"schema", "mask", "limit", "auth", "structured", "trace", "log"})
MAX_FILES = 10000
MAX_TOTAL = 128 * 1024 * 1024
MAX_LOCATIONS = 40


def redact(text: str) -> str:
    def hide(m):
        return m[0][: m.start(1) - m.start()] + "[redacted]"

    text = PRIVATE_BLOCK.sub(lambda m: "[redacted]" + "\n" * m[0].count("\n"), text)
    return ASSIGNMENT.sub(hide, CREDENTIAL.sub("[redacted]", text))


def _placeholder(value: str) -> bool:
    return bool(
        PLACEHOLDER.match(value)
        or re.fullmatch(r"(?i)(?:sk-(?:proj-|ant-(?:api\d+-)?)?|AIza|ghp_)x{8,}", value)
    )


def _secret(line: str, *, code: bool = False) -> bool:
    if PRIVATE_HEADER.search(line):
        return True
    for match in CREDENTIAL.finditer(line):
        if not _placeholder(match[0]):
            return True
    for match in ASSIGNMENT.finditer(line):
        # A variable or method name on the right hand side is not a literal.
        if code and line[match.start(1) - 1] not in ("'", '"'):
            continue
        if not _placeholder(match[1]):
            return True
    return False


def _ignored(path: str, filters: dict[str, list[str]]) -> bool:
    """Conservative .gitignore subset for .env files. Never ask Git to run hooks."""
    parts = path.split("/")
    ignored = False
    for depth in range(len(parts)):
        folder = "/".join(parts[:depth])
        relative = "/".join(parts[depth:])
        for line in filters.get(folder, []):
            if not line or line.startswith("#"):
                continue
            negate = line.startswith("!")
            pattern = line.removeprefix("!")
            if not pattern:
                continue
            directory_only = pattern.endswith("/")
            pattern = pattern.rstrip("/")
            anchored = "/" in pattern
            pattern = pattern.lstrip("/")
            options = (
                relative.split("/")
                if not anchored
                else [
                    "/".join(relative.split("/")[: i + 1]) for i in range(relative.count("/") + 1)
                ]
            )
            if directory_only:
                options = options[:-1]
            if any(_matches(item, pattern) for item in options):
                ignored = not negate
    return ignored


def _matches(path: str, pattern: str) -> bool:
    if pattern.startswith("**/"):
        return fnmatch.fnmatchcase(path, pattern) or fnmatch.fnmatchcase(path, pattern[3:])
    parts = path.split("/")
    globs = pattern.split("/")
    return len(parts) == len(globs) and all(
        fnmatch.fnmatchcase(p, g) for p, g in zip(parts, globs, strict=True)
    )


class Evidence:
    """Bound retained detail independently of the number of matches."""

    def __init__(self):
        self.hits = defaultdict(list)
        self.counts: Counter[str] = Counter()
        self.files = 0
        self.source_files = 0
        self.skipped_links = 0
        self.environments = {}
        self.ignores = {}
        self.has_api = False
        self.has_model = False
        self.has_containers = False

    def record(self, signal: str, path: str, line: int = 1, detail: str = ""):
        if signal in POSITIVE_SIGNALS and TEST_SOURCE.search(path):
            return
        self.counts[signal] += 1
        if len(self.hits[signal]) < MAX_LOCATIONS:
            self.hits[signal].append({"path": redact(path), "line": line, "detail": detail})


def _qualified(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _raw_log_argument(node: ast.AST) -> bool:
    if isinstance(node, ast.Call) and re.search(r"mask|redact|anonym", _qualified(node.func), re.I):
        return False
    if isinstance(node, (ast.Name, ast.Attribute)) and _qualified(node).split(".")[-1].lower() in {
        "question",
        "prompt",
        "raw_prompt",
        "user_input",
        "api_key",
        "password",
        "messages",
    }:
        return True
    return any(_raw_log_argument(child) for child in ast.iter_child_nodes(node))


def _python(path: str, text: str, facts: Evidence):
    try:
        tree = ast.parse(text)
    except (ValueError, SyntaxError, RecursionError) as exc:
        facts.record("scan", path, getattr(exc, "lineno", 1) or 1, "Python 구문 분석 실패")
        return
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for imported in node.names:
                if isinstance(node, ast.ImportFrom):
                    module = f"{node.module}.{imported.name}"
                    aliases[imported.asname or imported.name] = module
                else:
                    module = imported.name
                    aliases[imported.asname or module.split(".")[0]] = (
                        module if imported.asname else module.split(".")[0]
                    )
                if module.split(".")[0] in {"fastapi", "flask", "django", "starlette"}:
                    facts.has_api = True
                if module.split(".")[0] in {
                    "openai",
                    "anthropic",
                    "ollama",
                    "langchain",
                    "litellm",
                }:
                    facts.has_model = True
        if isinstance(node, ast.Dict):
            keys = {k.value for k in node.keys if isinstance(k, ast.Constant)}
            if {"success", "data", "error"} <= keys:
                facts.record("schema", path, node.lineno, "응답 객체")
        if isinstance(node, ast.ClassDef):
            fields = {
                n.target.id
                for n in node.body
                if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
            }
            if {"success", "data", "error"} <= fields:
                facts.record("schema", path, node.lineno, "응답 모델")
        if not isinstance(node, ast.Call):
            continue
        name = _qualified(node.func)
        head, dot, rest = name.partition(".")
        name = aliases.get(head, head) + dot + rest
        short = name.split(".")[-1]
        if (
            name
            in {
                "exec",
                "eval",
                "builtins.exec",
                "builtins.eval",
                "os.system",
                "os.popen",
                "subprocess.getoutput",
                "subprocess.getstatusoutput",
                "asyncio.create_subprocess_shell",
            }
            or name.startswith("subprocess.")
            and any(
                arg.arg == "shell"
                and isinstance(arg.value, ast.Constant)
                and arg.value.value is True
                for arg in node.keywords
            )
        ):
            facts.record("exec", path, node.lineno, "동적 실행 또는 셸 호출")
        if short in ("debug", "info", "error", "warning", "exception", "critical", "print", "log"):
            if any(
                _raw_log_argument(value)
                for value in [*node.args, *(kw.value for kw in node.keywords)]
            ):
                facts.record("raw", path, node.lineno, "원문 또는 비밀 값 변수 전달")
        if short in ("mask_pii", "anonymize", "redact", "mask", "redact_pii", "sanitize_pii"):
            facts.record("mask", path, node.lineno, "마스킹 호출")
        if short in (
            "RateLimiter",
            "LlmRateLimiter",
            "Limiter",
            "limit",
            "check_rate_limit",
            "check_and_consume_token_quota",
        ):
            facts.record("limit", path, node.lineno, "호출량 제한 코드")
        if short in (
            "compare_digest",
            "APIKeyHeader",
            "OAuth2PasswordBearer",
            "HTTPBearer",
            "verify_token",
        ) or name.endswith("jwt.decode"):
            facts.record("auth", path, node.lineno, "인증 관련 호출")
        if name in {"json.dumps", "structlog.get_logger", "structlog.configure"} or short in {
            "JsonFormatter",
            "JSONRenderer",
        }:
            facts.record("structured", path, node.lineno, "구조화 출력")
        if short in ("info", "log", "debug", "bind", "warning"):
            facts.record("log", path, node.lineno, "로그 호출")
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value in ("trace_id", "traceId", "request_id"):
            facts.record("trace", path, node.lineno, "요청 추적 식별자")
            break


_OTHER_PATTERNS = {
    "exec": (
        r"\b(?:eval|execSync|ProcessBuilder)\s*\(|\bRuntime\.getRuntime\(\)\.exec\s*\(|\b(?:child_process|childProcess)\.exec\s*\(",
        "동적 실행 또는 프로세스 시작",
    ),
    "mask": (r"\b(?:maskPii|maskPII|redact|anonymize|mask)\s*\(", "마스킹 코드"),
    "limit": (r"(?:RateLimit|rateLimit|Bucket4j|tryConsume)\w*\s*[(.]", "호출량 제한 코드"),
    "auth": (
        r"(?:MessageDigest\.isEqual|SecurityFilterChain|jwt\.verify|verifyToken|@PreAuthorize|passport\.authenticate)\b",
        "인증 관련 코드",
    ),
    "trace": (r"(?:trace_id|traceId|request_id|requestId)\b", "요청 추적 식별자"),
    "log": (r"\b(?:log|logger|audit)\.(?:info|atInfo|log|debug|warn|error)\s*\(", "로그 호출"),
    "structured": (
        r"\b(?:pino|winston|JsonLayout|LogstashEncoder|JSON\.stringify|addKeyValue)\b",
        "구조화 출력",
    ),
    "raw": (
        r"\b(?:console|log|logger)\.(?:info|log|debug|warn|error)\s*\(\s*(?:\w+\.)?(?:prompt|messages|question|apiKey|password)\b",
        "원문 또는 비밀 값 변수 전달",
    ),
}
NON_PYTHON_SIGNALS = {k: (re.compile(p), d) for k, (p, d) in _OTHER_PATTERNS.items()}


def _other_code(path: str, text: str, facts: Evidence):
    inside_comment = False
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if inside_comment or line.startswith("/*"):
            inside_comment = "*/" not in line
            continue
        if line.startswith("//"):
            continue
        if re.search(
            r"@(?:RestController|RequestMapping|PostMapping)|\b(?:express|fastify|Router|Hono)\s*\(",
            line,
        ):
            facts.has_api = True
        if re.search(r"\b(?:OpenAI|Anthropic|ChatClient|Ollama)\b", line):
            facts.has_model = True
        if all(re.search(rf"\b{k}\b", line) for k in ("success", "data", "error")):
            facts.record("schema", path, n, "응답 필드")
        for key, (expr, detail) in NON_PYTHON_SIGNALS.items():
            if expr.search(line):
                facts.record(key, path, n, detail)


def _text(path: str, text: str, facts: Evidence):
    filename = path.split("/")[-1]
    suffix = Path(path).suffix.lower()
    if filename == ".gitignore":
        facts.ignores[path.rpartition("/")[0]] = [line.strip() for line in text.splitlines()]
        return
    container = (
        "compose" in filename.lower() and suffix in (".yml", ".yaml")
    ) or filename.lower().startswith("dockerfile")
    facts.has_containers |= container
    for n, line in enumerate(text.splitlines(), 1):
        if _secret(line, code=suffix in LANGUAGES):
            facts.record("credential", path, n, "인증 정보로 보이는 문자열")
        if line.lstrip().startswith("#"):
            continue
        if container and re.search(
            r"""(?i)(?:privileged\s*:\s*['"]?true\b|/var/run/docker\.sock|network_mode\s*:\s*['"]?host\b)""",
            line,
        ):
            facts.record("container", path, n, "호스트 권한 또는 네트워크 공유 설정")
        if suffix in (".xml", ".properties", ".yaml", ".yml") and re.search(
            r"logging\.structured\.format|LogstashEncoder|JsonLayout|JsonTemplateLayout", line
        ):
            facts.record("structured", path, n, "구조화 로그 설정")
    if suffix in LANGUAGES:
        facts.source_files += 1
        previous_scope = facts.has_api, facts.has_model
        try:
            if suffix == ".py":
                _python(path, text, facts)
            else:
                _other_code(path, text, facts)
        finally:
            if TEST_SOURCE.search(path):
                facts.has_api, facts.has_model = previous_scope


def inspect(root: Path, ignore: tuple[str, ...] = ()) -> Evidence:
    facts = Evidence()
    total = 0

    def walk_error(exc):
        facts.record("scan", ".", 1, "하위 디렉터리 읽기 실패")

    def excluded(path):
        if is_link(path):
            facts.skipped_links += 1
            return True
        relative = path.relative_to(root).as_posix()
        return any(fnmatch.fnmatchcase(relative, pattern.rstrip("/")) for pattern in ignore)

    for folder, dirs, files in os.walk(root, topdown=True, followlinks=False, onerror=walk_error):
        base = Path(folder)
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not excluded(base / d))
        for filename in sorted(files):
            path = base / filename
            if excluded(path):
                continue
            rel = path.relative_to(root).as_posix()
            if filename == ".env" or filename.startswith(".env."):
                example = filename.endswith((".example", ".sample", ".template"))
                name = (path.parent / ".env").relative_to(root).as_posix() if example else rel
                facts.environments.setdefault(name, rel)
                if not example:
                    continue  # only the name and ignore policy are inspected for real env files
            elif (
                filename != ".gitignore"
                and not filename.lower().startswith("dockerfile")
                and path.suffix.lower() not in TEXT
            ):
                continue
            if facts.files >= MAX_FILES or total >= MAX_TOTAL:
                facts.record("scan", rel, 1, "전체 파일 또는 용량 제한 도달")
                return _finish(facts)
            try:
                raw = read_bytes(path)
                total += len(raw)
                _text(rel, decode(raw, rel), facts)
                facts.files += 1
            except (OSError, ProjectError, RecursionError):
                facts.record("scan", rel, 1, "용량, 인코딩 또는 접근 권한 확인 필요")
    return _finish(facts)


def _finish(facts: Evidence) -> Evidence:
    for rel, origin in facts.environments.items():
        if not _ignored(rel, facts.ignores):
            facts.record("env", origin, 1, ".env 제외 규칙을 확인할 수 없음")
    return facts
