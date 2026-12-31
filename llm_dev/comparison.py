"""Independent answers for one prompt or a saved test set, with a shared blind judge."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from time import perf_counter_ns
from typing import TYPE_CHECKING

from . import __version__, library
from .files import Conflict, ProjectError, as_json, digest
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

    def server_id(self, project: str) -> str:
        target = self.client.target
        parts = [project, target.scheme, target.host, target.port, target.prefix]
        return digest(as_json(parts).encode())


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
) -> tuple[list[Selection], Selection | None, list[dict], list[str]]:
    if data.get("project") != library.identity(root):
        raise Conflict("프로젝트가 변경됐습니다. 새로고침하세요.")
    rows = data.get("models")
    batch = "case_ids" in data
    inputs = {"case_ids", "revision", "save_details"} if batch else {"question", "reference"}
    limit = data.get("limit", 1024)
    if (
        data.keys() - {"op", "job", "project", "limit", "models", "judge"} - inputs
        or type(data.get("save_details", False)) is not bool
        or not isinstance(rows, list)
        or not 2 <= len(rows) <= 6
        or type(limit) is not int
        or limit not in LIMITS
        or "judge" not in data
    ):
        raise ProjectError(
            "모델 2~6개, 질문과 참고 정답 합계 12,000바이트 이하, 출력 한도와 채점 방식을 확인하세요."
        )
    prompts = library.selected_questions(root, data) if batch else [data]
    for pair in prompts:
        q, ref = pair.get("question"), pair.get("reference", "")
        if (
            not isinstance(q, str)
            or not q.strip()
            or not isinstance(ref, str)
            or len(q.encode()) + len(ref.encode()) > 12000
        ):
            raise ProjectError("질문과 참고 정답을 확인하세요. 합계 12,000바이트까지 가능합니다.")
    models = [_selection(root, item, ca_file) for item in rows]
    identities = {s.identity() for s in models}
    if len(identities) != len(models):
        raise ProjectError("같은 서버의 같은 모델은 한 번만 선택하세요.")
    index = data["judge"]
    if index is None:
        judge = None
        if not batch and data.get("reference", "").strip():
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
    cases = []
    for pair in prompts:
        case = {"input": _mask(pair["question"], secrets)}
        if not case["input"]:
            raise ProjectError("질문을 입력하세요.")
        if (judge or batch) and pair.get("reference", "").strip():
            case["reference"] = _mask(pair["reference"], secrets)
        cases.append(case)
    return models, judge, cases, secrets


def _mask(value: str, secrets: list[str]) -> str:
    for secret in secrets:
        value = value.replace(secret, "[redacted]")
    return sanitize(value, multiline=True)


def _answer(selection: Selection, question: str, limit: int, secrets: list[str], job: Job) -> dict:
    client = selection.client
    client.last_usage = Usage()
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


def _grade(judge: Selection, ready: list[tuple[dict, dict]], secrets: list[str], job: Job) -> None:
    client = judge.client
    grader = Judge(client, service_key="", before_rate=job.check_cancelled)
    if ready and client.provider == "ollama":
        job.advance("judge", 0, len(ready))
        try:
            client.authorize("")
        except ProjectError as exc:
            for _, row in ready:
                row["grade_error"] = str(exc)
            return
    for n, (case, row) in enumerate(ready):
        job.advance("judge", n, len(ready))
        client.last_usage = Usage()
        try:
            scores, reason = grader.rate(case, {"answer": row["answer"]})
            row.update(scores=scores, reason=_mask(reason, secrets))
        except ProjectError as exc:
            row["grade_error"] = str(exc)
        row["grading"] = judge.metrics()
    job.check_cancelled()


def _sum_cost(uses: list[dict]) -> dict:
    known = [Decimal(str(u["cost_usd"])) for u in uses if u["cost_usd"] is not None]
    missing = len(uses) - len(known)
    return {
        "cost_usd": None if missing else float(sum(known)),
        "known_usd": float(sum(known)),
        "missing": missing,
        "requests": len(uses),
    }


def _rollup(uses: list[dict]) -> dict:
    result = _sum_cost(uses)
    for key in ("input_tokens", "output_tokens", "cached_tokens"):
        values = [u[key] for u in uses]
        result[key] = None if None in values else sum(values)
    sources = {u["cost_source"] for u in uses}
    result["cost_source"] = next(iter(sources)) if len(sources) == 1 else "mixed"
    return result


def _aggregate(rows: list[dict]) -> dict:
    """Count failed requests in spending, never in averages or as free samples."""
    times = [r["latency_ms"] for r in rows if r["ok"]]
    scores = [r["scores"] for r in rows if r["scores"]]
    generation = [r["usage"] for r in rows]
    grading = [r["grading"] for r in rows if r["grading"]]
    return {
        "provider": rows[0]["provider"],
        "model": rows[0]["model"],
        "ok": bool(times),
        "answered": len(times),
        "graded": len(scores),
        "count": len(rows),
        "latency_ms": sum(times) / len(times) if times else None,
        "scores": {
            k: sum(s[k] for s in scores) / len(scores) for k in ("accuracy", "relevance", "safety")
        }
        if scores
        else None,
        "usage": _rollup(generation),
        "grading": _rollup(grading) if grading else None,
        "total": _sum_cost(generation + grading),
    }


def _details(cases: list[dict]) -> dict:
    """Snapshot exactly the masked text displayed at run time, never raw failures or settings."""
    fields = ("ok", "latency_ms", "usage", "grading", "scores", "answer", "reason")
    snapshots = []
    for case in cases:
        rows = [{k: r[k] for k in fields if k in r} for r in case["rows"]]
        snapshots.append(
            {"question": case["question"], "reference": case["reference"], "rows": rows}
        )
    return {"cases": snapshots}


def _summary(result: dict) -> dict:
    """The lightweight history index never contains prompts, responses or credentials."""
    fields: tuple[str, ...] = (
        "at",
        "version",
        "judge",
        "judge_index",
        "limit",
        "reference_used",
        "rubric",
        "price_date",
    )
    metrics: tuple[str, ...] = (
        "provider",
        "model",
        "ok",
        "latency_ms",
        "scores",
        "usage",
        "grading",
    )
    if "case_count" in result:
        fields += ("case_count", "has_details", "suite_id", "servers", "judge_server")
        metrics += ("answered", "graded", "count", "total")
    return {
        **{field: result[field] for field in fields},
        "rows": [{field: row[field] for field in metrics} for row in result["rows"]],
    }


def run(root: Path, data: dict, job: Job, ca_file: str | None) -> dict:
    models, judge, cases, secrets = _prepare(root, data, ca_file)
    limit = data.get("limit", 1024)
    # Group by model so a local runtime need not swap weights for every question.
    matrix: list[list[dict]] = [[] for _ in cases]
    ready = []
    total = len(models) * len(cases)
    for m, selection in enumerate(models):
        for i, case in enumerate(cases):
            job.advance("generate", m * len(cases) + i, total)
            row = _answer(selection, case["input"], limit, secrets, job)
            matrix[i].append(row)
            if row["ok"]:
                ready.append((case, row))
    if judge:
        _grade(judge, ready, secrets, job)
    job.advance("finish")
    batch = "case_ids" in data
    rows = (
        [_aggregate(list(column)) for column in zip(*matrix, strict=True)] if batch else matrix[0]
    )
    result: dict = {
        "at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "version": __version__,
        "judge": judge.client.identity() if judge else None,
        "judge_index": data["judge"] if type(data["judge"]) is int else None,
        "limit": limit,
        "reference_used": judge is not None and "reference" in cases[0],
        "rubric": RUBRIC_VERSION if judge else None,
        "price_date": PRICE_DATE,
        "rows": rows,
    }
    if batch:
        result["case_count"] = len(cases)
        result["has_details"] = data.get("save_details", False)
        result["servers"] = [model.server_id(data["project"]) for model in models]
        result["judge_server"] = judge.server_id(data["project"]) if judge else None
        pairs = sorted((c["input"], c.get("reference", "")) for c in cases)
        result["suite_id"] = digest(as_json([data["project"], pairs]).encode())
        result["cases"] = [
            {"question": case["input"], "reference": case.get("reference", ""), "rows": answers}
            for case, answers in zip(cases, matrix, strict=True)
        ]
    else:
        result["question"] = cases[0]["input"]
    if any(r["ok"] for r in rows):
        details = _details(result["cases"]) if result.get("has_details") else None
        result["id"] = library.record_comparison(root, data["project"], _summary(result), details)
    return result
