"""Command-line contract. All entry points use the same application functions."""

from __future__ import annotations

import argparse
import sys

from . import __version__, ai_cli, library, terminal
from .doctor import diagnose, sarif
from .evaluation import CASES, prepare_evaluation
from .files import Conflict, ProjectError, as_json, project_root
from .history import Evaluation
from .project import GATES, GUIDES, MODES, PRESETS, STACKS, configure, load_settings
from .scaffold import plan
from .tasks import collect, set_task


class CommandParser(argparse.ArgumentParser):
    def error(self, message):
        if "--api-key" in message or "--key=" in message or "--key " in message:
            message = "키를 명령줄에 쓰지 마세요. --ask-key 또는 --key-stdin을 사용하세요."
        super().error(terminal.clean(message))


def _directory(parser):
    parser.add_argument("-d", "--dir", metavar="DIR", help="프로젝트 경로 (기본값은 현재 폴더)")


def _output(parser, *additional):
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--json", dest="format", action="store_const", const="json", help="JSON 출력"
    )
    group.add_argument(
        "--format", choices=("text", "json", *additional), default="text", help="출력 형식"
    )


def _view_options(parser):
    parser.add_argument(
        "-p", "--port", type=int, default=8899, help="대시보드 포트 (0은 자동 선택)"
    )
    parser.add_argument("--open", action="store_true", help="기본 브라우저에서 열기")


