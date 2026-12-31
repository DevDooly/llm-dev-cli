"""Explicit requests from the local dashboard. No ambient keys, prompts or user paths."""

from __future__ import annotations

import logging
import re
import secrets
import ssl
import threading
from pathlib import Path

from . import comparison, library
from .doctor import diagnose
from .evaluation import (
    CASES,
    PREDICTIONS,
    EvaluationPlan,
    compare,
    load_rows,
    prepare_evaluation,
    summarize,
)
from .files import Conflict, ProjectError, as_json, inside, read_bytes
from .history import Evaluation
from .insights import REVIEW_FILE, Judge, review, review_input, save_review
from .metering import PRICE_DATE, PRICES
from .project import load_settings
from .providers import DEFAULTS, Client, validate_key
from .tasks import collect

MAX_BODY = 64 * 1024
logger = logging.getLogger(__name__)


def capabilities(root: Path, session: str, evaluation: dict | None) -> dict:
    def present(path: str) -> bool:
        try:
            return inside(root, path).is_file()
        except (ProjectError, OSError):
            return False

    cases = present(CASES)
    count = evaluation["total"] if evaluation else None
    if cases and count is None:
        try:
            count = len(load_rows(inside(root, CASES), case=True))
        except (ProjectError, OSError):
            pass
    return {
        "session": session,
        "defaults": {name: defaults[1] for name, defaults in DEFAULTS.items()},
        "rates": PRICES,
        "price_date": PRICE_DATE,
        "cases": cases,
        "predictions": present(PREDICTIONS),
        "count": count,
    }


def _validate(data: dict, editable: bool) -> None:
    op = data.get("op")
    if op == "compare":
        # Comparison validates the complete set of clients before issuing any calls.
        return
    if op not in ("models", "check", "review", "judge", "both"):
        raise ProjectError("실행할 AI 작업을 선택하세요.")
    text = {"op", "job", "provider", "model", "key", "base_url", "auth"}
    integers = {"timeout"}
    flags: set[str] = set()
    if op in ("review", "both", "judge"):
        flags.add("save")
    if op in ("both", "judge"):
        text.add("source")
        integers.add("min_score")
        if data.get("source") == "manual":
            text.update(("question", "answer", "reference"))
            if data.get("save"):
                raise ProjectError("직접 입력한 사례는 프로젝트에 저장할 수 없습니다.")
        elif data.get("source") in ("file", "endpoint"):
            integers.add("max_cases")
            if data["source"] == "endpoint":
                text.update(("endpoint", "endpoint_key"))
        else:
            raise ProjectError("직접 입력, 응답 파일 또는 로컬 API를 선택하세요.")
    if (
        data.keys() - text - integers - flags
        or any(not isinstance(data[k], str) for k in text & data.keys())
        or any(type(data[k]) is not int for k in integers & data.keys())
        or any(type(data[k]) is not bool for k in flags & data.keys())
        or any(len(data.get(k, "")) > 1024 for k in text - {"question", "answer", "reference"})
    ):
        raise ProjectError("AI 요청의 항목과 값의 형식을 확인하세요.")
    if data.get("save") and not editable:
        raise ProjectError("결과를 저장하려면 llm-dev view --edit로 실행하세요.")
    if op != "models" and not data.get("model") and data.get("provider") != "ollama":
        raise ProjectError("모델을 선택하거나 모델 ID를 입력하세요.")
    if data.get("provider") == "compatible" and not data.get("base_url"):
        raise ProjectError("호환 서버의 API 기본 주소를 입력하세요.")
    if data.get("source") == "endpoint" and not data.get("endpoint"):
        raise ProjectError("평가할 로컬 API 주소를 입력하세요.")
    if data.get("endpoint_key"):
        validate_key(data["endpoint_key"])
        if data["endpoint_key"] == data.get("key"):
            raise ProjectError("로컬 서비스에는 모델 API 키와 다른 키를 사용하세요.")
        if data["endpoint_key"] in data.get("model", ""):
            raise ProjectError("서비스 키를 모델명으로 사용할 수 없습니다.")
    if data.get("source") == "manual":
        if not data.get("question", "").strip() or not data.get("answer", "").strip():
            raise ProjectError("질문과 실제 답변을 모두 입력하세요.")
        if sum(len(data.get(k, "").encode()) for k in ("question", "answer", "reference")) > 30000:
            raise ProjectError("질문, 답변과 참고 정답의 합계가 30,000바이트를 초과합니다.")


class Job:
    """Only non-sensitive progress is shared with other handler threads."""

    def __init__(self, identifier: str):
        self.identifier = identifier
        self.trace_id = secrets.token_hex(8)
        self.status = {"stage": "prepare", "done": 0, "total": 0}
        self.cancelled = False
        self.lock = threading.Lock()

    def trace(self, stage: str) -> None:
        # Never log the browser job handle, raw errors, project data or the model settings.
        logger.debug(as_json({"trace_id": self.trace_id, "stage": stage}, compact=True))

    def control(self, cancel: bool) -> dict:
        with self.lock:
            if cancel and self.status["stage"] != "finish":
                self.cancelled = True
            return {**self.status, "cancelled": self.cancelled}

    def advance(self, stage: str, done: int = 0, total: int = 0) -> None:
        with self.lock:
            if self.cancelled:
                raise ProjectError("AI 실행을 중단했습니다. 결과를 저장하지 않았습니다.")
            self.status = {"stage": stage, "done": done, "total": total}
        if done == 0:
            self.trace(stage)

    def grading(self, done: int, total: int) -> None:
        self.advance("judge", done, total)

    def check_cancelled(self) -> None:
        with self.lock:
            if self.cancelled:
                raise ProjectError("AI 실행을 중단했습니다. 결과를 저장하지 않았습니다.")


