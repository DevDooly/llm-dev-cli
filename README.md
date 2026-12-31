# llm-dev

LLM 프로젝트에 필요한 개발 가이드와 실행 가능한 API를 만들고, 코드 점검과 답변 회귀 테스트를 같은 폴더에서 실행하는 도구입니다. 체크리스트는 Markdown에, 검증 사례는 JSONL에 남습니다. 터미널과 웹 대시보드가 이 파일들을 함께 읽습니다.

**Python 3.10+ · 외부 런타임 패키지 0개 · Windows, Linux, macOS에서 사용할 수 있는 Python CLI**

![llm-dev의 새봄도서관 체험 화면. 진행률, 진단 경고, 다음 작업, 예시 답변 지연을 보여 줍니다.](docs/images/overview.png)

## 설치 없이 시작하기

| 환경 | v1.6.0 다운로드 | 실행 방법 |
| --- | --- | --- |
| Windows x64 | [llm-dev.exe](https://github.com/DevDooly/llm-dev-cli/releases/download/v1.6.0/llm-dev.exe) | 파일을 더블클릭합니다. PowerShell에서도 같은 파일로 CLI 명령을 실행할 수 있습니다. |
| Mac (Apple Silicon) | [llm-dev.app 압축본](https://github.com/DevDooly/llm-dev-cli/releases/download/v1.6.0/llm-dev-macos-arm64.zip) | ZIP을 풀고 Finder에서 `llm-dev.app`을 더블클릭합니다. |
| Mac 터미널 (Apple Silicon) | [CLI 압축본](https://github.com/DevDooly/llm-dev-cli/releases/download/v1.6.0/llm-dev-macos-arm64.tar.gz) | `tar -xzf llm-dev-macos-arm64.tar.gz`로 푼 뒤 `./llm-dev --help`를 실행합니다. |

1. 기본 브라우저가 열리면 **프로젝트 폴더 선택**을 누릅니다. 실행 파일을 프로젝트 안으로 옮길 필요가 없습니다.
2. 운영체제의 폴더 선택 창에서 프로젝트 최상위 폴더를 엽니다. **개요**에 코드 진단과 체크리스트가 표시됩니다. 정적 진단은 초기화나 API 키 없이 실행됩니다.
3. **진단**에서 문제 위치를 확인하거나 **AI 실행**에서 모델을 연결해 개선 제안과 답변 품질 점수를 확인하세요.
4. 다음부터는 시작 화면의 **최근 진단한 프로젝트**나 이름 옆의 **최근 프로젝트**에서 선택하면 다시 진단합니다. 다른 폴더는 **폴더 변경**으로 엽니다.
5. **이력**에서 **프로젝트 진단** 또는 **답변 평가**를 고르면 이전 실행과 비교할 수 있습니다.
6. **모델 비교**에서 질문 하나를 입력하거나 프로젝트에 저장한 질문을 한 번에 실행해 모델별 답변 품질, 응답 시간과 비용을 비교하세요.

![프로젝트 폴더 선택과 최근 진단 시각, 오류와 경고 수, AI 설정 저장 여부](docs/images/project-picker.png)

더블클릭으로 시작하면 프로젝트 파일은 읽기 전용입니다. 저장한 질문과 모범 답변, 진단·평가·모델 비교 이력과 연결 정보는 이 컴퓨터의 사용자 계정에만 남습니다. [기록 관리와 삭제 방법](docs/cli.md#최근-프로젝트)을 확인하세요. Windows 파일에는 코드 서명이 없고 Mac 앱은 임시 서명으로 빌드해 Apple 공증을 받지 않았습니다. [릴리스와 SHA256SUMS](https://github.com/DevDooly/llm-dev-cli/releases/tag/v1.6.0)를 확인하세요.

## 저장한 질문으로 일괄 비교하기

1. **모델 비교 → 저장한 질문 · 일괄 실행**에서 **질문과 모범 답변 추가**를 누릅니다. 표에서 질문과 모범 답변 두 열을 복사했다면 **여러 개 붙여넣기**로 한꺼번에 저장할 수 있습니다.
2. 전체 또는 일부 문항을 선택하고 답변 모델 2~6개와 공통 채점 모델을 고릅니다. 전송 대상과 최대 호출 횟수를 확인하고 **일괄 실행**을 누릅니다.
3. **평균 품질**, **평균 응답 시간**, **총비용**을 눌러 정렬하세요. 아래에서 질문별로 모범 답변, 실제 답변과 채점 근거를 확인할 수 있습니다.

![설명용 모델 3개에 질문 3개를 실행한 결과 표와 모델별 생성비·채점비](docs/images/batch-comparison.png)

위 화면은 모의 응답과 예시 단가를 사용했습니다. 총비용에는 해당 모델의 답변 생성비와 그 답변을 채점한 비용이 포함됩니다. [계산 방식과 저장 범위](docs/model-comparison.md#저장한-질문으로-일괄-실행)를 확인하세요.

## 같은 질문으로 모델 비교하기

1. 프로젝트를 열고 **모델 비교 → 목록 불러오기**에서 답변을 생성할 모델 2~6개를 선택합니다. **다른 연결 추가**로 OpenAI, Claude, Gemini, 로컬 Ollama와 OpenAI 호환 사내 모델을 함께 쓸 수 있습니다.
2. 질문을 입력하고 **공통 채점 모델**을 고릅니다. 참고 정답은 채점할 때만 사용합니다. 모델별 단가와 전송 대상을 확인한 뒤 **비교 실행**을 누르세요. 생성과 채점 모두 요금이 발생할 수 있습니다.
3. **품질**, **응답 시간**, **생성 비용**을 눌러 정렬하고 아래의 실제 답변과 채점 근거를 비교하세요. **비교 이력**에서 프로젝트별 최근 100회의 측정값을 다시 볼 수 있습니다.

![설명용 도서관 모델 두 개의 답변, 품질 점수, 응답 속도와 예상 비용을 비교한 대시보드](docs/images/model-comparison.png)

화면의 모델과 단가는 설명용입니다. 과금 정보가 부족하면 **미확인**으로 표시합니다. 사용량이 있으면 **단가로 다시 계산**으로 모델 호출 없이 비용을 검토할 수 있습니다. [채점 방식과 비용 계산 기준](docs/model-comparison.md)을 확인하세요.

## 먼저 체험하기

저장소 루트에서 다음 명령을 실행하세요. API 키나 Docker 없이 임시 프로젝트를 엽니다. 체크박스를 누르면 문서가 바뀌고, 서버를 종료하면 체험용 변경도 사라집니다.

```sh
python -m llm_dev demo --open
```

서버 없이 보려면 `python -m llm_dev demo -o demo.html`을 실행하세요. 빌드된 Windows 실행 파일이 있다면 `.\dist\llm-dev.exe demo --open`으로 시작할 수 있습니다.

## 내 프로젝트에서 쓰기

```sh
python -m pip install .
llm-dev init my-service --preset minimal --dry-run
llm-dev init my-service --preset minimal
cd my-service
llm-dev doctor
llm-dev status
llm-dev eval --sample
llm-dev view --edit --open
```

`llm-dev menu`를 실행하면 방향키로 작업을 고를 수 있습니다. 설치 없이 저장소에서 실행할 때는 `llm-dev` 대신 `python -m llm_dev`를 사용합니다. Python이나 zipapp에서 폴더 선택 화면을 바로 열려면 `llm-dev view --choose --open --port 0`을 사용하세요.

기존 서비스에는 먼저 `llm-dev doctor -d ./my-service`와 `llm-dev status -d ./my-service`를 실행해 보세요. 두 명령은 초기화 없이 동작합니다.

| 명령 | 하는 일 |
| --- | --- |
| `init` | FastAPI, Spring Boot 또는 문서 전용 프로젝트 생성. 기존 파일 유지와 변경 미리보기 |
| `doctor` | 11개 정적 검사로 오류 위치와 조치 안내. JSON, SARIF, CI 종료 코드 지원 |
| `ai` | 키와 모델 연결 확인, 프로젝트 개선 제안, 실제 답변의 정확성·관련성·안전성 채점 |
| `status` | Markdown에서 Day 0~5의 완료율과 다음 작업 집계 |
| `task` | 작업 ID로 체크박스 하나를 완료하거나 다시 열기 |
| `eval` | 고정된 질문에 대해 로컬 API 또는 저장한 응답 검증. 이전 결과와 비교 |
| `view` | 대시보드에서 프로젝트 선택, 진단과 답변 품질 평가 실행, 작업과 문서 검색 |
| `menu` | 터미널에서 대화형 메뉴 열기 |
| `report` | 공유할 HTML, Markdown, JSON 보고서 생성 |
| `demo` | 임시 데이터로 체험하거나 오프라인 예제 파일 생성 |

## 모델로 프로젝트와 답변 검토하기

### 웹 대시보드

대시보드에서 프로젝트 폴더를 선택하고 **AI 실행**을 엽니다. 터미널에서는 `llm-dev view -d "프로젝트 경로" --open`으로 바로 열 수 있습니다.

1. 제공자를 고르고 필요한 경우 API 키를 입력합니다. **목록 불러오기**로 모델을 선택하거나 모델 ID를 직접 입력합니다.
2. **연결 확인**으로 짧은 응답 생성을 시험할 수 있습니다. 유료 모델은 비용이 발생할 수 있습니다.
3. 다음에도 쓰려면 **키와 설정 저장**을 누릅니다. 키는 Windows 자격 증명 관리자 또는 macOS 키체인에 보관합니다. Ollama처럼 키가 필요 없는 모델은 **연결 설정 저장**을 누르세요. 다음에 같은 폴더를 열면 해당 설정이 자동으로 선택됩니다.
4. **프로젝트 진단**, **답변 평가**, **둘 다 실행** 중 하나를 고릅니다. 질문과 실제 답변을 붙여 넣거나 프로젝트의 응답 파일 또는 로컬 API를 평가할 수 있습니다.
5. 보낼 정보와 요청 건수를 확인하고 실행합니다. 진단 제안과 정확성·관련성·안전성 점수, 사례별 판정 사유가 화면에 표시됩니다.

![로컬 대시보드에서 API 키와 모델을 선택하고 프로젝트 진단과 응답 파일 평가를 함께 실행하는 화면](docs/images/dashboard-ai.png)

로컬 실행 이력은 자동으로 남습니다. 프로젝트의 기준 파일도 갱신하려면 `llm-dev view --edit --open`으로 시작하고 **결과를 프로젝트에 저장**을 선택하세요. [웹의 데이터 전송과 키 관리](docs/ai.md#웹-대시보드에서-실행하기)에서 저장 범위를 확인할 수 있습니다.

## 이전 결과와 비교하기

1. **이력 → 프로젝트 진단**에서 **다시 진단**을 누르면 현재 코드를 검사합니다. **변경**을 눌러 새 문제와 해결된 규칙을 확인하세요.
2. **이력 → 답변 평가**에서 **응답 파일 평가**로 고정 조건을 검사하거나 **AI 답변 평가**로 모델을 사용해 채점합니다. AI 실행 결과의 **평가 이력 비교**로 바로 이동할 수도 있습니다.
3. **기준 실행**과 **비교 실행**을 선택합니다. 아래 예시에서는 두 답변 중 하나를 고쳐 통과율이 50%에서 100%로 올랐습니다. **회귀·회복**을 누르면 통과 여부가 바뀐 사례만 남습니다.

![답변 평가 실행 4건 중 두 결과를 비교한 화면. 정확성 평균이 3점에서 5점으로 올랐고 loan 사례가 회복됐습니다.](docs/images/history.png)

같은 컴퓨터와 사용자 계정에서 CLI와 대시보드가 이력을 공유합니다. 프로젝트별로 진단과 평가를 각각 최근 100회까지 보관합니다. 직접 입력한 답변도 점수 변화를 볼 수 있습니다. 질문·답변 원문, 채점 사유와 API 키는 이력에 저장하지 않습니다. [비교 기준과 이력 삭제 방법](docs/cli.md#실행-이력과-비교)을 확인하세요.

### 터미널

프로젝트 폴더에서 `llm-dev ai`를 실행하면 모델과 검토 범위를 선택할 수 있습니다. OpenAI, Claude, Gemini, Ollama의 Gemma 등 로컬 모델과 OpenAI 호환 사내 서버를 지원합니다. 키가 필요한 경우 터미널에서 화면에 표시하지 않고 입력합니다. 키를 저장소에 적지 마세요.

```sh
# 키와 생성 권한 확인
llm-dev ai --provider openai --check

# 로컬 Ollama에 이미 설치한 모델로 프로젝트 진단과 실제 답변 채점
llm-dev ai --provider ollama --model gemma4:26b --endpoint http://127.0.0.1:8000/ask --save
llm-dev view --open

# 사내 모델로 저장해 둔 응답 채점
llm-dev eval --judge --provider compatible --base-url https://llm.example.com/v1 --model team-model --ask-key
```

진단에는 정적 검사 통계와 단계별 진행 현황만 보냅니다. 답변 채점을 선택하면 질문, 평가 기준과 실제 답변도 선택한 모델로 보냅니다. 유료 API에서는 키 확인도 비용이 들 수 있습니다. 일반 `doctor`와 `eval`은 모델을 호출하지 않습니다. [제공자별 연결, 비용과 채점 기준](docs/ai.md)을 확인하세요.

## 예시 답변에서 실제 요청으로

새 프로젝트에는 가상의 새봄도서관을 위한 여섯 사례가 들어 있습니다. 대출 한도와 기간, 근거 없는 질문, 민감한 입력과 비공개 정보 요청을 포함합니다. `--sample`은 예시 파일을 비교합니다. 실행 중인 서비스는 다음과 같이 확인합니다.

**첫 번째 터미널**에서 생성한 FastAPI 프로젝트의 가상환경을 활성화합니다. 아래 패키지는 예제 앱에서 사용합니다.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**두 번째 터미널**에서 같은 프로젝트 폴더로 이동한 뒤 실행합니다.

```sh
llm-dev eval --endpoint http://127.0.0.1:8000/ask --save
llm-dev report -o review.html
```

기본 앱은 공개 자료에서 찾은 문장을 그대로 반환합니다. FastAPI 실행 전에 `OLLAMA_MODEL`을 로컬에 설치한 모델 이름으로 설정하면 검색한 문장과 `prompts/answer.md`로 답변을 생성합니다. 평가 결과의 `mode`에서 모델 생성, 근거 부족, 검색 원문 반환, 모델 장애 시 대체 응답을 구분할 수 있습니다.

설정이나 프롬프트를 바꾼 뒤에는 `llm-dev eval --endpoint http://127.0.0.1:8000/ask --no-regressions`로 이전에 통과한 사례가 새로 실패하는지 확인하세요. [평가 파일 형식과 비교 기준](docs/evaluation.md)에 직접 사례를 만드는 방법이 있습니다.

## 프로젝트별 시작점

```sh
# 문서와 평가 세트만 추가
llm-dev init ./existing --stack none --no-docker --no-rules --docs foundation,auth,eval

# JDK 21과 Maven으로 실행하는 Spring Boot API
llm-dev init ./spring-service --stack spring --docker-mode vector_only

# 기존 Elasticsearch로 로그를 전달할 개발 환경
llm-dev init ./team-rag --docker-mode remote_es --es-host logs.example.org --es-port 9200
```

기본 `standard`는 전체 가이드와 로컬 EFK 설정 파일을 생성합니다. 컨테이너를 자동으로 기동하지 않습니다. `minimal`에는 핵심 가이드와 평가 사례가 들어가며 기본적으로 Docker 파일을 생략합니다.

## 결과 해석과 공유

- **진단**은 파일에 남은 근거를 검사합니다. 기본적으로 오류 한 건이면 종료 코드가 1입니다. 경고도 차단하려면 `--strict`를 사용하세요. 실제 인증, 권한과 격리 동작은 서비스에서 검증해야 합니다.
- **진행률**은 사람이 확인한 작업의 비율입니다. 새 프로젝트에서는 모든 항목이 미완료로 시작합니다.
- **평가**는 문구, 출처, 응답 경로와 지정한 수치 한도를 비교합니다. 문장 전체의 사실성은 별도 검토가 필요합니다.
- **대시보드**는 `127.0.0.1:8899`에서 시작합니다. AI 실행과 `--edit`는 루프백에서만 사용할 수 있습니다. `Ctrl+K`로 작업, 진단, 사례, 문서를 찾을 수 있습니다.
- **보고서**에는 파일명과 작업 제목이 들어갑니다. `--include-docs`를 사용하면 Markdown 본문도 포함하므로 공유 전에 내용을 살펴보세요.

## 문서

- [0.1.0의 기획 의도와 실제 동작 기록](docs/original-concept.md)
- [명령, 설정, 진단 규칙과 한계](docs/cli.md)
- [모델 연결과 AI 진단·채점](docs/ai.md)
- [답변 평가와 회귀 방지](docs/evaluation.md)
- [기존 프로젝트에서 옮겨오기](docs/migration.md)
- [구조, 테스트와 배포 파일 만들기](docs/development.md)
