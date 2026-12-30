"""Deterministic, case-by-case regression checks. No model SDK or judge required."""

from __future__ import annotations

import http.client
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .files import (
    ProjectError,
    as_json,
    atomic_write,
    decode,
    digest,
    inside,
    parse_object,
    read_bytes,
)
from .inspection import redact

CASES = "evals/cases.jsonl"
PREDICTIONS = "evals/predictions.jsonl"
SAMPLE = "evals/sample.jsonl"
SAVED = ".llm-dev/evaluation.json"
ANSWER_MODES = ("retrieval", "ollama", "fallback", "no_evidence", "model")
METRICS = ("latency_ms", "tokens", "cost_usd")
LIMITS = tuple("max_" + metric for metric in METRICS)
ASSERTIONS = ("equals", "contains", "excludes", "sources", "allowed_modes", *LIMITS)
ID = re.compile(r"[\w.-]{1,64}")
REASONS = {
    "allowed_modes": "응답 경로 불일치",
    "missing": "응답 누락",
    "http": "HTTP 오류",
    "connection": "연결 실패",
    "timeout": "시간 초과",
    "invalid": "잘못된 응답",
    "equals": "정답 불일치",
    "contains": "필수 문구 누락",
    "excludes": "금지 문구 포함",
    "sources": "출처 불일치",
    "max_latency_ms": "지연 한도 초과",
    "max_tokens": "토큰 한도 초과",
    "max_cost_usd": "비용 한도 초과",
    "latency_ms": "지연 측정값 누락",
    "tokens": "토큰 수 누락",
    "cost_usd": "비용 측정값 누락",
}


def _number(value, field: str) -> bool:
    return (
        type(value) in (float, int)
        and 0 <= value <= 10**12
        and (field.removeprefix("max_") != "tokens" or type(value) is int)
    )


def _strings(value) -> bool:
    return (
        isinstance(value, list)
        and all(isinstance(item, str) and item.strip() for item in value)
        and len(set(value)) == len(value)
    )


def _valid_row(row: dict, case: bool) -> bool:
    if (
        not isinstance(row.get("id"), str)
        or not ID.fullmatch(row["id"])
        or redact(row["id"]) != row["id"]
    ):
        return False
    if case:
        if row.keys() - {"id", "input", *ASSERTIONS} or not row.keys() & set(ASSERTIONS):
            return False
        if not isinstance(row.get("input"), str) or not row["input"].strip():
            return False
        if "equals" in row and not isinstance(row["equals"], str):
            return False
        for key in ("contains", "excludes", "allowed_modes"):
            if key in row and (not row[key] or not _strings(row[key])):
                return False
        if any(mode not in ANSWER_MODES for mode in row.get("allowed_modes", [])):
            return False
    elif row.keys() - {"id", "answer", "sources", "mode", *METRICS} or not isinstance(
        row.get("answer"), str
    ):
        return False
    if "mode" in row and row["mode"] not in ANSWER_MODES:
        return False
    if "sources" in row and not _strings(row["sources"]):
        return False
    return all(_number(row[key], key) for key in (LIMITS if case else METRICS) if key in row)


def load_rows(path: Path, *, case: bool = False) -> dict[str, dict]:
    if not path.is_file():
        message = (
            "평가 사례 파일이 없습니다."
            if case
            else "응답 파일이 없습니다. 예시는 --sample을 사용하세요."
        )
        raise ProjectError(f"{message} {path.name}")
    items: dict[str, dict] = {}
    content = decode(read_bytes(path), path.name)
    for number, line in enumerate(content.splitlines(), 1):
        if not line.strip():
            continue
        label = f"{path.name}:{number}"
        row = parse_object(line, label)
        if not _valid_row(row, case):
            raise ProjectError(
                f"{label}의 필드 또는 자료형을 확인하세요. {'사례' if case else '응답'} 형식 오류입니다."
            )
        if row["id"] in items:
            raise ProjectError(f"{label}에서 중복된 id를 발견했습니다.")
        if len(items) >= 1000:
            raise ProjectError("한 번에 1,000개까지 평가할 수 있습니다.")
        items[row["id"]] = row
    if not items:
        raise ProjectError(f"비어 있는 평가 파일입니다. {path.name}")
    return items


