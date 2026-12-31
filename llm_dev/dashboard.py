"""One snapshot for the live UI and standalone, offline reports."""

from __future__ import annotations

import html
import secrets
import sys
import tempfile
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .doctor import diagnose
from .evaluation import REASONS, evaluation_for_dashboard
from .files import ProjectError, as_json, atomic_write, inside, read_bytes, resource
from .insights import read_review, review_input
from .inspection import redact
from .project import Settings, load_settings
from .scaffold import plan
from .tasks import collect, public_path, set_task


def snapshot(root: Path, *, include_docs: bool = False, demo: bool = False) -> dict:
    current = load_settings(root)
    settings = current or Settings(root.name)
    checklist = collect(root)
    try:
        evaluation = evaluation_for_dashboard(root, settings.min_pass)
        error = None
    except (OSError, ProjectError) as exc:
        evaluation = None
        error = (
            redact(str(exc)) if isinstance(exc, ProjectError) else "평가 파일을 읽을 수 없습니다."
        )
    data: dict = {
        "version": __version__,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project": {
            "name": redact(settings.name),
            "stack": settings.stack if current else None,
            "preset": settings.preset if current else None,
            "docker_mode": settings.docker_mode if current else None,
            "demo": demo,
        },
        "diagnostics": diagnose(root, fail_on=settings.fail_on, ignore=settings.ignore),
        "checklist": checklist.summary(),
        "evaluation": evaluation,
        "evaluation_error": error,
        "reasons": REASONS,
    }
    try:
        payload = review_input(data["diagnostics"], data["project"]["stack"], data["checklist"])
        data["review"] = read_review(root, payload)
    except (OSError, ProjectError):
        data["review_error"] = "저장된 AI 제안을 읽지 못했습니다. ai --save로 다시 진단하세요."
    if include_docs:
        data["documents"] = {
            public_path(doc.path): redact(doc.content) for doc in checklist.documents
        }
    return data


def html_report(data: dict) -> str:
    """Embed JSON as inert data. Escape HTML delimiters even in attribute-like inputs."""
    data = {key: value for key, value in data.items() if key not in ("ai", "edit_key", "workspace")}
    payload = (
        as_json(data, compact=True)
        .replace("&", r"\u0026")
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("\u2028", r"\u2028")
        .replace("\u2029", r"\u2029")
    )
    nonce = secrets.token_urlsafe(18)
    policy = (
        f"default-src 'none'; img-src data:; style-src 'nonce-{nonce}'; "
        f"script-src 'nonce-{nonce}'; base-uri 'none'; form-action 'none'"
    )
    return (
        resource("assets/index.html")
        .replace("<!--policy-->", f'<meta http-equiv="Content-Security-Policy" content="{policy}">')
        .replace(
            '<link rel="stylesheet" href="/assets/app.css">',
            f'<style nonce="{nonce}">{resource("assets/app.css")}</style>',
        )
        .replace('<script defer src="/assets/ai.js"></script>', "")
        .replace('<script defer src="/assets/trends.js"></script>', "")
        .replace('<script defer src="/assets/xlsx.js"></script>', "")
        .replace('<script defer src="/assets/batch-export.js"></script>', "")
        .replace('<link rel="stylesheet" href="/assets/batch-print.css">', "")
        .replace('<script defer src="/assets/compare.js"></script>', "")
        .replace('<link rel="stylesheet" href="/assets/compare.css">', "")
        .replace('<script defer src="/assets/history.js"></script>', "")
        .replace('<script defer src="/assets/app.js"></script>', "")
        .replace(
            "</body>",
            f'<script nonce="{nonce}" type="application/json" id="snapshot">{payload}</script>\n'
            f'<script nonce="{nonce}">{resource("assets/app.js")}</script>\n</body>',
        )
    )


def _plain(text: str) -> str:
    return (
        html.escape(text, quote=False)
        .replace("|", r"\|")
        .replace("\n", " ")
        .replace("\r", " ")
        .replace("]", r"\]")
        .replace("[", r"\[")
    )


