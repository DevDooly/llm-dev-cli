"""Local run history. Keep only fields used to display or compare completed runs."""

from __future__ import annotations

import re
import secrets
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .evaluation import saved_evaluation, summarize
from .files import Conflict, ProjectError, as_json, digest, parse_object
from .project import load_settings
from .providers import sanitize

LIMIT = 100
KINDS = ("diagnosis", "evaluation")
STALE = "선택한 이력을 찾을 수 없습니다. 이력 목록을 새로고침하세요."
BAD_REQUEST = "이 프로젝트의 같은 종류의 이력에서 실행을 선택하세요."


@dataclass(frozen=True, repr=False)
class Evaluation:
    """The case definitions and judge profile are used for matching, never serialized as-is."""

    result: dict
    cases: dict[str, dict]
    judge: dict | None = None
    no_regressions: bool = False


def _stamp(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1e9, timezone.utc).isoformat(timespec="milliseconds")


def initialize(con: sqlite3.Connection) -> None:
    """Migrate v1.3 aggregate counts exactly once, even after clearing history."""
    if con.execute("PRAGMA user_version").fetchone()[0]:
        return
    with con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("PRAGMA user_version").fetchone()[0]:
            return
        con.execute(
            """CREATE TABLE runs (
                id TEXT PRIMARY KEY, project TEXT NOT NULL, kind TEXT NOT NULL,
                grouping TEXT NOT NULL, summary TEXT NOT NULL, details TEXT NOT NULL
            )"""
        )
        con.execute("CREATE INDEX by_project ON runs(project, kind)")
        for row in con.execute("SELECT id, checked, files, errors, warnings FROM projects"):
            summary = {
                "at": _stamp(row["checked"]),
                "version": "1.3",
                "origin": "legacy",
                "files": row["files"],
                "counts": {"error": row["errors"], "warning": row["warnings"]},
            }
            _insert(con, row["id"], "diagnosis", summary, {"checks": []}, "legacy")
        con.execute("PRAGMA user_version=1")


def _insert(
    con: sqlite3.Connection, project: str, kind: str, summary: dict, details: dict, grouping: str
) -> str:
    key = secrets.token_hex(16)
    con.execute(
        "INSERT INTO runs(id,project,kind,grouping,summary,details) VALUES(?,?,?,?,?,?)",
        (
            key,
            project,
            kind,
            grouping,
            as_json(summary, compact=True),
            as_json(details, compact=True),
        ),
    )
    con.execute(
        """DELETE FROM runs WHERE rowid IN (
            SELECT rowid FROM runs WHERE project=? AND kind=? ORDER BY rowid DESC LIMIT -1 OFFSET ?
        )""",
        (project, kind, LIMIT),
    )
    return key


def _fingerprint(data: object) -> str:
    return digest(as_json(data, compact=True).encode())


def _diagnosis(
    con: sqlite3.Connection, uid: str, common: dict, diag: dict, review: dict | None
) -> str:
    summary = {
        **common,
        **{k: diag[k] for k in ("files", "source_files", "counts", "ok", "fail_on")},
    }
    details: dict = {
        "checks": [
            {k: check[k] for k in ("id", "name", "state", "count", "message", "hint")}
            for check in diag["checks"]
        ],
        # Detect scope changes without storing project paths or ignore patterns.
        "scope": _fingerprint(sorted(diag["ignored_patterns"])),
    }
    if review:
        summary.update(provider=review["provider"], model=review["model"])
        # The review prompt contains only aggregate static checks. Never persist grading feedback.
        details["review"] = {
            "summary": sanitize(review["summary"]),
            "actions": [
                {"rule": a["rule"], "action": sanitize(a["action"])} for a in review["actions"]
            ],
        }
    group = _fingerprint(
        [summary.get("provider"), summary.get("model"), diag["fail_on"], details["scope"]]
    )
    return _insert(con, uid, "diagnosis", summary, details, group)


