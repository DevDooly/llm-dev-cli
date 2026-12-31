# 명령과 설정

프로젝트 명령은 기본적으로 현재 디렉터리를 사용한다. 다른 폴더는 `-d 경로` 또는 `--dir 경로`로 지정한다. 도움말은 `llm-dev 명령 --help`로 볼 수 있다.

Windows와 Mac 배포 실행 파일은 인자가 없으면 `view --choose --open --port 0`으로 시작한다. 터미널 메뉴는 `llm-dev menu`로 연다. Python 패키지와 zipapp은 인자가 없을 때 기존처럼 터미널에서 대화형 메뉴를 열고 파이프에서는 사용법을 출력한다.

## 초기화

```sh
llm-dev init ./demo --preset minimal
llm-dev init --name library --dir ./library --stack spring --docker-mode vector_only
llm-dev init ./service --docs foundation,auth,prompts,eval --no-rules --no-docker
llm-dev init ./service --dry-run --json
```

| 옵션 | 가능한 값과 동작 |
| --- | --- |
| `--name` | 표시할 이름. 생략하면 디렉터리 이름 사용 |
| `--stack` | `fastapi` 기본, `spring`, `none` |
| `--preset` | `standard` 기본, `minimal` |
| `--docs` | 쉼표로 구분한 약칭 또는 파일명. 지정하면 프리셋의 문서 선택을 대체 |
| `--rules`, `--no-rules` | AGENTS.md와 .cursorrules 생성 여부 |
| `--docker-mode` | `local_efk`, `remote_es`, `vector_only`, `none` |
| `--no-docker` | `--docker-mode none`과 동일 |
| `--es-host`, `--es-port` | 원격 모드에서 사용할 스킴 없는 호스트와 포트. 기본 포트 9200 |
| `--dry-run` | 실제 쓰기 없이 생성, 교체, 유지, 동일 파일을 표시 |
| `--force` | 바뀌는 기존 파일을 백업한 뒤 교체. 루트 README.md와 .gitignore는 항상 유지 |

문서 약칭은 `foundation`, `auth`, `docker`, `architecture`, `prompts`, `guidelines`, `agents`, `eval`, `automation`, `logging`, `roadmap`이다. 선택한 문서만 색인에 연결한다. `--docs README.md`는 색인만 만든다. `minimal`에서는 기본적으로 foundation과 guidelines를 선택한다.

### 생성되는 파일

```text
my-service/
├── .llm-dev.json
├── AGENTS.md, .cursorrules
├── docs/llm-development/      개발 가이드와 검토 목록
├── prompts/answer.md          답변용 프롬프트
├── evals/
│   ├── cases.jsonl            고정 질문과 합격 조건
│   └── sample.jsonl           체험용 응답
├── app/, tests/               FastAPI 선택 시
├── pom.xml, src/              Spring 선택 시
├── docker-compose.llm-dev.yml
└── logging/fluent-bit.conf    로그 전달을 선택한 경우
```

프로젝트 전체를 먼저 점검하고 파일마다 임시 파일을 같은 디렉터리에 쓴 뒤 교체한다. 미리 읽은 파일이 바뀌면 충돌을 알린다. 적용 도중 오류가 나면 이번 실행이 쓴 파일 중 그대로 남아 있는 것만 복구한다. 새 디렉터리와 백업은 남을 수 있다. 여러 프로세스가 동시에 쓰는 저장소를 위한 트랜잭션 잠금은 제공하지 않는다.

### 인프라 모드

세 가지 Compose 구성은 모두 Qdrant(6333), Redis(6379), Ollama(11434)를 포함한다. `local_efk`는 Elasticsearch(9200), Fluent Bit(24224), Kibana(5601)를 더한다. `remote_es`는 Fluent Bit만 추가하고 로그를 지정한 원격 Elasticsearch로 전달하도록 설정한다. `none`은 Compose 파일을 생성하지 않는다.

로컬 포트는 127.0.0.1에 바인딩한다. 로컬 Elasticsearch 인증을 끈 개발 예제이므로 공유 서버 배포에는 그대로 사용하지 않는다. 원격 출력은 TLS 검증이 켜져 있다. 실제 연동 전에 신뢰할 CA와 인증 방식을 준비한다. 앱에서 로그를 전달하는 설정, 모델 설치, 벡터 색인 구축은 별도 작업이다. 이미 Ollama를 사용 중이면 포트 중복을 확인하고 필요한 컨테이너만 실행한다.

