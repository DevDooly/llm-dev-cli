"""One explicit question, independent answers and one common, blind grading pass."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter_ns
from typing import TYPE_CHECKING

from . import __version__, library
from .files import Conflict, ProjectError
from .insights import RUBRIC_VERSION, Judge
from .metering import PRICE_DATE, Usage, custom_prices
from .providers import Client, sanitize, valid_model

if TYPE_CHECKING:
    from .web_ai import Job

SYSTEM = """Answer the user's question directly and accurately in the user's language unless asked otherwise.
If the information is insufficient, explain what is missing. Give only the final answer."""
LIMITS = (512, 1024, 2048, 4096)
BAD = "비교할 모델과 질문, 채점 설정을 확인하세요."


@dataclass
class Selection:
    client: Client
    prices: tuple[float, float] | None

    def identity(self) -> tuple:
        client = self.client
        model = client.model
        if client.provider == "ollama":
            model = model.removesuffix(":latest")
        return client.provider, client.target, model

    def metrics(self) -> dict:
        return self.client.last_usage.measure(self.client.provider, self.client.model, self.prices)


def _selection(root: Path, item: dict, ca_file: str | None) -> Selection:
    fields = library.FIELDS | {"key", "saved_key", "prices"}
    if (
        not isinstance(item, dict)
        or item.keys() - fields
        or any(
            not isinstance(item[k], str) or len(item[k]) > 1024
            for k in item.keys() - {"timeout", "prices"}
        )
        or type(item.get("timeout", 60)) is not int
        or not valid_model(item.get("model"))
        or ("key" in item and "saved_key" in item)
    ):
        raise ProjectError(BAD)
    prices = custom_prices(item.get("prices"))
    provider = item.get("provider", "")
    base = item.get("base_url")
    if base is not None and sanitize(base) != base:
        raise ProjectError(BAD)
    client = Client.configured(
        provider,
        item["model"],
        base,
        item.get("timeout", 60),
        item.get("auth", "bearer"),
        ca_file=ca_file
        if provider == "compatible" and base and base.lower().startswith("https://")
        else None,
    )
    if "saved_key" in item:
        item = library.authorize(root, item)
    # Defer Ollama discovery until the per-model execution phase.
    client.authorize(item.get("key", ""), listing=True)
    return Selection(client, prices)


def _prepare(
    root: Path, data: dict, ca_file: str | None
) -> tuple[list[Selection], Selection | None, dict, list[str]]:
    if data.get("project") != library.identity(root):
        raise Conflict("프로젝트가 변경됐습니다. 새로고침하세요.")
    rows = data.get("models")
    question = data.get("question")
    reference = data.get("reference", "")
    limit = data.get("limit", 1024)
    if (
        data.keys() - {"op", "job", "project", "question", "reference", "limit", "models", "judge"}
        or not isinstance(question, str)
        or not isinstance(reference, str)
        or not question.strip()
        or len(question.encode()) + len(reference.encode()) > 12000
        or not isinstance(rows, list)
        or not 2 <= len(rows) <= 6
        or type(limit) is not int
        or limit not in LIMITS
        or "judge" not in data
    ):
        raise ProjectError(
            "모델 2~6개, 질문과 참고 정답 합계 12,000바이트 이하, 출력 한도와 채점 방식을 확인하세요."
        )
    models = [_selection(root, item, ca_file) for item in rows]
    identities = {s.identity() for s in models}
    if len(identities) != len(models):
        raise ProjectError("같은 서버의 같은 모델은 한 번만 선택하세요.")
    index = data["judge"]
    if index is None:
        judge = None
        if reference.strip():
            raise ProjectError("참고 정답을 사용하려면 채점 모델을 선택하세요.")
    elif type(index) is int and 0 <= index < len(models):
        judge = models[index]
    elif isinstance(index, dict):
        judge = _selection(root, index, ca_file)
        if judge.identity() in identities:
            raise ProjectError("채점 전용 모델은 비교 대상과 다르게 선택하세요.")
    else:
        raise ProjectError(BAD)
    all_models = [*models, judge] if judge else models
    secrets = sorted(
        {s.client.secret for s in all_models if s.client.secret}, key=len, reverse=True
    )
    for item in [*rows, index] if isinstance(index, dict) else rows:
        if any(key in item["model"] or key in item.get("base_url", "") for key in secrets):
            raise ProjectError("모델 ID와 서버 주소에 API 키를 포함할 수 없습니다.")
    case = {"input": _mask(question, secrets)}
    if not case["input"]:
        raise ProjectError("질문을 입력하세요.")
    if reference.strip():
        case["reference"] = _mask(reference, secrets)
    return models, judge, case, secrets


def _mask(value: str, secrets: list[str]) -> str:
    for secret in secrets:
        value = value.replace(secret, "[redacted]")
    return sanitize(value, multiline=True)


def _answer(selection: Selection, question: str, limit: int, secrets: list[str], job: Job) -> dict:
    client = selection.client
    row: dict = {"ok": False, "latency_ms": None, "scores": None, "grading": None}
    try:
        if client.provider == "ollama":
            client.authorize("")
        job.check_cancelled()
        start = perf_counter_ns()
        text = client.generate(SYSTEM, question, limit=limit)
        elapsed = perf_counter_ns() - start
        if len(text.encode()) > 32 * 1024:
            raise ProjectError("답변이 32 KiB를 넘었습니다. 출력 한도를 낮춰 보세요.")
        answer = _mask(text, secrets)
        if not answer:
            raise ProjectError("표시할 수 있는 답변이 없습니다.")
        row.update(ok=True, answer=answer, latency_ms=max(1, round(elapsed / 1_000_000)))
    except ProjectError as exc:
        row["error"] = str(exc)
    job.check_cancelled()
    return {**client.identity(), **row, "usage": selection.metrics()}


def _grade(judge: Selection, case: dict, rows: list[dict], secrets: list[str], job: Job) -> None:
    ready = [row for row in rows if row["ok"]]
    client = judge.client
    grader = Judge(client, service_key="", before_rate=job.check_cancelled)
    if ready and client.provider == "ollama":
        job.advance("judge", 0, len(ready))
        try:
            client.authorize("")
        except ProjectError as exc:
            for row in ready:
                row["grade_error"] = str(exc)
            return
    for n, row in enumerate(ready):
        job.advance("judge", n, len(ready))
        client.last_usage = Usage()
        try:
            scores, reason = grader.rate(case, {"answer": row["answer"]})
            row.update(scores=scores, reason=_mask(reason, secrets))
        except ProjectError as exc:
            row["grade_error"] = str(exc)
        row["grading"] = judge.metrics()
    job.check_cancelled()


def _summary(result: dict) -> dict:
    """An allowlist prevents new text fields, answers and credentials leaking into history."""
    fields = (
        "at",
        "version",
        "judge",
        "judge_index",
        "limit",
        "reference_used",
        "rubric",
        "price_date",
    )
    metrics = ("provider", "model", "ok", "latency_ms", "scores", "usage", "grading")
    return {
        **{field: result[field] for field in fields},
        "rows": [{field: row[field] for field in metrics} for row in result["rows"]],
    }


def run(root: Path, data: dict, job: Job, ca_file: str | None) -> dict:
    models, judge, case, secrets = _prepare(root, data, ca_file)
    limit = data.get("limit", 1024)
    rows = []
    # Serial calls avoid local GPU contention. Only the actual answer request is timed.
    for n, selection in enumerate(models):
        job.advance("generate", n, len(models))
        rows.append(_answer(selection, case["input"], limit, secrets, job))
    if judge:
        _grade(judge, case, rows, secrets, job)
    job.advance("finish")
    result = {
        "at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "version": __version__,
        "judge": judge.client.identity() if judge else None,
        "judge_index": data["judge"] if type(data["judge"]) is int else None,
        "limit": limit,
        "reference_used": "reference" in case,
        "rubric": RUBRIC_VERSION if judge else None,
        "price_date": PRICE_DATE,
        "rows": rows,
        "question": case["input"],
    }
    if any(r["ok"] for r in rows):
        result["id"] = library.record_comparison(root, data["project"], _summary(result))
    return result