def _manual_case(data: dict) -> dict:
    case = {"id": "manual", "input": data["question"]}
    if data.get("reference", "").strip():
        case["reference"] = data["reference"]
    return case


def _execute(root: Path, data: dict, job: Job, ca_file: str | None, history: bool) -> dict:
    op = data["op"]
    if op == "compare":
        if not history:
            raise ProjectError("프로젝트를 연 로컬 대시보드에서 비교하세요.")
        return comparison.run(root, data, job, ca_file)
    listing = op == "models"
    client = Client.configured(
        data.get("provider", ""),
        data.get("model"),
        data.get("base_url"),
        data.get("timeout", 60),
        data.get("auth", "bearer"),
        ca_file=ca_file
        if data.get("provider") == "compatible"
        and data.get("base_url", "").lower().startswith("https://")
        else None,
        listing=listing,
    )
    client.authorize(data.get("key", ""), listing=listing)
    if listing:
        names = client.models()
        job.advance("finish")
        return {"models": names}
    if op == "check":
        job.advance("check")
        checked = client.check()
        job.advance("finish")
        return checked

    settings = load_settings(root)
    save = data.get("save", False)
    judge = None
    plan: EvaluationPlan | None = None
    if op in ("judge", "both"):
        service_key = data.get("endpoint_key", "")
        judge = Judge(
            client,
            data.get("min_score", 4),
            data.get("max_cases", 20),
            service_key=service_key,
            before_rate=job.check_cancelled,
        )
        if data["source"] != "manual":
            plan = prepare_evaluation(
                root,
                endpoint=data.get("endpoint"),
                endpoint_key=service_key,
                threshold=settings.min_pass if settings else 100,
                judge=judge,
                timeout=60,
            )

    diagnostics = None
    payload = None
    advice = None
    before = None
    if op in ("review", "both"):
        diagnostics = diagnose(
            root,
            fail_on=settings.fail_on if settings else "error",
            ignore=settings.ignore if settings else (),
        )
        payload = review_input(
            diagnostics, settings.stack if settings else None, collect(root).summary()
        )
        if save:
            path = inside(root, REVIEW_FILE)
            if path.exists():
                before = read_bytes(path)
        job.advance("review")
        advice = review(client, payload)

    evaluation = None
    batch = None
    if judge:
        if plan:
            cases = plan.cases
            evaluation = plan.run(progress=job.grading)
        else:
            job.grading(0, 1)
            cases = {"manual": _manual_case(data)}
            row = compare(cases["manual"], {"answer": data["answer"]}, judge=judge)
            evaluation = summarize([row], source="manual", threshold=100, profile=judge.profile())
        batch = Evaluation(evaluation, cases, judge.profile())
    job.advance("finish")
    # A failed endpoint must not replace a previous successful baseline.
    saved = save and (evaluation is None or evaluation["graded"] > 0)
    if saved:
        if plan and evaluation:
            plan.save_result(evaluation)
        if payload and advice:
            save_review(root, payload, advice, before)
    keys = None
    if history:
        keys = library.record(
            root,
            settings.name if settings else root.name,
            diagnostics,
            origin="web",
            review=advice,
            evaluation=batch,
        )
    return {
        **client.identity(),
        "review": advice,
        "evaluation": evaluation,
        "saved": saved,
        "history": keys,
    }


class WebAI:
    """One in-flight inference batch per dashboard. The handler owns all input and output."""

    def __init__(self, ca_file: str | None = None, *, history: bool = False):
        self.history = history
        self.ca_file = None
        if ca_file:
            try:
                path = Path(ca_file).expanduser().resolve(strict=True)
                if not path.is_file():
                    raise ValueError
                ssl.create_default_context().load_verify_locations(cafile=str(path))
            except (ValueError, OSError, RuntimeError):
                raise ProjectError("사내 모델 서버의 --ca-file PEM 인증서를 확인하세요.") from None
            self.ca_file = str(path)
        self.session = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.active: Job | None = None

    def handle(self, root: Path, path: str, data: dict, *, editable: bool) -> dict:
        identifier = data.get("job")
        if not isinstance(identifier, str) or not re.fullmatch("[a-f0-9]{32}", identifier):
            raise ProjectError("실행 ID를 확인하세요.")
        if path in ("/api/ai/status", "/api/ai/cancel"):
            if set(data) != {"job"}:
                raise ProjectError("실행 ID만 지정하세요.")
            with self.lock:
                if not self.active or self.active.identifier != identifier:
                    return {"stage": "idle"}
                return self.active.control(path.endswith("/cancel"))
        _validate(data, editable)
        job = Job(identifier)
        with self.lock:
            if self.active:
                raise Conflict("다른 AI 작업을 실행하고 있습니다. 끝난 뒤 다시 시도하세요.")
            self.active = job
        try:
            job.trace("start")
            return _execute(root, data, job, self.ca_file, self.history)
        finally:
            with self.lock:
                self.active = None
            job.trace("end")