```sh
docker compose -f docker-compose.llm-dev.yml config -q
docker compose -f docker-compose.llm-dev.yml up -d qdrant redis
docker compose -f docker-compose.llm-dev.yml down
```

## 프로젝트 설정

`.llm-dev.json` 예시다. 이 파일을 관리하지 않는 프로젝트도 `doctor`, `status`, `task`, `eval`, `view`, `report`를 사용할 수 있다.

```json
{
  "name": "library",
  "version": 1,
  "stack": "fastapi",
  "preset": "minimal",
  "docker_mode": "none",
  "rules": true,
  "docs": ["foundation", "guidelines", "eval"],
  "ignore": ["generated/", "archive/*.json"],
  "fail_on": "error",
  "min_pass": 100
}
```

명시한 명령행 옵션이 저장된 설정에 우선한다. 기존 초기화 구성을 바꿀 때는 변경 계획을 검토하고 설정을 직접 편집하거나 `--force`를 명시한다. `ignore`는 진단기에 적용하는 프로젝트 상대 경로 패턴이다. `/`로 디렉터리를 구분하고 `*`는 경로 구분자까지 포함해 일치할 수 있다. 문서 검색 및 평가 입력에는 적용되지 않는다. 실제 인증 정보는 이 파일에 넣지 않는다.

## AI 진단과 채점

```sh
llm-dev ai
llm-dev ai --provider openai --check
llm-dev doctor --ai --provider anthropic --save
llm-dev eval --judge --provider gemini --min-score 4 --save
llm-dev ai --provider ollama --endpoint http://127.0.0.1:8000/ask --save
```

`ai`는 프로젝트 통계를 검토한다. 실제 답변은 `--endpoint`, `--predictions` 또는 `--judge`를 지정할 때 함께 채점한다. 모델로 보낼 정보와 입력할 키, 사내 연결 방법은 [모델 가이드](ai.md)에 정리했다.

## 코드 진단

```sh
llm-dev doctor --verbose
llm-dev doctor --strict --json
llm-dev doctor --format sarif > llm-dev.sarif
```

| ID | 검사 | 문제 발견 시 |
| --- | --- | --- |
| SEC001 | 알려진 키 접두사, 비밀 값 할당과 개인 키 헤더 | 오류 |
| SEC002 | 실제 .env 계열 파일과 예시 파일에 대응하는 제외 규칙 | 오류 |
| RUN001 | Python eval, exec, 동적 셸과 일부 JVM·JS 프로세스 실행 구문 | 오류 |
| RUN002 | Compose의 privileged, 호스트 네트워크와 Docker 소켓 | 오류 |
| PII001 | 원문 질문이나 비밀 값으로 보이는 변수를 로그에 전달 | 경고 |
| PII002 | 서비스 코드에서 마스킹 관련 호출이나 선언의 근거 부족 | 경고 |
| OBS001 | 구조화 출력, 로그 호출 또는 추적 식별자의 근거 부족 | 경고 |
| API001 | success, data, error 공통 응답 객체의 근거 부족 | 경고 |
| API002 | 호출량 제한 코드의 근거 부족 | 경고 |
| API003 | 요청 인증 코드의 근거 부족 | 경고 |
| SCAN001 | 용량, 인코딩, 구문 오류나 접근 실패로 확인하지 못한 파일 | 경고 |

- 기본 실패 조건은 오류 하나 이상이다. `--strict`는 `--fail-on warning`과 같다. `--fail-on error`로 프로젝트의 엄격한 기본값을 명시적으로 바꿀 수 있다.
- Python은 AST를 읽으며 JVM과 JS 계열은 구문 패턴을 사용한다. 코드와 모델을 실행하지 않는다. 게이트웨이에서 처리하는 인증처럼 저장소 밖의 동작은 알 수 없다. 테스트 디렉터리에만 있는 호출은 서비스에 적용한 근거로 사용하지 않는다.
- `pass`는 검사한 패턴의 결과이고 `skip`은 적용 대상을 찾지 못한 상태다. 전체 보안, 규제 준수 또는 배포 적합성을 보장하지 않는다. JSON의 `counts`는 상태별 규칙 수이고 각 규칙의 `count`는 문제 건수다. 위치는 규칙별 최대 40개까지 보관한다.
- 실제 .env 파일은 내용 대신 경로와 .gitignore 패턴을 살핀다. 주석, 일반 경로, 와일드카드, 일부 부정 규칙을 해석한다. Git이 이미 추적하는 파일과 이력은 별도로 확인한다.
- 텍스트 한 파일은 2 MiB, 전체는 10,000개와 128 MiB 범위에서 읽는다. 링크와 .git, .venv, node_modules, build, dist, target 등은 제외한다. 검사 대상과 한계는 [수집 코드](../llm_dev/inspection.py)에서 확인할 수 있다.

