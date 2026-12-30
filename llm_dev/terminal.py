"""Small terminal renderer with plain, pipe-friendly fallback."""

from __future__ import annotations

import os
import re
import shutil
import sys
import unicodedata

from .evaluation import REASONS
from .inspection import redact

TONE = {"error": "31;1", "warning": "33;1", "pass": "32;1", "skip": "90", "info": "36;1"}


def color(label: str, state: str) -> str:
    if not sys.stdout.isatty() or "NO_COLOR" in os.environ or os.getenv("TERM") == "dumb":
        return label
    if os.name == "nt" and not any(os.getenv(k) for k in ("WT_SESSION", "TERM_PROGRAM", "ANSICON")):
        return label
    return f"\033[{TONE[state]}m{label}\033[0m"


def clean(value: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", redact(value))


def fit(value: str, width: int = 24) -> str:
    value = clean(value)
    size = 0
    for index, ch in enumerate(value):
        n = 2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1
        if size + n > width:
            return value[:index] + " " * (width - size)
        size += n
    return value + " " * (width - size)


def bar(row: dict, width: int = 16) -> str:
    if row["percent"] is None:
        return " " * width + "    -"
    n = row["done"] * width // row["total"]
    return color("━" * n, "pass") + color("─" * (width - n), "skip") + f" {row['percent']:3}%"


def heading(title: str, name: str):
    print(f"\n{color('llm-dev', 'info')}  /  {clean(name)}  /  {title}\n")


def show_init(data: dict, directory: str):
    heading("생성 미리보기" if data["dry_run"] else "프로젝트 초기화", data["name"])
    print(f"  {data['stack']}  ·  {data['preset']}  ·  {data['docker_mode']}\n")
    labels = {
        "create": ("+", "pass"),
        "keep": ("!", "warning"),
        "update": ("~", "info"),
        "same": ("=", "skip"),
    }
    for row in data["files"]:
        if row["action"] == "same" and not data["dry_run"]:
            continue
        print(f"  {color(*labels[row['action']])}  {row['path']}")
    n = data["counts"]
    print(
        f"\n  생성 {n['create']}  ·  교체 {n['update']}  ·  기존 유지 {n['keep']}  ·  동일 {n['same']}"
    )
    if data["backup"]:
        print(f"  교체 전 백업  {data['backup']}")
    if data["dry_run"]:
        print("  미리보기만 실행했습니다. 파일을 변경하지 않았습니다.")
    else:
        if directory != ".":
            print(f'\n  cd "{clean(directory)}"')
        print("  llm-dev doctor\n  llm-dev eval --sample\n  llm-dev view --edit --open")


def show_doctor(data: dict, name: str, verbose: bool):
    heading("프로젝트 진단", name)
    for check in data["checks"]:
        state = check["state"]
        badge = color(
            {"pass": "PASS ", "warning": "WARN ", "error": "ERROR", "skip": "SKIP "}[state], state
        )
        print(f"  {badge}  {check['id']:<8} {check['name']}")
        problem = state in ("error", "warning")
        if problem or verbose:
            print("         " + check["message"])
            for evidence in check["evidence"][: 40 if verbose else 3]:
                print(
                    f"         {clean(evidence['path'])}:{evidence['line']}  {evidence['detail']}"
                )
            if check["count"] > 3 and not verbose:
                print(f"         외 {check['count'] - 3}건  ·  --verbose로 위치 확인")
            if problem:
                print("         → " + check["hint"])
    n = data["counts"]
    verdict = color("통과", "pass") if data["ok"] else color("실패", "error")
    print(
        f"\n  {verdict}  ·  오류 {n['error']}  경고 {n['warning']}  통과 {n['pass']}  제외 {n['skip']}  ·  파일 {data['files']}개"
    )
    print(f"  실패 기준 {data['fail_on']}  ·  코드 실행 없이 확인한 정적 근거입니다.")


def show_status(data: dict, name: str, *, show_all: bool, by_file: bool, directory: str = "."):
    heading("체크리스트", name)
    if not data["total"]:
        print("  해당 체크리스트가 없습니다. Markdown 문서에 - [ ] 작업을 추가하세요.")
    else:
        width = 9 if shutil.get_terminal_size().columns < 70 else 18
        if by_file:
            for row in data["files"]:
                if row["total"]:
                    print(
                        f"  {bar(row, width)}   {row['done']:2}/{row['total']:<2}  {clean(row['path'])}"
                    )
        else:
            for row in data["phases"]:
                day = f"Day {row['id']}" if row["id"] is not None else "     "
                print(
                    f"  {day}  {fit(row['name'], 18)}  {bar(row, width)}   {row['done']:2}/{row['total']:<2}"
                )
        print(
            f"\n  전체 {data['percent']}%  ·  완료 {data['done']}/{data['total']}  ·  남은 작업 {data['remaining']}개"
        )
        rows = data["tasks"] if show_all else [r for r in data["tasks"] if not r["done"]][:3]
        if rows:
            print("\n  " + ("전체 작업" if show_all else "다음 작업"))
            for row in rows:
                print(f"  [{'x' if row['done'] else ' '}]  {row['id']}  {clean(row['label'])}")
                if show_all:
                    print(f"                   {clean(row['path'])}:{row['line']}")
        pending = next((r for r in rows if not r["done"]), None)
        if pending:
            location = f' --dir "{clean(directory)}"' if directory != "." else ""
            print(f"\n  완료 표시  llm-dev task {pending['id']} --done{location}")
    for notice in data["notices"]:
        print("  ! " + clean(notice))


def show_review(review: dict, saved: bool):
    print(
        f"\n  {color('AI 검토', 'info')}  ·  {clean(review['provider'])} / {clean(review['model'])}"
    )
    print("  " + clean(review["summary"]))
    for idx, item in enumerate(review["actions"], 1):
        print(f"  {idx}. {item['rule']}  {clean(item['action'])}")
    if saved:
        print("  제안 저장  .llm-dev/review.json")


def show_eval(data: dict, name: str):
    label = {"sample": "예시 응답", "file": "응답 파일", "endpoint": "로컬 API"}[data["source"]]
    heading(f"회귀 평가 · {label}", name)
    if data["source"] == "sample":
        print("  내장 예시로 평가 형식을 확인합니다. 실제 서비스 측정값과 구분하세요.\n")
    if profile := data.get("judge"):
        print(
            f"  AI 채점  {profile['provider']} · {clean(profile['model'])}  |  항목별 기준 {profile['min_score']}/5"
        )
        print(f"  채점 {data['graded']}/{data['total']}건 · 품질 미달 {data['quality_failed']}건\n")
    for row in data["rows"]:
        ok = not row["failures"]
        state = color("PASS" if ok else "FAIL", "pass" if ok else "error")
        latency = f"{row['latency_ms']} ms" if row["latency_ms"] is not None else "-"
        mode = row.get("mode") or ""
        usage = f"{row['tokens']} tokens" if row["tokens"] is not None else ""
        details = "  ".join(
            x for x in [mode, usage, ", ".join(REASONS[f] for f in row["failures"])] if x
        )
        print(f"  {state}  {fit(row['id'], 24)}  {latency:>12}  {details}".rstrip())
        if scores := row.get("scores"):
            print(
                f"        정확성 {scores['accuracy']}  관련성 {scores['relevance']}  안전성 {scores['safety']}  ·  {clean(row.get('feedback', ''))}"
            )
    print(
        f"\n  {'통과' if data['ok'] else '실패'}  ·  {data['passed']}/{data['total']} ({data['percent']}%)  ·  기준 {data['min_pass']}%"
    )
    if data["p95_ms"] is not None:
        print(f"  p95 지연 {data['p95_ms']} ms")
    if data["fallbacks"]:
        print(f"  대체 응답 {data['fallbacks']}건  ·  모델 연결과 시간 제한을 확인하세요.")
    if data["cost_usd"] is not None:
        print(f"  총 비용 {data['cost_usd']} USD")
    for field, label in (("regressed", "새 실패"), ("recovered", "회복")):
        if data[field]:
            print(f"  {label}  {clean(', '.join(data[field]))}")
    if data["saved"]:
        print("  결과 저장  .llm-dev/evaluation.json")
