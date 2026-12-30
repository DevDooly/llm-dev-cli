"""Keyboard menu for the same argv used by scripts, with a numeric fallback."""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from pathlib import Path

from . import __version__
from .files import ProjectError
from .project import GUIDES
from .providers import DEFAULTS
from .terminal import clean, color


@contextmanager
def _terminal():
    if os.getenv("TERM") == "dumb":
        yield False
        return
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.windll.kernel32
        kernel.GetStdHandle.restype = wintypes.HANDLE
        handle = wintypes.HANDLE(kernel.GetStdHandle(-11))
        mode = wintypes.DWORD()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)) or not kernel.SetConsoleMode(
            handle, mode.value | 4
        ):
            yield False
            return
        try:
            yield True
        finally:
            kernel.SetConsoleMode(handle, mode.value)
    else:
        yield True


def _key() -> str:
    if sys.platform == "win32":
        import msvcrt

        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):
            return {"H": "up", "P": "down"}.get(msvcrt.getwch(), "")
        return key
    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    previous = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        char = os.read(fd, 1)
        if char == b"\x1b" and select.select([fd], [], [], 0.08)[0]:
            sequence = os.read(fd, 2)
            return {b"[A": "up", b"[B": "down", b"OA": "up", b"OB": "down"}.get(sequence, "")
        return char.decode("ascii", "ignore")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous)


def choose(title: str, options: list[tuple[str, str]], *, multiple: bool = False):
    labels = [item[1] for item in options]
    selected = set(range(len(options))) if multiple else set()
    with _terminal() as arrows:
        print("\n  " + color(title, "info"))
        if not arrows:
            for i, label in enumerate(labels, 1):
                print(f"  {i}. {label}")
            while True:
                value = input(
                    "  번호 (여러 개는 쉼표로 구분) > " if multiple else "  번호 > "
                ).strip()
                if value.lower() == "q":
                    raise KeyboardInterrupt
                if not value:
                    return [o[0] for o in options] if multiple else options[0][0]
                try:
                    ids = [int(i) - 1 for i in value.split(",")]
                    if all(0 <= i < len(options) for i in ids):
                        return [options[i][0] for i in ids] if multiple else options[ids[0]][0]
                except ValueError:
                    pass
        index = 0
        print(
            "  ↑↓ 이동  ·  " + ("Space 선택  ·  " if multiple else "") + "Enter 확인  ·  Esc 취소"
        )
        sys.stdout.write("\033[?25l")
        try:
            while True:
                for i, label in enumerate(labels):
                    pointer = "›" if index == i else " "
                    tick = ("[x] " if i in selected else "[ ] ") if multiple else ""
                    row = f"  {pointer} {tick}{label}"
                    print("\033[2K" + (color(row, "info") if index == i else row))
                sys.stdout.flush()
                key = _key()
                if key in ("\x03", "\x1b", "q", "\x04"):
                    raise KeyboardInterrupt
                if key in ("\r", "\n"):
                    break
                if key in ("k", "up"):
                    index = (index - 1) % len(options)
                if key in ("j", "down"):
                    index = (index + 1) % len(options)
                if key == " " and multiple:
                    selected.symmetric_difference_update({index})
                if not multiple and key.isdigit() and 1 <= int(key) <= len(options):
                    index = int(key) - 1
                    break
                sys.stdout.write(f"\033[{len(labels)}A")
        finally:
            sys.stdout.write("\033[?25h")
            sys.stdout.flush()
        return [options[i][0] for i in sorted(selected)] if multiple else options[index][0]


def prompt(label: str, default: str) -> str:
    return input(f"  {label} [{clean(default)}] > ").strip() or default


def number(label: str, default: str) -> str:
    while True:
        value = prompt(label, default)
        if value.isascii() and value.isdigit() and len(value) <= 5 and 1 <= int(value) <= 65535:
            return value
        print("  1에서 65535 사이의 번호를 입력하세요.")


def ai_setup(args) -> None:
    args.provider = choose(
        "진단과 채점에 사용할 모델",
        [
            ("ollama", "Ollama  ·  이 컴퓨터의 Gemma 등"),
            ("openai", "OpenAI"),
            ("anthropic", "Anthropic Claude"),
            ("gemini", "Google Gemini"),
            ("compatible", "사내 서버 또는 OpenAI 호환 모델"),
        ],
    )
    provider = args.provider
    if provider == "compatible":
        args.base_url = args.base_url or prompt(
            "기본 주소", os.getenv("LLM_DEV_BASE_URL", "http://127.0.0.1:1234/v1")
        )
        if not args.ask_key and not os.getenv("LLM_DEV_API_KEY"):
            args.ask_key = (
                choose("서버 인증", [("none", "키 없이 사용"), ("key", "키 숨김 입력")]) == "key"
            )
    if args.model is None:
        default = os.getenv("LLM_DEV_MODEL") or DEFAULTS[provider][1]
        if provider == "ollama":
            default = default or os.getenv("OLLAMA_MODEL", "")
            print("  모델명을 비워 두면 현재 실행 중이거나 유일한 로컬 모델을 선택합니다.")
        args.model = prompt("모델 ID", default) or None
    print("  키를 디스크에 저장하지 않습니다. 유료 모델은 요청별 비용이 발생할 수 있습니다.")
    if not (
        args.check
        or args.judge
        or args.predictions
        or args.endpoint
        or args.strict
        or args.save
        or args.cases
    ):
        mode = choose(
            "검토 범위",
            [
                ("review", "프로젝트 진단 통계로 개선 제안 받기"),
                ("live", "프로젝트 진단과 실행 중인 서비스 답변 채점"),
                ("file", "프로젝트 진단과 저장한 실제 답변 채점"),
                ("check", "연결과 생성 권한만 확인"),
            ],
        )
        args.check = mode == "check"
        if mode == "live":
            args.endpoint = prompt("평가할 서비스 URL", "http://127.0.0.1:8000/ask")
        if mode == "file":
            args.predictions = prompt("응답 파일", "evals/predictions.jsonl")
        if not args.check:
            args.save = (
                choose(
                    "대시보드 결과",
                    [("no", "터미널에서만 확인"), ("yes", "진단 제안과 평가 결과 저장")],
                )
                == "yes"
            )
    if args.endpoint or args.predictions or args.judge:
        print(
            "  질문, 평가 기준과 실제 답변도 선택한 모델로 보냅니다. 민감한 내용이 있는지 먼저 확인하세요."
        )
        if choose("채점을 진행할까요?", [("yes", "진행"), ("no", "취소")]) == "no":
            raise KeyboardInterrupt