## 체크리스트

```sh
llm-dev status --all
llm-dev status --phase 3 --by-file
llm-dev status --json
llm-dev task de86fb4b36 --done
llm-dev task de86fb4b36 --open
```

위 ID는 예시다. `status`에서 현재 문서의 ID를 확인한다. 같은 제목의 작업이 반복되면 등장 순서로 구분한다. 프로젝트 상대 경로, 단계, 작업 문구가 바뀌면 ID도 바뀔 수 있다.

루트, `docs/`, `llm-development/`, `docs/llm-development/` 바로 아래의 UTF-8 Markdown 파일을 읽는다. 최대 256개, 총 16 MiB까지 집계한다. 읽기 실패나 한도 초과는 알림으로 표시한다.

```md
## Day 2 · 프롬프트와 검색
- [x] 출처가 있는 답 확인
- [ ] 근거가 없을 때 답변 보류 확인
```

`Day 0`부터 `Day 5`, `Phase 0`부터 `Phase 5`, `0단계`부터 `5단계`를 제목에서 인식한다. 제목이 없으면 기존 표준 가이드 파일명을 참고한다. 어느 단계에도 해당하지 않으면 기타에 포함한다. 코드 펜스, 주석과 인용문 안의 예시를 제외하고 `-`, `+`, `*`와 숫자 목록의 체크박스를 읽는다.

## 대시보드와 보고서

`llm-dev.exe` 또는 `llm-dev.app`을 더블클릭하면 이 컴퓨터에서 사용 가능한 포트로 서버가 시작되고 기본 브라우저가 열린다. 실행 파일을 둔 폴더는 자동으로 진단하지 않는다.

1. **프로젝트 폴더 선택**을 누르고 운영체제의 선택 창에서 읽을 수 있는 프로젝트 폴더를 고른다. 드라이브 전체와 링크는 제외한다. 일반 프로젝트에도 `init` 없이 사용할 수 있다.
2. **개요**에서 결과를 확인한다. **진단**에 파일별 근거와 조치가 있고 **AI 실행**에서 모델을 연결할 수 있다. 로컬 폴더 선택에는 브라우저로 파일을 업로드하는 단계가 없다.
3. **폴더 변경**으로 새 프로젝트를 연다. 새 진단이 끝나면 같은 서버의 탭들이 새 프로젝트로 전환된다. 입력한 키와 문서 미리보기, 직전 AI 실행 화면이 초기화된다. 취소하거나 진단에 실패하면 기존 상태를 유지한다. AI 작업 중에는 먼저 완료하거나 중단한다.
4. **대시보드 종료**를 누르면 로컬 서버도 종료된다. 더블클릭으로 시작한 서버는 브라우저의 연결 확인 요청이 약 3분간 없으면 진행 중인 작업이 끝난 뒤 자동으로 종료된다.

폴더 선택은 로컬 라이브 화면에서만 제공한다. 외부 접속, 체험용 프로젝트와 내보낸 보고서에서는 폴더를 바꿀 수 없다. `--choose`와 `-d`는 함께 쓸 수 없다. 다른 컴퓨터에서 SSH로 실행한 경우 폴더 선택 창은 서버 쪽에 열린다. 그래픽 환경이 없거나 Python에 Tk가 없으면 `-d`로 경로를 지정한다. Mac은 시스템 폴더 선택 창을 사용한다.

### 실행 이력과 비교

여러 모델로 같은 질문에 답한 실행은 [모델 비교 → 비교 이력](model-comparison.md)에서 별도로 관리한다. **이력 → 모델 비교 이력**에서도 바로 열 수 있다.

로컬 대시보드의 **이력**에서 두 실행을 선택한다. 처음에는 최신 결과와 같은 조건의 직전 실행이 선택된다. 일치하는 과거 실행이 없으면 바로 앞 결과를 보여 준다. 두 화살표 버튼은 기준과 비교 대상을 바꾼다. 작은 그래프는 선택한 실행까지 같은 조건으로 기록한 최근 10건의 추이다. 3건 이상일 때 표시한다.