def _evaluation(uid: str, common: dict, batch: Evaluation) -> tuple[dict, dict, str]:
    result = batch.result
    fields = (
        "source",
        "passed",
        "total",
        "percent",
        "min_pass",
        "ok",
        "fallbacks",
        "p95_ms",
        "cost_usd",
        "graded",
        "means",
        "quality_failed",
    )
    summary = {**common, **{k: result[k] for k in fields if k in result}}
    if batch.no_regressions:
        summary["blocked_regressions"] = len(result["regressed"])
    if batch.judge:
        summary["judge"] = {k: batch.judge[k] for k in ("provider", "model", "min_score", "rubric")}
    rows = []
    signatures = {}
    for row in result["rows"]:
        # In particular, drop feedback: even a redacted explanation can repeat the answer.
        row_fields = ("id", "failures", "scores", "mode", "latency_ms", "tokens", "cost_usd")
        rows.append({k: row[k] for k in row_fields if k in row})
        case = batch.cases[row["id"]]
        signatures[row["id"]] = _fingerprint([uid, sorted(case.items())])
    judge = _fingerprint([uid, sorted((batch.judge or {}).items())])
    group = _fingerprint([judge, result["min_pass"], sorted(signatures.items())])
    details = {"rows": rows, "signatures": signatures, "criteria": judge}
    return summary, details, group


def baseline(root: Path, uid: str, *, details: bool = False) -> dict | None:
    """A read-only comparison option. Never restore a deleted run from the project."""
    try:
        stored = saved_evaluation(root)
        if not stored:
            return None
        saved, cases = stored
        settings = load_settings(root)
        datetime.fromisoformat(saved["at"])
        result = summarize(
            saved["rows"],
            source=saved["source"],
            threshold=settings.min_pass if settings else 100,
            profile=saved.get("judge"),
        )
        summary, body, group = _evaluation(
            uid,
            {"origin": "baseline", "at": saved["at"]},
            Evaluation(result, cases, saved.get("judge")),
        )
        # Detect a rewrite between listing and comparison without disclosing case hashes.
        summary["id"] = "file-" + _fingerprint([uid, summary, group, body["rows"]])[:32]
        return {**summary, **body, "kind": "evaluation"} if details else summary
    except (OSError, ProjectError, ValueError, TypeError, OverflowError, RuntimeError):
        return None


def append(
    con: sqlite3.Connection,
    uid: str,
    origin: str,
    diag: dict | None,
    review: dict | None,
    evaluation: Evaluation | None,
) -> dict[str, str]:
    common = {"at": _stamp(time.time_ns()), "version": __version__, "origin": origin}
    keys = {}
    if diag:
        keys["diagnosis"] = _diagnosis(con, uid, common, diag, review)
    if evaluation and evaluation.result["source"] != "sample":
        keys["evaluation"] = _insert(con, uid, "evaluation", *_evaluation(uid, common, evaluation))
    return keys


def _read(raw: str) -> dict:
    return parse_object(raw, "진단·평가 이력")


def listing(con: sqlite3.Connection, uid: str) -> dict:
    """List just the summaries. Group numbers are local to this list, not content hashes."""
    data: dict = {"limit": LIMIT, "diagnosis": [], "evaluation": []}
    groups: dict[str, int] = {}
    for row in con.execute(
        "SELECT id,kind,grouping,summary FROM runs WHERE project=? ORDER BY rowid DESC", (uid,)
    ):
        group = groups.setdefault(row["grouping"], len(groups))
        data[row["kind"]].append({**_read(row["summary"]), "id": row["id"], "group": group})
    return data


def _get(con: sqlite3.Connection, uid: str, key: str) -> dict:
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
        raise ProjectError(BAD_REQUEST)
    row = con.execute(
        "SELECT kind,summary,details FROM runs WHERE project=? AND id=?", (uid, key)
    ).fetchone()
    if not row:
        raise Conflict(STALE)
    return {**_read(row["summary"]), **_read(row["details"]), "id": key, "kind": row["kind"]}


def _rule_change(before: dict, after: dict) -> str:
    a, b = before["state"], after["state"]
    if a == "skip" and b in ("error", "warning"):
        return "new"
    if a != b and "skip" in (a, b):
        return "scope"
    if a == b:
        if before["count"] == after["count"]:
            return "same"
        return "better" if before["count"] > after["count"] else "worse"
    if b == "pass":
        return "resolved"
    if a == "pass":
        return "new"
    return "worse" if b == "error" else "better"


