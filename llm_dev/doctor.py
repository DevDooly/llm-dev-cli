"""Translate static evidence into the same verdict for terminal, SARIF and web."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from . import __version__
from .inspection import Evidence, inspect


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    signals: tuple[str, ...]
    severity: str
    problem: str
    hint: str
    scope: str = "always"
    required: bool = False


RULES = (
    Rule(
        "SEC001",
        "비밀 값 하드코딩",
        ("credential",),
        "error",
        "인증 정보로 보이는 문자열을 발견했습니다.",
        "노출된 값은 폐기하고 환경변수나 비밀 저장소로 옮긴 뒤 Git 이력을 검토하세요.",
    ),
    Rule(
        "SEC002",
        "환경 파일 보호",
        ("env",),
        "error",
        ".env 파일을 제외하는 규칙이 없습니다.",
        ".gitignore에 .env와 .env.*를 추가하고 !.env.example을 허용하세요. 추적 중인 파일도 확인하세요.",
        "env",
    ),
    Rule(
        "RUN001",
        "코드와 셸 실행",
        ("exec",),
        "error",
        "직접 코드 실행 또는 셸 호출을 검토해야 합니다.",
        "처리할 동작을 명시적으로 제한하고 신뢰할 수 없는 코드는 격리된 워커에서 처리하세요.",
        "code",
    ),
    Rule(
        "RUN002",
        "컨테이너 권한",
        ("container",),
        "error",
        "호스트의 권한이나 자원을 공유하는 설정이 있습니다.",
        "privileged, 호스트 네트워크, Docker 소켓 연결의 필요성을 검토하고 불필요한 권한을 제거하세요.",
        "docker",
    ),
    Rule(
        "PII001",
        "로그 속 원문",
        ("raw",),
        "warning",
        "로그 호출에서 질문 또는 비밀 값으로 보이는 변수를 발견했습니다.",
        "질문과 인증 정보를 제외하고 추적 ID, 지연 시간, 토큰 수처럼 필요한 항목만 남기세요.",
        "code",
    ),
    Rule(
        "PII002",
        "개인정보 마스킹",
        ("mask",),
        "warning",
        "개인정보 처리 코드의 근거가 부족합니다.",
        "모델 입력과 로그 저장 전에 개인정보 필터를 적용하고 가상 데이터로 결과를 검증하세요.",
        "service",
        True,
    ),
    Rule(
        "OBS001",
        "구조화 로그와 추적 ID",
        ("structured", "log", "trace"),
        "warning",
        "구조화 출력, 로그 호출, 요청 식별자 중 일부를 찾지 못했습니다.",
        "같은 요청의 검색과 모델 호출 로그를 trace_id 또는 request_id로 연결하세요.",
        "service",
        True,
    ),
    Rule(
        "API001",
        "표준 응답 형식",
        ("schema",),
        "warning",
        "공통 응답 객체를 찾지 못했습니다.",
        "성공과 실패 응답을 success, data, error 필드로 통일하고 계약 테스트를 추가하세요.",
        "api",
        True,
    ),
    Rule(
        "API002",
        "호출량 제한",
        ("limit",),
        "warning",
        "호출량 제한 코드의 근거가 부족합니다.",
        "모델 호출 전에 요청 또는 토큰 예산을 검사하고 한도 초과 시 429를 반환하세요.",
        "api",
        True,
    ),
    Rule(
        "API003",
        "요청 인증",
        ("auth",),
        "warning",
        "인증 코드의 근거가 부족합니다.",
        "서버에서 호출자를 확인하세요. 게이트웨이에서 인증한다면 거부되는 요청을 별도로 테스트하세요.",
        "api",
        True,
    ),
    Rule(
        "SCAN001",
        "검사 범위",
        ("scan",),
        "warning",
        "읽기 제한이나 구문 오류로 일부 파일의 확인이 끝나지 않았습니다.",
        "표시된 파일의 인코딩, 권한, 크기 또는 구문을 확인한 뒤 다시 실행하세요.",
    ),
)


def _result(rule: Rule, facts: Evidence) -> dict:
    applicable = {
        "always": True,
        "code": facts.source_files > 0,
        "api": facts.has_api,
        "service": facts.has_api or facts.has_model,
        "docker": facts.has_containers,
        "env": bool(facts.environments),
    }[rule.scope]
    matches = [facts.counts[key] for key in rule.signals]
    issue = not all(matches) if rule.required else any(matches)
    evidence = [
        location
        for key in rule.signals
        for location in facts.hits[key][: (1 if rule.required else 40)]
    ]
    if not applicable:
        state, message, evidence = "skip", "이 프로젝트에서 검사 대상을 찾지 못했습니다.", []
    elif issue:
        state, message = rule.severity, rule.problem
    elif rule.required:
        state, message = "pass", "관련 코드의 정적 근거를 찾았습니다."
    elif rule.id == "SCAN001":
        state, message = "pass", f"대상 파일 {facts.files}개를 읽었습니다."
    else:
        state, message = "pass", "검사 범위에서 해당 패턴이 발견되지 않았습니다."
    return {
        "id": rule.id,
        "name": rule.name,
        "state": state,
        "message": message,
        "hint": rule.hint if state in ("warning", "error") else "",
        "evidence": evidence,
        "count": (1 if rule.required else sum(matches)) if issue and applicable else 0,
    }


def diagnose(root: Path, *, fail_on: str = "error", ignore: tuple[str, ...] = ()) -> dict:
    facts = inspect(root, ignore)
    checks = [_result(r, facts) for r in RULES]
    counts = {s: sum(r["state"] == s for r in checks) for s in ("error", "warning", "pass", "skip")}
    return {
        "files": facts.files,
        "source_files": facts.source_files,
        "skipped_links": facts.skipped_links,
        "ignored_patterns": list(ignore),
        "fail_on": fail_on,
        "ok": not counts["error"] and not (fail_on == "warning" and counts["warning"]),
        "counts": counts,
        "checks": checks,
    }


def sarif(report: dict) -> dict:
    rules = [
        {
            "id": rule.id,
            "shortDescription": {"text": rule.name},
            "help": {"text": rule.hint},
            "defaultConfiguration": {"level": rule.severity},
        }
        for rule in RULES
    ]
    results = []
    for check in report["checks"]:
        if check["state"] not in ("error", "warning"):
            continue
        # Missing project-level signals have no fabricated source-code location.
        locations = check["evidence"] if check["id"] not in {"OBS001", "SEC002"} else []
        for evidence in locations or [None]:
            item = {
                "ruleId": check["id"],
                "level": check["state"],
                "message": {"text": check["message"] + " " + check["hint"]},
            }
            if evidence:
                item["locations"] = [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": quote(evidence["path"], safe="/")},
                            "region": {"startLine": evidence["line"]},
                        }
                    }
                ]
            results.append(item)
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {"driver": {"name": "llm-dev", "version": __version__, "rules": rules}},
                "results": results,
            }
        ],
    }