| 종류 | 이력에 추가하는 동작 | 볼 수 있는 변화 |
| --- | --- | --- |
| 프로젝트 진단 | 프로젝트 열기, **다시 진단**, AI 진단, `doctor`, `doctor --ai`, `ai` | 오류·경고와 통과한 규칙 수, 파일 수, 규칙별 판정과 문제 건수, 실행 당시의 AI 요약·제안 |
| 답변 평가 | **응답 파일 평가**, AI 답변 평가, `eval`, `eval --judge`, `ai --judge` | 통과율, 사례별 실패 종류, 측정값, 정확성·관련성·안전성 점수와 평균 |

자동 새로고침, 보고서 생성, 모델 목록 조회, 연결 확인, `eval --sample`은 이력을 만들지 않는다. 검사를 끝냈지만 기준에 미달한 실행은 기록한다. 모델 요청이 중단되거나 입력 검증에 실패한 실행은 기록하지 않는다. **다시 진단**과 **응답 파일 평가**는 로컬 파일만 읽는다.

**답변 평가**에서 **변경**을 누르면 측정값만 달라진 사례도 보인다. **회귀·회복**은 통과에서 실패로, 또는 실패에서 통과로 바뀐 사례만 표시한다. 사례 ID가 같아도 질문, 참고 정답, 채점 지침이나 고정 조건이 바뀌면 **사례 변경**으로 표시한다. 채점 제공자, 모델, 서버, 채점 방식 또는 최저 점수가 다르면 **기준 변경**으로 표시한다. 두 경우 모두 회귀·회복 집계에서 제외한다. 전체 통과율 기준의 변경은 별도로 알린다.

![코드를 수정한 다음 다시 진단해 RUN001이 오류에서 통과로 바뀐 사례](images/history-diagnosis.png)

프로젝트마다 진단과 평가를 **각각 최근 100회** 보관한다. 최근 목록에서 밀려난 프로젝트도 원래 폴더를 열면 다시 볼 수 있다. v1.3에서 넘어올 때 사용자 저장소에 남은 마지막 진단의 파일 수와 오류·경고 수를 한 번 가져온다. 당시 규칙별 내역은 복원할 수 없다.

이전 버전에서 `--save`로 저장한 `.llm-dev/evaluation.json`도 비교할 수 있다. 현재 `evals/cases.jsonl`과 일치하는 유효한 파일이 있으면 새 평가를 한 뒤 **기준 실행 → 프로젝트 기준 파일**을 선택한다. 이 파일에는 예전 최소 통과율이 없어 현재 프로젝트 설정을 적용한다. 파일은 읽기 전용으로 비교하며 이력에 복제하거나 비교 실행으로 바꿀 수 없다.

**이 실행 삭제**는 비교 중인 실행 한 건을 지운다. **진단 이력 삭제** 또는 **평가 이력 삭제**는 현재 필터와 관계없이 해당 프로젝트의 해당 종류를 모두 지운다. 저장한 연결과 프로젝트 파일은 그대로 남는다.

### 최근 프로젝트

