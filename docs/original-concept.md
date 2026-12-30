# llm-dev-cli의 출발점

기록일 2026-12-30 · 버전 0.1.0 · 기준 커밋 [13797d6479677ff6e5109b06d00ad23b4ec35d02](https://github.com/DevDooly/llm-dev-cli/tree/13797d6479677ff6e5109b06d00ad23b4ec35d02)

## 해결하려던 문제

새 RAG 서비스에서 첫 질문에 답하는 데 성공하더라도 아직 모르는 것이 많다. 다른 팀의 문서가 검색되지는 않는가? 장애가 난 요청 하나를 추적할 수 있는가? 에이전트가 만든 코드가 어디서 실행되는가? 실험 때보다 비용이 올랐다는 걸 언제 알 수 있는가?

원래의 **LLM Development CLI & Governance Hub**는 매번 사람이 가이드를 복제하고 이런 질문을 기억해야 하는 부담을 줄이려는 도구였다. 프로젝트 안에 사람이 검토할 기준과 AI 코딩 도구가 참고할 규칙을 함께 두고, 구현 중에 터미널에서 점검하며, 작업 현황은 같은 파일을 읽는 웹 화면으로 공유한다. 모델이나 계정을 고르기 전에도 쓸 수 있는 Python CLI였다.

근거는 당시의 [README](https://github.com/DevDooly/llm-dev-cli/blob/13797d6/README.md), [자동화 도구 기획서](https://github.com/DevDooly/llm-dev-cli/blob/13797d6/llm_dev/templates/docs/llm-automation-tool-spec.md), [지식베이스](https://github.com/DevDooly/llm-dev-cli/tree/13797d6/llm_dev/templates/docs), [생성 결과 예시](https://github.com/DevDooly/llm-dev-cli/tree/13797d6/my-rag-service)와 해당 시점의 코드다.

## 당시의 제품 계약

| 접점 | 사용자가 하던 일 | 0.1.0 구현 |
| --- | --- | --- |
| `llm-dev` | 방향키로 작업과 옵션 선택 | Questionary 메뉴와 Rich 출력 |
| `init` | 새 서비스의 개발 기준과 기본 코드 생성 | `docs/llm-development`, `AGENTS.md`, `.cursorrules`, FastAPI 또는 Spring, 선택적 Docker Compose |
| `doctor` | 실제 저장소를 읽어 표준 흔적 점검 | 시크릿, 구조화 로그, 코드 격리, 호출량 제한과 개인정보 처리, 표준 응답의 다섯 검사 |
| `status` | 마크다운 작업 목록의 완료율 확인 | 프로젝트 루트, `docs`, `llm-development`, `docs/llm-development` 바로 아래의 문서별 합계 |
| `view` | 진단과 진행률을 보고 가이드 열기 | FastAPI, 기본 주소 `127.0.0.1:8899`, 어두운 대시보드와 Markdown·Mermaid 뷰어 |

초기화는 `standard`와 `minimal`, `fastapi`·`spring`·`none`, 문서 선택, 규칙 생략을 지원했다. 로컬 EFK는 Elasticsearch·Fluent Bit·Kibana와 Qdrant·Redis·Ollama를 구성했다. `remote_es`는 기존 Elasticsearch에 로그를 전달하고 `vector_only`는 로깅 스택을 생략했다. `none`은 Docker 파일을 만들지 않았다. FastAPI에는 마스킹, 할당량, 로깅, 격리, 대체 호출, 응답 모듈이 있었고 Spring에는 로거와 Logback 설정이 있었다.

## 원안의 여섯 단계

| 단계 | 팀에서 답할 질문 | 근거로 남길 것 |
| --- | --- | --- |
| 0 · 기반 | 호출 전에 지켜야 할 경계는 무엇인가? | 키 관리, 격리, 인증과 호출량 제한, 추적 로그 |
| 1 · 설계 | 프롬프트만으로 충분한가? 검색이나 도구가 필요한가? | 성공 기준, 데이터 범위, 접근 권한, 기술 선택 이유 |
| 2 · 문맥 | 어떤 근거로 어떤 형식의 답을 받아야 하는가? | 프롬프트 버전, 청킹, 출처, 근거 부족 시 응답 |
| 3 · 구현 | AI와 만든 변경을 어떻게 검토하고 되돌리는가? | 작은 변경, 표준 응답, 오류 처리와 격리 검증 |
| 4 · 평가 | 답변과 검색 품질이 나빠졌음을 어떻게 아는가? | 대표 질문, 기대 근거, RAGAS 및 사람 검토, 보안 사례 |
| 5 · 운영 | 실패 원인과 지연, 사용량, 비용을 어떻게 추적하는가? | 요청 식별자, 지표, 알림, 복구 절차 |

## 구현을 읽고 발견한 차이

- 기획서에는 단계별 집계가 있었다. 실제 `status`는 파일별로 집계했다. 일부 템플릿은 가이드 작성 상태를 `[x]`로 표시해 신규 프로젝트에도 완료 건수가 생겼다.
- `init`은 이름이 같은 파일을 교체했다. `--docs foundation,auth`처럼 도움말에 있던 약칭과 실제 파일명이 달라 가이드가 빠지기도 했다.
- `doctor`는 다섯 항목 중 네 개가 통과하면 성공했다. 시크릿 오류 하나가 있어도 종료 코드는 0이었다. 키워드만 있어도 통과하는 검사가 있었고 읽기 실패는 보이지 않았다.
- `view`는 문서명으로 파일을 열었고 외부 CDN에서 렌더러를 받았다. 문서 선택과 공개 범위를 정할 필요가 있었다.
- 마지막 커밋은 RAG 설계, 프롬프트 카탈로그와 평가 가이드를 추가했다. 실제 응답을 사례별로 대조하는 명령은 아직 없었다. 대체 모델 호출은 예시 응답을 돌려줬다.

## 개편에서 이어갈 원칙

1. 프로젝트 파일이 원본이다. 체크리스트는 편집기, CLI, 대시보드에서 같은 상태로 보여야 한다.
2. 사람의 검토, 코드에서 확인한 흔적, 실행해서 얻은 평가 결과를 구분한다. 하나의 점수로 배포 가능 여부를 추론하지 않는다.
3. 첫 실행에 외부 모델, Docker 데몬, 사용자 계정이 필요하지 않아야 한다. 생성될 변경과 충돌을 쓰기 전에 확인할 수 있어야 한다.
4. 기존 저장소에서도 `doctor`와 `status`를 바로 실행할 수 있어야 한다. 실패한 검사는 위치와 다음 행동을 보여주고 자동화에서도 같은 의미를 가져야 한다.

원본은 Git 이력에 남아 있다. `git show 13797d6:llm_dev/commands/doctor.py`로 당시 판정 코드를 읽거나 `git worktree add --detach ../llm-dev-v0 13797d6`로 별도 디렉터리에 재현할 수 있다.
