"""CLI orchestration for explicit model calls. Static commands never call a model."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import library, terminal
from .doctor import diagnose
from .evaluation import CASES, PREDICTIONS, prepare_evaluation
from .files import ProjectError, as_json, inside, read_bytes
from .history import Evaluation
from .insights import REVIEW_FILE, Judge, review, review_input, save_review
from .project import Settings
from .providers import PROVIDERS, Client
from .tasks import collect


def model_options(parser: argparse.ArgumentParser, *, grading: bool = False) -> None:
    group = parser.add_argument_group("모델 연결 · 키를 옵션 값에 넣지 마세요")
    group.add_argument(
        "--provider", choices=(*PROVIDERS, "claude"), help="제공자 (기본값 로컬 Ollama)"
    )
    group.add_argument("--model", help="모델 ID. 로컬 모델이 여러 개면 실행 중인 모델을 우선 선택")
    group.add_argument("--base-url", help="Ollama 루트 또는 OpenAI 호환 서버의 /v1까지 포함한 주소")
    group.add_argument(
        "--auth-header", choices=("bearer", "x-api-key", "api-key"), help="호환 서버 인증 방식"
    )
    group.add_argument("--ca-file", help="호환 서버에 신뢰할 추가 CA 인증서 (PEM)")
    group.add_argument("--ai-timeout", type=float, help="모델 요청별 시간 제한, 기본 60초")
    keys = group.add_mutually_exclusive_group()
    keys.add_argument("--ask-key", action="store_true", help="환경변수 대신 숨김 입력으로 키 받기")
    keys.add_argument("--key-stdin", action="store_true", help="파이프에서 키 한 줄 읽기")
    if grading:
        group.add_argument(
            "--min-score", type=int, choices=range(1, 6), help="각 품질 항목의 최소 점수 (기본 4/5)"
        )
        group.add_argument("--max-cases", type=int, help="모델 채점 건수 상한 (기본 20, 최대 100)")


def ai_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--check", action="store_true", help="고정된 짧은 요청으로 키와 생성 권한만 확인"
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--endpoint", help="평가할 로컬 서비스의 HTTP 주소")
    source.add_argument("--predictions", metavar="FILE", help="실제 응답 JSONL 파일")
    source.add_argument("--judge", action="store_true", help=f"{PREDICTIONS}의 실제 응답도 채점")
    parser.add_argument("--cases", help=f"평가할 사례 JSONL (기본 {CASES})")
    parser.add_argument("--timeout", type=float, help="평가할 로컬 서비스의 응답 제한 (초)")
    parser.add_argument(
        "--save", action="store_true", help="진단 제안과 선택한 평가 결과를 프로젝트에 저장"
    )
    parser.add_argument("--strict", action="store_true", help="정적 진단 경고도 실패 처리")
    model_options(parser, grading=True)


def validate(args: argparse.Namespace) -> None:
    if args.command == "ai":
        grading = bool(args.endpoint is not None or args.predictions is not None or args.judge)
        if args.check and (grading or args.save or args.strict):
            raise ProjectError("--check는 모델 연결만 확인합니다. 진단과 저장 옵션을 제외하세요.")
        if not grading and any(
            value is not None
            for value in (args.cases, args.timeout, args.min_score, args.max_cases)
        ):
            raise ProjectError("답변 채점에는 --judge, --endpoint 또는 --predictions를 지정하세요.")
        return
    if args.command not in ("doctor", "eval"):
        return
    if args.command == "doctor" and args.ai:
        if args.format == "sarif":
            raise ProjectError("모델 진단 제안은 텍스트 또는 JSON으로 확인하세요.")
        return
    if args.command == "eval" and args.judge:
        if args.sample:
            raise ProjectError("모델 채점에는 예시 대신 실제 응답을 지정하세요.")
        return
    if (
        any(
            getattr(args, flag, None) is not None
            for flag in (
                "provider",
                "model",
                "base_url",
                "auth_header",
                "ca_file",
                "ai_timeout",
                "min_score",
                "max_cases",
            )
        )
        or args.ask_key
        or args.key_stdin
        or (args.command == "doctor" and args.save)
    ):
        raise ProjectError("모델 옵션을 쓰려면 doctor --ai 또는 eval --judge를 지정하세요.")


def connect(args: argparse.Namespace) -> Client:
    return Client.connect(
        provider=args.provider,
        model=args.model,
        base_url=args.base_url,
        timeout=60 if args.ai_timeout is None else args.ai_timeout,
        ask=args.ask_key,
        stdin=args.key_stdin,
        auth=args.auth_header or "bearer",
        ca_file=args.ca_file,
    )


def judge(args: argparse.Namespace, client: Client) -> Judge:
    return Judge(
        client,
        4 if args.min_score is None else args.min_score,
        20 if args.max_cases is None else args.max_cases,
    )


def prepare(args: argparse.Namespace) -> bool:
    if (
        args.command == "ai"
        and not args.provider
        and not os.getenv("LLM_DEV_PROVIDER")
        and not args.key_stdin
        and sys.stdin.isatty()
        and sys.stdout.isatty()
    ):
        from .interactive import ai_setup

        ai_setup(args)
    validate(args)
    if args.command != "ai" or not args.check:
        return False
    result = connect(args).check()
    if args.format == "json":
        print(as_json(result))
    else:
        print(f"연결 및 생성 확인  {result['provider']} · {result['model']}")
    return True


def run_review(args: argparse.Namespace, root: Path, settings: Settings | None) -> int:
    together = args.command == "ai"
    grading = together and (args.judge or args.endpoint is not None or args.predictions is not None)
    gate = settings.fail_on if settings else "error"
    if together:
        gate = "warning" if args.strict else gate
    else:
        gate = args.fail_on or gate
    diag = diagnose(root, fail_on=gate, ignore=settings.ignore if settings else ())
    name = settings.name if settings else root.name
    payload = review_input(diag, settings.stack if settings else None, collect(root).summary())
    before = None
    if args.save:
        path = inside(root, REVIEW_FILE)
        if path.exists():
            before = read_bytes(path)
    client = connect(args)
    grader = judge(args, client) if grading else None
    if args.format == "text" and sys.stderr.isatty():
        print(
            f"  {client.provider} · {client.model}  진단 통계를 검토하고 있습니다.", file=sys.stderr
        )
    planned = None
    if grader:
        planned = prepare_evaluation(
            root,
            cases_path=args.cases or CASES,
            predictions=args.predictions,
            endpoint=args.endpoint,
            timeout=10 if args.timeout is None else args.timeout,
            threshold=settings.min_pass if settings else 100,
            save=args.save,
            judge=grader,
        )
    advice = review(client, payload)
    evaluation = planned.run() if planned else None
    if args.save:
        save_review(root, payload, advice, before)
    batch = (
        Evaluation(evaluation, planned.cases, grader.profile())
        if evaluation and planned and grader
        else None
    )
    library.record(root, name, diag, review=advice, evaluation=batch)
    ok = diag["ok"] and (evaluation is None or evaluation["ok"])
    if args.format == "json":
        data = (
            {"diagnostics": diag, "evaluation": evaluation, "review": advice, "ok": ok}
            if together
            else {**diag, "review": advice}
        )
        print(as_json({**data, "review_saved": args.save}))
    else:
        terminal.show_doctor(diag, name, False if together else args.verbose)
        terminal.show_review(advice, args.save)
        if evaluation is not None:
            terminal.show_eval(evaluation, name)
        elif together:
            print("\n  실제 답변도 채점하려면 --judge 또는 --endpoint를 추가하세요.")
    return int(not ok)