로컬 대시보드에서 프로젝트를 열거나 `doctor`, `doctor --ai`, `ai`로 프로젝트를 진단하면 최근 목록에 추가한다. 시작 화면에 최신 3건을 표시한다. **전체** 또는 **최근 프로젝트**에서 최근 10건과 그보다 오래된 [저장된 연결](ai.md#프로젝트별-연결-저장), [저장한 질문](model-comparison.md#저장한-질문으로-일괄-실행) 또는 [일괄 비교의 상세 기록](model-comparison.md#이전-실행과-비교)이 있는 프로젝트를 볼 수 있다. 자동 새로고침은 순서를 바꾸지 않는다. 목록을 열기만 해서는 이전 폴더를 검사하지 않는다.

항목을 선택하면 다시 진단한다. 폴더를 옮겼거나 같은 위치에 다시 만들었다면 **폴더 변경**에서 직접 열고 설정을 새로 저장한다. 휴지통 버튼으로 해당 프로젝트의 최근 항목, 진단·평가·모델 비교 이력, 저장한 질문과 모범 답변, 연결을 함께 삭제할 수 있다. 이 작업은 프로젝트의 문서나 진단 파일에 영향을 주지 않는다.

프로젝트 경로, 이름, 최근 시각과 검사 집계, 사용자가 저장한 질문과 모범 답변 원문, 일괄 비교의 실제 답변과 채점 근거를 포함한 실행 이력, 키를 제외한 모델 연결 정보는 사용자별 `projects.sqlite3`에 보관한다. 위치는 Windows의 `%LOCALAPPDATA%\llm-dev`, Mac의 `~/Library/Application Support/llm-dev`, Linux의 `$XDG_STATE_HOME/llm-dev` 또는 `~/.local/state/llm-dev`다. `LLM_DEV_STATE_DIR`에 사용자 전용 절대 경로를 지정해 테스트 환경을 분리할 수 있다. 이 파일에는 API 키 원문이 없다. 키까지 지우려면 대시보드에서 먼저 연결을 삭제한다. 기록과 연결 정보는 외부 접속, 체험 화면, JSON·HTML 내보내기에 포함되지 않는다. [일괄 비교의 Excel·PDF 내보내기](model-comparison.md#excel과-pdf로-내보내기)는 선택한 기록의 원문을 포함할 수 있다.

```sh
llm-dev view --choose --open --port 0
llm-dev view --choose --edit --open
llm-dev view -d "./my service" --open
llm-dev view --open
llm-dev view --edit --port 8899
llm-dev view --open --ca-file corp-ca.pem
llm-dev demo -o demo.html
llm-dev report -o review.html
llm-dev report -o review.md
llm-dev report --json
llm-dev report --include-docs -o internal.html
```

- 서버는 루프백 읽기 전용이 기본이다. `--port 0`이면 사용 가능한 포트를 배정한다. 보이는 탭에서 주기적으로 상태를 갱신한다. 서버가 평가 API를 자동 호출하지 않는다.
- 편집기나 상위 프로세스에서 서버를 실행한다면 `--stop-on-eof`로 표준 입력 파이프를 닫을 때 서버를 함께 종료할 수 있다. 기본 종료 키는 Ctrl+C다.
- 로컬의 [AI 실행 탭](ai.md#웹-대시보드에서-실행하기)에서 키와 모델을 선택해 진단과 실제 답변 평가를 실행한다. 사내 HTTPS 호환 모델의 추가 CA를 신뢰하려면 `--ca-file`에 PEM 파일을 지정한다.
- `--edit`는 루프백에서만 가능하다. 체크박스 수정과 사용자가 선택한 AI 결과 저장을 허용한다. 체크박스 요청에는 출처, 세션 키, 문서 버전이 필요하다. 다른 편집기에서 저장했다면 새로고침한다. Markdown 파일의 UTF-8 BOM과 기존 줄바꿈을 유지한다.
- 외부 IPv4 주소 또는 `--host 0.0.0.0`을 쓰려면 공백 없는 ASCII 문자 16개 이상의 충분히 무작위인 값을 `LLM_DEV_VIEW_TOKEN` 환경변수로 지정한다. 첫 화면에서 토큰을 입력한다. 외부 모드는 읽기 전용이며 HTTP 자체는 암호화하지 않는다. 신뢰할 수 있는 터널이나 TLS 종단을 사용한다. 일반 공유에는 오프라인 보고서가 간단하다.
- 보고서 파일 확장자에 맞춰 HTML, MD, JSON을 선택한다. HTML 기본 경로는 현재 작업 폴더의 `llm-dev-report.html`이다. `--format md` 또는 `--json`만 지정하면 표준 출력으로 보낸다. 같은 이름의 파일은 `--force`로 교체할 수 있다.
- 기본 보고서에는 제목, 체크리스트 문구, 파일명과 진단·평가 요약이 포함된다. `--include-docs`는 HTML과 JSON에 Markdown 본문도 포함한다. 알려진 일부 키 패턴을 가리지만 임의의 개인정보까지 제거하지는 않는다.

## 종료 코드

| 값 | 의미 |
| --- | --- |
| 0 | 성공 또는 설정한 검사 기준 통과 |
| 1 | 진단·평가 기준 미달, 작업 충돌 |
| 2 | 잘못된 옵션, 파일, 설정 또는 실행 환경 오류 |
| 130 | CLI 작업을 Ctrl+C로 중단 |

`report`는 보고서 생성 성공 여부를 반환한다. CI에서 판정에는 `doctor`와 `eval`의 종료 코드를 사용한다.