def compare(case: dict, result: dict | None, error: str | None = None) -> dict:
    failures = []
    if result is None:
        failures.append(error or "missing")
    else:
        answer = result["answer"]
        folded = answer.casefold()
        if "equals" in case and case["equals"] != answer:
            failures.append("equals")
        if any(term.casefold() not in folded for term in case.get("contains", [])):
            failures.append("contains")
        if any(term.casefold() in folded for term in case.get("excludes", [])):
            failures.append("excludes")
        if "sources" in case and (
            "sources" not in result or set(case["sources"]) != set(result["sources"])
        ):
            failures.append("sources")
        if "allowed_modes" in case and result.get("mode") not in case["allowed_modes"]:
            failures.append("allowed_modes")
        for metric in METRICS:
            limit = "max_" + metric
            if limit in case:
                if metric not in result:
                    failures.append(metric)
                elif result[metric] > case[limit]:
                    failures.append(limit)
    return {
        "id": case["id"],
        "failures": failures,
        "mode": (result or {}).get("mode"),
        **{metric: (result or {}).get(metric) for metric in METRICS},
    }


class LocalEndpoint:
    """Explicit loopback-only POSTs. No proxy discovery, redirects or ambient cookies."""

    def __init__(self, url: str, timeout: float):
        try:
            endpoint = urlsplit(url)
            host = endpoint.hostname
            port = endpoint.port
        except ValueError:
            raise ProjectError("로컬 API 주소가 올바르지 않습니다.") from None
        if (
            endpoint.scheme != "http"
            or host not in ("127.0.0.1", "localhost", "::1")
            or endpoint.username is not None
            or endpoint.password is not None
            or port == 0
            or endpoint.fragment
            or endpoint.query
            or not url.isascii()
            or any(ord(ch) <= 32 or ord(ch) == 127 for ch in url)
        ):
            raise ProjectError(
                "포트와 경로가 있는 로컬 HTTP 주소를 사용하세요. 예) http://127.0.0.1:8000/ask"
            )
        if not 0 < timeout <= 120:
            raise ProjectError("--timeout은 0초 초과 120초 이하여야 합니다.")
        self.host = "127.0.0.1" if host == "localhost" else host
        self.port = port or 80
        self.path = endpoint.path or "/"
        self.timeout = timeout

    def request(self, case: dict) -> dict:
        start = time.monotonic()
        connection = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            headers = {"Content-Type": "application/json", "Accept": "application/json"}
            if key := os.getenv("APP_API_KEY"):
                headers["X-API-Key"] = key
            connection.request(
                "POST", self.path, as_json({"question": case["input"]}).encode(), headers
            )
            response = connection.getresponse()
            if not 200 <= response.status < 300:
                return compare(case, None, "http")
            payload = response.read(512 * 1024 + 1)
            elapsed = round((time.monotonic() - start) * 1000, 2)
            if len(payload) > 512 * 1024:
                return compare(case, None, "invalid")
            obj = parse_object(decode(payload, "API"), "API")
            if "success" in obj:
                if (
                    obj["success"] is not True
                    or obj.get("error") is not None
                    or not isinstance(obj.get("data"), dict)
                ):
                    return compare(case, None, "invalid")
                obj = obj["data"]
            result = {
                k: obj[k] for k in ("answer", "sources", "mode", "tokens", "cost_usd") if k in obj
            }
            result.update(id=case["id"], latency_ms=elapsed)
            if not _valid_row(result, False):
                return compare(case, None, "invalid")
            return compare(case, result)
        except TimeoutError:
            return compare(case, None, "timeout")
        except (OSError, http.client.HTTPException):
            return compare(case, None, "connection")
        except (ValueError, ProjectError):
            return compare(case, None, "invalid")
        finally:
            connection.close()


def summarize(
    rows: list[dict], *, source: str, threshold: int, previous: list[dict] | None = None
) -> dict:
    passed = sum(not row["failures"] for row in rows)
    times = sorted(r["latency_ms"] for r in rows if r["latency_ms"] is not None)
    costs = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    before = {row["id"]: not row["failures"] for row in previous or []}
    regressed = [r["id"] for r in rows if r["failures"] and before.get(r["id"]) is True]
    recovered = [r["id"] for r in rows if not r["failures"] and before.get(r["id"]) is False]
    return {
        "source": source,
        "passed": passed,
        "total": len(rows),
        "fallbacks": sum(row.get("mode") == "fallback" for row in rows),
        "percent": 100 * passed // len(rows),
        "min_pass": threshold,
        "ok": 100 * passed >= threshold * len(rows),
        "p95_ms": times[math.ceil(len(times) * 0.95) - 1] if times else None,
        "cost_usd": round(math.fsum(costs), 10) if len(costs) == len(rows) else None,
        "compared": bool(before),
        "regressed": regressed,
        "recovered": recovered,
        "rows": rows,
    }