def build_parser() -> argparse.ArgumentParser:
    parser = CommandParser(
        prog="llm-dev",
        description="LLM 프로젝트의 시작부터 답변 검증까지, 로컬에서 관리하세요.",
        epilog="빠른 시작  llm-dev init my-service --preset minimal\n"
        "체험하기   llm-dev demo --open\n"
        "폴더 선택  llm-dev view --choose --open\n"
        "대화형 메뉴  llm-dev menu",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("-v", "--version", action="version", version=f"llm-dev {__version__}")
    commands = parser.add_subparsers(dest="command", title="명령", metavar="COMMAND")
    commands.add_parser("menu", help="터미널에서 대화형 메뉴 열기")
    init = commands.add_parser("init", help="가이드, API, 평가 사례와 인프라 생성")
    init.add_argument("target", nargs="?", help="새 프로젝트 디렉터리")
    _directory(init)
    init.add_argument("-n", "--name", help="프로젝트 이름")
    init.add_argument("-s", "--stack", choices=STACKS, help="백엔드 종류 (기본값 fastapi)")
    init.add_argument("--preset", choices=PRESETS, help="템플릿 구성 (기본값 standard)")
    docker = init.add_mutually_exclusive_group()
    docker.add_argument("--docker-mode", choices=MODES, help="인프라 구성")
    docker.add_argument(
        "--no-docker", action="store_const", const="none", dest="docker_mode", help="Docker 생략"
    )
    init.add_argument("--es-host", help="remote_es의 Elasticsearch 호스트")
    init.add_argument("--es-port", type=int, help="원격 Elasticsearch 포트 (기본값 9200)")
    init.add_argument(
        "--rules", action=argparse.BooleanOptionalAction, help="AGENTS.md와 .cursorrules 포함"
    )
    init.add_argument("--docs", help="쉼표로 선택할 문서 또는 파일명. " + ", ".join(GUIDES))
    init.add_argument("--dry-run", action="store_true", help="디스크 변경 없이 파일 계획만 확인")
    init.add_argument(
        "--force",
        action="store_true",
        help="기존 파일을 백업하고 교체 (루트 README와 .gitignore 제외)",
    )
    _output(init)

    doctor = commands.add_parser("doctor", help="코드와 설정을 읽고 문제 위치와 조치 확인")
    _directory(doctor)
    gate = doctor.add_mutually_exclusive_group()
    gate.add_argument("--fail-on", choices=GATES, help="실패 기준 (기본값 error)")
    gate.add_argument(
        "--strict", action="store_const", dest="fail_on", const="warning", help="경고도 실패 처리"
    )
    doctor.add_argument("--verbose", action="store_true", help="통과 근거와 상세 위치 표시")
    doctor.add_argument(
        "--ai",
        action="store_true",
        help="모델에 정적 진단 통계와 단계별 집계만 보내 조치 제안 받기",
    )
    doctor.add_argument("--save", action="store_true", help="--ai 제안 저장")
    ai_cli.model_options(doctor)
    _output(doctor, "sarif")

    status = commands.add_parser("status", help="단계별 진행률과 다음 작업 보기")
    _directory(status)
    status.add_argument("--all", action="store_true", help="완료한 작업을 포함해 전체 목록 표시")
    status.add_argument("--by-file", action="store_true", help="문서별 집계")
    status.add_argument("--phase", type=int, choices=range(6), help="한 단계만 선택")
    _output(status)

    task = commands.add_parser("task", help="마크다운 작업 완료 또는 다시 열기")
    _directory(task)
    task.add_argument("id", help="status에 표시한 작업 ID")
    change = task.add_mutually_exclusive_group(required=True)
    change.add_argument("--done", action="store_true", help="완료로 표시")
    change.add_argument("--open", dest="done", action="store_false", help="다시 열기")
    _output(task)

    run = commands.add_parser("eval", help="JSONL 파일 또는 로컬 API의 답변 회귀 테스트")
    _directory(run)
    run.add_argument("--cases", default=CASES, help="프로젝트 기준 사례 경로")
    inputs = run.add_mutually_exclusive_group()
    inputs.add_argument(
        "--predictions",
        metavar="FILE",
        help="프로젝트 기준 응답 경로 (기본값 evals/predictions.jsonl)",
    )
    inputs.add_argument("--sample", action="store_true", help="내장 예시 응답으로 체험")
    inputs.add_argument("--endpoint", metavar="URL", help="질문을 POST할 로컬 HTTP API 주소")
    run.add_argument("--timeout", type=float, default=10, help="로컬 요청 타임아웃(초)")
    run.add_argument("--min-pass", type=int, help="최소 통과율 0~100 (기본값 100)")
    run.add_argument("--save", action="store_true", help="원문 없이 사례별 평가 결과를 로컬에 저장")
    run.add_argument(
        "--no-regressions", action="store_true", help="저장한 기준에서 새 실패가 생기면 실패 처리"
    )
    run.add_argument(
        "--judge", action="store_true", help="선택한 모델에 사례와 실제 답변을 보내 품질도 채점"
    )
    ai_cli.model_options(run, grading=True)
    _output(run)

    ai = commands.add_parser(
        "ai",
        help="모델 연결, 프로젝트 진단과 실제 답변 채점",
        description="선택한 모델에 진단 통계를 전송합니다. 답변 채점 시에는 질문, 기준, 응답도 전송하며 비용이 발생할 수 있습니다.",
    )
    _directory(ai)
    ai_cli.ai_options(ai)
    _output(ai)

    view = commands.add_parser("view", help="프로젝트 대시보드 열기")
    source = view.add_mutually_exclusive_group()
    _directory(source)
    source.add_argument(
        "--choose", action="store_true", help="시작 폴더를 읽지 않고 대시보드에서 프로젝트 선택"
    )
    _view_options(view)
    view.add_argument(
        "--host",
        default="127.0.0.1",
        help="기본값 127.0.0.1, 외부 바인딩에는 LLM_DEV_VIEW_TOKEN 필요",
    )
    view.add_argument(
        "--edit", action="store_true", help="로컬에서 체크박스 수정과 AI 결과 저장 허용"
    )
    view.add_argument("--ca-file", help="사내 HTTPS 호환 모델 서버의 추가 CA 인증서 (PEM)")
    view.add_argument(
        "--stop-on-eof",
        action="store_true",
        help="표준 입력이 닫히면 서버 종료 (편집기나 상위 프로세스에서 실행할 때)",
    )

    report = commands.add_parser("report", help="오프라인 HTML, JSON 또는 Markdown 보고서 만들기")
    _directory(report)
    report.add_argument("-o", "--output", help="출력 파일명 (- 는 표준 출력)")
    formats = report.add_mutually_exclusive_group()
    formats.add_argument(
        "--format", choices=("html", "json", "md"), help="기본값은 출력 확장자 또는 html"
    )
    formats.add_argument(
        "--json", action="store_const", dest="format", const="json", help="JSON 보고서"
    )
    report.add_argument(
        "--include-docs", action="store_true", help="보고서에 Markdown 문서의 원문 포함"
    )
    report.add_argument("--force", action="store_true", help="이미 있는 보고서를 교체")

    demo = commands.add_parser("demo", help="임시 예제에서 대시보드 체험")
    _view_options(demo)
    demo.add_argument("-o", "--output", help="서버 실행 대신 체험용 HTML 파일 저장")
    for child in commands.choices.values():
        child.allow_abbrev = False
    return parser


def execute(args: argparse.Namespace) -> int:
    command = args.command
    if command == "view":
        from .server import serve

        serve(
            None if args.choose else project_root(args.dir or "."),
            host=args.host,
            port=args.port,
            edit=args.edit,
            auto_open=args.open,
            ca_file=args.ca_file,
            stop_on_eof=args.stop_on_eof,
        )
        return 0
    if command == "demo":
        from .dashboard import demo

        demo(args.port, args.open, args.output)
        return 0
    if ai_cli.prepare(args):
        return 0
    target = getattr(args, "target", None)
    if target and args.dir:
        raise ProjectError("경로는 위치 인자 또는 --dir 중 하나로 지정하세요.")
    directory = target or args.dir or "."
    root = project_root(directory, create=command == "init")
    current = load_settings(root)
    name = current.name if current else root.name
    fail_on = current.fail_on if current else "error"
    threshold = current.min_pass if current else 100
    output = getattr(args, "format", None)
    code = 0
    if command == "ai" or (command == "doctor" and args.ai):
        return ai_cli.run_review(args, root, current)
    if command == "init":
        options = configure(
            root,
            current,
            name=args.name,
            stack=args.stack,
            preset=args.preset,
            docker_mode=args.docker_mode,
            es_host=args.es_host,
            es_port=args.es_port,
            docs=args.docs.split(",") if args.docs is not None else None,
            rules=args.rules,
        )
        prepared = plan(root, options, force=args.force)
        if not args.dry_run:
            prepared.apply()
        data = prepared.summary(args.dry_run)
        if output != "json":
            terminal.show_init(data, directory)
    elif command == "doctor":
        data = diagnose(
            root, fail_on=args.fail_on or fail_on, ignore=current.ignore if current else ()
        )
        library.record(root, name, data)
        code = int(not data["ok"])
        if output == "sarif":
            print(as_json(sarif(data)))
        elif output != "json":
            terminal.show_doctor(data, name, args.verbose)
    elif command == "status":
        data = collect(root).summary(args.phase)
        if output != "json":
            terminal.show_status(
                data, name, show_all=args.all, by_file=args.by_file, directory=directory
            )
    elif command == "task":
        data = set_task(root, args.id, args.done)
        if output != "json":
            state = "완료" if args.done else "미완료"
            print(
                f"{state}  {terminal.clean(data['label'])}  ·  {terminal.clean(data['path'])}:{data['line']}"
            )
    elif command == "eval":
        evaluation = prepare_evaluation(
            root,
            cases_path=args.cases,
            predictions=args.predictions,
            sample=args.sample,
            endpoint=args.endpoint,
            timeout=args.timeout,
            threshold=threshold if args.min_pass is None else args.min_pass,
            save=args.save,
            no_regressions=args.no_regressions,
            judge=ai_cli.judge(args, ai_cli.connect(args)) if args.judge else None,
        )
        data = evaluation.run()
        if evaluation.source != "sample":
            batch = Evaluation(
                data,
                evaluation.cases,
                evaluation.judge.profile() if evaluation.judge else None,
                no_regressions=evaluation.no_regressions,
            )
            library.record(root, name, None, evaluation=batch)
        code = int(not data["ok"])
        if output != "json":
            terminal.show_eval(data, name)
    elif command == "report":
        from .dashboard import export_report

        export_report(root, args.output, output, args.include_docs, args.force)
        return 0
    else:
        raise ProjectError("지원하지 않는 명령입니다.")
    if output == "json":
        print(as_json(data))
    return code


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if not args.command or args.command == "menu":
            if sys.stdin.isatty() and sys.stdout.isatty():
                from .interactive import menu

                return menu(parser, execute)
            parser.print_help()
            return 0
        return execute(args)
    except KeyboardInterrupt:
        print("\n작업을 중단했습니다.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        return 1
    except (OSError, ProjectError) as error:
        code = 1 if isinstance(error, Conflict) else 2
        message = terminal.clean(str(error))
        if getattr(args, "format", None) == "json":
            print(as_json({"error": message, "exit_code": code}), file=sys.stderr)
        else:
            print(f"llm-dev  ·  {message}", file=sys.stderr)
        return code