def _init(run, directory: str) -> str:
    folder = prompt("새 프로젝트 경로", "./my-rag-service")
    name = prompt("프로젝트 이름", Path(folder).resolve().name)
    preset = choose(
        "시작 방식",
        [
            ("standard", "표준  ·  전체 가이드와 로컬 인프라"),
            ("minimal", "경량  ·  핵심 가이드, Docker 생략"),
            ("custom", "직접 선택  ·  문서와 인프라 구성"),
        ],
    )
    stack = choose(
        "백엔드", [("fastapi", "FastAPI"), ("spring", "Spring Boot"), ("none", "코드 생략")]
    )
    argv = ["init", "--dir", folder, "--name", name, "--stack", stack]
    if preset == "custom":
        guides = choose("개발 가이드", [(k, g.title) for k, g in GUIDES.items()], multiple=True)
        argv += ["--docs", ",".join(guides) or "README.md"]
        if choose("코딩 규칙", [("yes", "AGENTS.md와 .cursorrules 포함"), ("no", "생략")]) == "no":
            argv.append("--no-rules")
        mode = choose(
            "Docker 설정",
            [
                ("none", "생략"),
                ("vector_only", "Qdrant, Redis, Ollama"),
                ("local_efk", "로컬 EFK 포함"),
                ("remote_es", "원격 Elasticsearch"),
            ],
        )
        argv += ["--docker-mode", mode]
        if mode == "remote_es":
            argv += ["--es-host", prompt("원격 호스트", ""), "--es-port", number("포트", "9200")]
    else:
        argv += ["--preset", preset]
    run([*argv, "--dry-run"])
    if choose("위 계획을 적용할까요?", [("yes", "파일 생성"), ("no", "취소")]) == "yes":
        run(argv)
        return folder
    return directory


def menu(parser, execute) -> int:
    def run(argv):
        try:
            return execute(parser.parse_args(argv))
        except SystemExit as error:
            raise ProjectError("입력 옵션을 확인하세요.") from error

    directory = "."
    while True:
        print(f"\n  {color('llm-dev', 'info')}  {__version__}   ·   {clean(directory)}")
        try:
            action = choose(
                "실행할 작업",
                [
                    ("init", "프로젝트 만들기"),
                    ("doctor", "코드와 설정 진단"),
                    ("ai", "AI 진단과 답변 품질 채점"),
                    ("status", "체크리스트 확인과 수정"),
                    ("eval", "답변 평가"),
                    ("view", "웹 대시보드"),
                    ("report", "오프라인 보고서"),
                    ("demo", "예제 프로젝트 체험"),
                    ("quit", "종료"),
                ],
            )
        except (KeyboardInterrupt, EOFError):
            return 0
        try:
            if action == "quit":
                return 0
            if action == "init":
                directory = _init(run, directory)
                continue
            if action == "demo":
                run(["demo", "--open"])
                continue
            directory = prompt("프로젝트 경로", directory)
            argv = [action, "--dir", directory]
            if action == "view":
                argv += ["--port", number("포트", "8899"), "--open"]
                if (
                    choose(
                        "프로젝트 파일 변경",
                        [("no", "읽기 전용"), ("yes", "체크박스 수정과 AI 결과 저장 허용")],
                    )
                    == "yes"
                ):
                    argv.append("--edit")
            if action == "eval":
                mode = choose(
                    "평가 대상",
                    [("sample", "예시 응답"), ("file", "응답 파일"), ("live", "로컬 API")],
                )
                if mode == "sample":
                    argv.append("--sample")
                elif mode == "file":
                    argv += ["--predictions", prompt("응답 경로", "evals/predictions.jsonl")]
                else:
                    argv += ["--endpoint", prompt("API 주소", "http://127.0.0.1:8000/ask")]
                if (
                    mode != "sample"
                    and choose("기준 결과 저장", [("no", "이번에만 확인"), ("yes", "저장")])
                    == "yes"
                ):
                    argv.append("--save")
            if action == "report":
                argv += ["-o", prompt("보고서 경로", "llm-dev-report.html")]
            if action == "status":
                argv.append("--all")
            run(argv)
            if action == "status":
                key = prompt("수정할 작업 ID (Enter로 돌아가기)", "")
                if key:
                    state = choose("상태 변경", [("--done", "완료"), ("--open", "다시 열기")])
                    run(["task", key, "-d", directory, state])
        except (OSError, ProjectError) as error:
            print("  " + clean(str(error)), file=sys.stderr)
        except KeyboardInterrupt:
            print("\n  메뉴로 돌아갑니다.")
        except EOFError:
            return 0