def _case_change(before: dict, after: dict, same_judge: bool) -> str:
    if not same_judge:
        return "criteria"
    if bool(before["failures"]) != bool(after["failures"]):
        return "regressed" if after["failures"] else "recovered"
    a, b = before.get("scores"), after.get("scores")
    if a and b and a != b:
        if all(a[k] <= b[k] for k in a):
            return "better"
        if all(a[k] >= b[k] for k in a):
            return "worse"
    if before == after:
        return "same"
    if a == b and before["failures"] == after["failures"] and before["mode"] == after["mode"]:
        return "metrics"
    return "changed"


def compare(con: sqlite3.Connection, root: Path, uid: str, current: str, previous: str) -> dict:
    after = _get(con, uid, current)
    if isinstance(previous, str) and re.fullmatch("file-[a-f0-9]{32}", previous):
        before = baseline(root, uid, details=True)
        if not before or before["id"] != previous:
            raise Conflict("프로젝트 기준 파일이 바뀌었습니다. 이력을 새로고침하세요.")
    else:
        before = None if previous == "" else _get(con, uid, previous)
    if before and (current == previous or before["kind"] != after["kind"]):
        raise ProjectError(BAD_REQUEST)
    diagnostic = after["kind"] == "diagnosis"
    field = "checks" if diagnostic else "rows"
    notes = []
    changes = {}
    if before:
        old = {row["id"]: row for row in before[field]}
        new = {row["id"]: row for row in after[field]}
        legacy = "legacy" in (before["origin"], after["origin"])
        if legacy:
            notes.append("v1.3에서 가져온 기록에는 집계만 있어 규칙별 변화는 비교할 수 없습니다.")
        elif diagnostic:
            if before["scope"] != after["scope"]:
                notes.append("검사에서 제외한 경로 조건이 바뀌었습니다.")
            if before["fail_on"] != after["fail_on"]:
                notes.append("진단 실패 기준이 다릅니다. 규칙별 결과도 함께 확인하세요.")
        else:
            if before["criteria"] != after["criteria"]:
                notes.append("채점 모델, 서버 또는 채점 기준이 달라 회귀·회복을 판정하지 않습니다.")
            if before["min_pass"] != after["min_pass"]:
                notes.append("전체 통과율 기준이 다릅니다.")
            if ("blocked_regressions" in before) != ("blocked_regressions" in after):
                notes.append("한 실행에만 새 실패를 허용하지 않는 기준을 적용했습니다.")
            if before["signatures"] != after["signatures"]:
                notes.append(
                    "질문이나 평가 조건이 달라진 사례와 추가·삭제된 사례는 회귀·회복에서 제외합니다."
                )
        if not legacy:
            for key in dict.fromkeys([*new, *old]):
                if key not in old:
                    status = "added"
                elif key not in new:
                    status = "removed"
                elif diagnostic:
                    status = _rule_change(old[key], new[key])
                elif before["signatures"][key] != after["signatures"][key]:
                    status = "case"
                else:
                    status = _case_change(
                        old[key], new[key], before["criteria"] == after["criteria"]
                    )
                changes[key] = status
    for item in (before, after):
        if item:
            for private in ("scope", "criteria", "signatures"):
                item.pop(private, None)
    return {"current": after, "previous": before, "changes": changes, "notes": notes}


def validate_ids(ids: list[str]) -> None:
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= LIMIT
        or not all(isinstance(k, str) and re.fullmatch("[a-f0-9]{32}", k) for k in ids)
        or len(ids) != len(set(ids))
    ):
        raise ProjectError(BAD_REQUEST)


def delete(con: sqlite3.Connection, uid: str, kind: str, ids: list[str]) -> None:
    if kind not in KINDS:
        raise ProjectError(BAD_REQUEST)
    validate_ids(ids)
    # Delete only the exact records the user saw. A stale or foreign ID rolls back the batch.
    for key in ids:
        cursor = con.execute(
            "DELETE FROM runs WHERE project=? AND kind=? AND id=?", (uid, kind, key)
        )
        if cursor.rowcount != 1:
            raise Conflict(STALE)