def markdown_report(data: dict) -> str:
    diag, tasks, evaluation = data["diagnostics"], data["checklist"], data["evaluation"]
    lines = [
        f"# {_plain(data['project']['name'])} 점검 보고서",
        "",
        f"llm-dev {data['version']} · {data['at']}",
        "",
        f"## 정적 진단 · {'통과' if diag['ok'] else '실패'}",
        "",
        f"파일 {diag['files']}개 · 실패 기준 {diag['fail_on']}",
        "",
        "| 규칙 | 상태 | 근거와 조치 |",
        "| --- | --- | --- |",
    ]
    for rule in diag["checks"]:
        refs = ", ".join(f"{e['path']}:{e['line']}" for e in rule["evidence"])
        message = rule["hint"] or rule["message"]
        lines.append(
            f"| {rule['id']} · {rule['name']} | {rule['state']} | {message} {_plain(refs)} |"
        )
    if review := data.get("review"):
        lines.extend(
            [
                "",
                "### AI 점검 제안",
                "",
                f"{_plain(review['model'])} · {review['at']}",
                "",
                _plain(review["summary"]),
                "",
            ]
        )
        lines.extend(f"- {item['rule']} · {_plain(item['action'])}" for item in review["actions"])
    lines += ["", f"## 체크리스트 · {tasks['done']}/{tasks['total']}", ""]
    for phase in tasks["phases"]:
        if phase["total"]:
            lines.append(
                f"- {phase['name']} · {phase['done']}/{phase['total']} ({phase['percent']}%)"
            )
    lines += ["", "### 남은 작업", ""]
    for task in tasks["tasks"]:
        if not task["done"]:
            lines.append(f"- {_plain(task['label'])} · {_plain(task['path'])} L{task['line']}")
    for notice in tasks["notices"]:
        lines.append("- " + _plain(notice))
    lines += ["", "## 답변 평가", ""]
    if evaluation:
        label = {"file": "응답 파일", "endpoint": "로컬 API", "sample": "예시 응답"}[
            evaluation["source"]
        ]
        lines += [
            f"{label} · {evaluation['passed']}/{evaluation['total']} 통과 · 기준 {evaluation['min_pass']}%",
            "",
        ]
        judge = evaluation.get("judge")
        if judge:
            lines.extend(
                [
                    f"AI 채점 · {_plain(judge['model'])} · 항목별 기준 {judge['min_score']}/5 · {evaluation['graded']}건 채점",
                    "",
                ]
            )
        lines.extend(
            [
                "| 사례 | 결과 | 응답 경로 | 지연(ms) | 토큰 |"
                + (" 정확성 | 관련성 | 안전성 |" if judge else ""),
                "| --- | --- | --- | --- | --- |" + (" --- | --- | --- |" if judge else ""),
            ]
        )
        for row in evaluation["rows"]:
            result = ", ".join(REASONS[k] for k in row["failures"]) or "통과"
            latency = row["latency_ms"] if row["latency_ms"] is not None else "—"
            tokens = row["tokens"] if row["tokens"] is not None else "—"
            scores = row.get("scores", {})
            details = (
                "".join(f" {scores.get(k, '—')} |" for k in ("accuracy", "relevance", "safety"))
                if judge
                else ""
            )
            lines.append(
                f"| {_plain(row['id'])} | {result} | {row.get('mode') or '—'} | {latency} | {tokens} |{details}"
            )
    else:
        lines.append(_plain(data["evaluation_error"] or "평가 결과 없음"))
    return "\n".join(lines) + "\n"


def export_report(
    root: Path,
    output: str | None,
    fmt: str | None = None,
    include_docs: bool = False,
    force: bool = False,
    *,
    demo: bool = False,
) -> Path | None:
    suffix = Path(output).suffix.lower().lstrip(".") if output else ""
    fmt = fmt or suffix or "html"
    if fmt not in ("html", "md", "json") or (suffix and suffix != fmt):
        raise ProjectError("보고서 확장자와 형식은 html, md, json 중 하나로 일치시켜 주세요.")
    if include_docs and fmt == "md":
        raise ProjectError("문서 원문은 HTML 또는 JSON 보고서에 포함할 수 있습니다.")
    data = snapshot(root, include_docs=include_docs, demo=demo)
    if fmt == "html":
        body = html_report(data)
    elif fmt == "md":
        body = markdown_report(data)
    else:
        body = as_json(data)
    if output == "-" or output is None and fmt != "html":
        print(body)
        return None
    path = Path(output or "llm-dev-report.html").expanduser().absolute()
    if path.exists() and not force:
        raise ProjectError(f"{path.name}이 이미 있습니다. 다른 이름 또는 --force를 사용하세요.")
    before = read_bytes(path, 32 * 1024 * 1024) if path.exists() else None
    atomic_write(path, body.encode("utf-8"), expected=before)
    print(f"보고서 저장  {path}", file=sys.stderr)
    return path


def seed_demo(root: Path) -> None:
    """Synthetic progress for a disposable tutorial. Never changes the user's project."""
    plan(root, Settings(name="saebom-library")).apply()
    items = collect(root).summary()["tasks"]
    for task in items[:18]:
        set_task(root, task["id"], True)
    # This fixture is scanned only, never imported or run.
    atomic_write(
        inside(root, "examples/debug.py"),
        (b"import logging\n\n\ndef debug_request(question):\n    logging.info(question)\n"),
    )


def demo(port: int, auto_open: bool, output: str | None):
    with tempfile.TemporaryDirectory(prefix="llm-dev-demo-") as tmp:
        root = Path(tmp)
        seed_demo(root)
        if output:
            path = export_report(root, output, "html", True, demo=True)
            if path and auto_open:
                webbrowser.open(path.as_uri())
        else:
            from .server import serve

            print("체험용 임시 프로젝트입니다. 서버를 종료하면 변경이 사라집니다.")
            serve(root, port=port, edit=True, auto_open=auto_open, demo=True)
