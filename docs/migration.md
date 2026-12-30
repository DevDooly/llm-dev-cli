# 0.1.0 프로젝트에서 1.0으로

기존 가이드와 코드는 그대로 둔 상태에서 진단과 진행률부터 확인할 수 있다. 기존 버전의 작업 완료 표시는 자동으로 바꾸지 않는다. 새 템플릿을 비교하려면 옆 폴더에 만든다.

```sh
llm-dev doctor -d ./my-rag-service --verbose
llm-dev status -d ./my-rag-service --by-file
llm-dev init ./v1-reference --stack fastapi
llm-dev init ./my-rag-service --stack none --no-docker --no-rules --dry-run
```

마지막 명령의 결과에서 `+`는 새 파일, `=`는 내용이 같은 파일, `!`는 유지하는 파일, `~`는 명시적으로 교체하는 파일이다. 개발 중인 저장소라면 먼저 필요한 문서와 평가 사례만 고른다.

```sh
llm-dev init ./my-rag-service --stack none --no-docker --no-rules --docs eval,prompts
```

이 경우에도 프로젝트 설정, 예시 프롬프트와 평가 파일이 생성된다. README와 .gitignore가 이미 있으면 유지한다. 기존 .gitignore에 `.env`, `.env.*`, `!.env.example`, `.llm-dev/`, `evals/predictions*.jsonl`을 검토해 추가한다.

## 달라지는 동작

| 항목 | 0.1.0 | 1.0 |
| --- | --- | --- |
| 진입점 | `llm-dev`, Python 파일 직접 실행 | `llm-dev`, `python -m llm_dev`, 빌드한 pyz와 실행 파일 |
| 초기화 | 같은 이름에 새 내용 복사 | 기본 유지. `--force` 사용 시 교체 전 백업 |
| 문서 지정 | 일부 축약 이름이 빠질 수 있음 | 약칭과 정확한 파일명 지원. 알 수 없는 이름은 쓰기 전에 거절 |
| 새 프로젝트 진행률 | 가이드 자체의 완료 항목이 섞임 | 사람의 확인 전 0개, 문서별·단계별 표시 |
| 진단 | 통과율 80% 이상이면 성공 | 오류 한 건에 실패. `--strict`에서는 경고도 실패 |
| 백엔드 | FastAPI 유틸리티와 Spring 로깅 설정 | 실행 가능한 두 HTTP 앱, 단위 테스트와 공통 평가 사례 |
| 웹 화면 | 원격 라이브러리로 Markdown과 Mermaid 렌더링 | 외부 요청 없는 Markdown 뷰어. Mermaid 블록은 원문 코드로 표시 |
| 외부 접속 | `--host 0.0.0.0` | 명시적 바인딩과 토큰이 필요한 읽기 전용 모드 |
| 예제 | 생성 결과를 저장소에 복제 | `llm-dev demo --open`으로 임시 프로젝트를 만들어 실행 |
| 설치 | setup.py와 requirements.txt | pyproject.toml로 패키징. CLI의 필수 외부 의존성 없음 |

새 API 샘플은 기존 `src/core` 모듈을 가져오지 않는다. FastAPI의 `app/` 또는 Spring의 `src/main/java/dev/llm/starter/`를 참고해 필요한 코드만 검토해 통합한다. 에이전트가 만든 코드를 실행하는 기능은 기본 샘플에 넣지 않았다. 실행 환경의 격리 기준은 `llm-docker-and-sandbox.md`에서 다룬다.

## 원본 보존과 복구

개편 전 기준은 [13797d6](https://github.com/DevDooly/llm-dev-cli/tree/13797d6)이다. Git 이력이 있는 저장소에서 두 버전을 나란히 볼 수 있다.

```sh
git worktree add --detach ../llm-dev-v0 13797d6
```

`init --force`를 실행했다면 출력된 `.llm-dev/backups/날짜-식별자/` 아래에 교체 직전 파일이 원래 상대 경로로 보관된다. 필요한 파일만 비교해서 복원한다. 최신 템플릿을 적용해도 이전 구성에서 더 이상 쓰지 않는 파일을 자동 삭제하지 않는다.

## 자동화 이전

`doctor`를 점수 문자열로 파싱하던 작업은 `--json`의 `ok`, `counts`, `checks`를 사용한다. 기존 `/api/diagnostics`와 `/api/tasks` 주소는 남아 있지만 응답 필드는 새 JSON 구조를 따른다. `/api/doc?path=docs/llm-development/README.md`처럼 문서의 프로젝트 상대 경로를 명시한다. 원격 대시보드를 운영 중이라면 [접속 범위](cli.md#대시보드와-보고서)를 먼저 확인한다.