def _suite(cases: dict[str, dict]) -> str:
    return digest(as_json(cases, compact=True).encode())


def _read_saved(root: Path) -> bytes | None:
    path = inside(root, SAVED)
    return read_bytes(path) if path.exists() else None


def _load_saved(raw: bytes | None, cases: dict) -> dict | None:
    if raw is None:
        return None
    saved = parse_object(decode(raw, SAVED), SAVED)
    if saved.get("suite") != _suite(cases):
        return None
    rows = saved.get("rows")
    if (
        saved.get("source") not in ("endpoint", "file")
        or not isinstance(saved.get("at"), str)
        or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", saved["at"])
        or not isinstance(rows, list)
        or len(rows) != len(cases)
    ):
        raise ProjectError(f"저장된 평가 형식을 확인하세요. {SAVED}")
    for row, name in zip(rows, cases, strict=True):
        if isinstance(row, dict):
            row.setdefault("mode", None)
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "failures", "mode", *METRICS}
            or row["mode"] not in (*ANSWER_MODES, None)
            or row["id"] != name
            or not _strings(row["failures"])
            or set(row["failures"]) - REASONS.keys()
            or any(row[key] is not None and not _number(row[key], key) for key in METRICS)
        ):
            raise ProjectError(f"저장된 평가 항목이 잘못됐습니다. {SAVED}")
    return saved


def _input(root: Path, filename: str) -> Path:
    """Accept native CLI paths but keep explicit inputs inside the selected project."""
    try:
        relative = (root / filename).relative_to(root).as_posix()
    except ValueError:
        raise ProjectError("입력 파일은 선택한 프로젝트 안에 있어야 합니다.") from None
    return inside(root, relative)


def evaluate(
    root: Path,
    *,
    cases_path: str = CASES,
    predictions: str | None = None,
    sample: bool = False,
    endpoint: str | None = None,
    timeout: float = 10.0,
    threshold: int = 100,
    save: bool = False,
    no_regressions: bool = False,
) -> dict:
    if not 0 <= threshold <= 100:
        raise ProjectError("--min-pass는 0~100 사이여야 합니다.")
    if predictions is not None and _input(root, predictions) == inside(root, SAMPLE):
        sample = True
    if sample and (save or no_regressions):
        raise ProjectError("예시 응답은 기준 결과로 저장하거나 비교할 수 없습니다.")
    cases = load_rows(_input(root, cases_path), case=True)
    before = None if sample else _read_saved(root)
    previous = _load_saved(before, cases)
    if no_regressions and not previous:
        raise ProjectError("같은 사례의 기준 결과가 필요합니다. 먼저 eval --save를 실행하세요.")
    if endpoint is not None:
        client = LocalEndpoint(endpoint, timeout)
        rows = [client.request(case) for case in cases.values()]
        source = "endpoint"
    else:
        source = "sample" if sample else "file"
        results = load_rows(_input(root, SAMPLE if sample else predictions or PREDICTIONS))
        if results.keys() - cases.keys():
            raise ProjectError("평가 사례에 없는 응답 id가 포함되어 있습니다.")
        rows = [compare(case, results.get(key)) for key, case in cases.items()]
    data = summarize(
        rows,
        source=source,
        threshold=threshold,
        previous=previous["rows"] if previous is not None else None,
    )
    if no_regressions and data["regressed"]:
        data["ok"] = False
    data["saved"] = False
    if save and (not no_regressions or data["ok"]):
        path = inside(root, SAVED)
        snapshot = {
            "suite": _suite(cases),
            "source": source,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "rows": rows,
        }
        atomic_write(path, (as_json(snapshot) + "\n").encode(), expected=before)
        data["saved"] = True
    return data


def evaluation_for_dashboard(root: Path, threshold: int) -> dict | None:
    """Use local evidence only. Serving or exporting never calls an endpoint."""
    if not inside(root, CASES).is_file():
        return None
    cases = load_rows(inside(root, CASES), case=True)
    if inside(root, PREDICTIONS).is_file():
        return evaluate(root, threshold=threshold)
    saved = _load_saved(_read_saved(root), cases)
    if saved:
        data = summarize(saved["rows"], source=saved["source"], threshold=threshold)
        data["at"] = saved["at"]
        return data
    if inside(root, SAMPLE).is_file():
        return evaluate(root, threshold=threshold, sample=True)
    return None
