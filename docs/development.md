# 개발과 검증

## 저장소 구조

| 모듈 | 책임 |
| --- | --- |
| `cli.py`, `interactive.py`, `terminal.py` | 인자 해석, 대화형 메뉴와 터미널 출력 |
| `project.py` | 사용자 설정 검증과 가이드 목록 |
| `files.py` | 리소스 읽기, 프로젝트 상대 경로, 파일 크기와 충돌 검사 |
| `scaffold.py`, `templates/` | 구성에 따른 파일 계획, 백업과 적용 |
| `inspection.py`, `doctor.py` | 소스 근거 수집, 규칙 판정과 SARIF 변환 |
| `tasks.py` | Markdown 집계, 작업 식별자와 체크박스 갱신 |
| `providers.py`, `insights.py`, `ai_cli.py` | 모델 요청, 진단 제안, 답변 채점, 명시적인 키 입력과 전송 범위 관리 |
| `evaluation.py` | JSONL 검증, 로컬 HTTP 요청, 사례별 판정과 기준 비교 |
| `dashboard.py`, `server.py`, `assets/` | 같은 프로젝트 데이터를 읽는 오프라인 보고서와 웹 화면 |
| `desktop.py`, `tools/launcher.py` | 운영체제 폴더 선택 창, 기본 브라우저 실행, 배포 실행 파일 시작 방식 |
| `web_ai.py`, `assets/ai.js` | 루프백 전용 모델 목록 조회, 요청 검증, 작업 진행률과 중단, 진단과 평가 |
| `library.py`, `vault.py` | 최근 프로젝트, 연결 프로필과 OS 자격 증명 관리 |
| `history.py`, `assets/history.js` | 진단·평가 실행 이력, 사례와 채점 조건 비교, 로컬 조회와 삭제 |
| `comparison.py`, `metering.py`, `assets/compare.js`, `assets/compare.css` | 같은 질문으로 답변 순차 생성, 공통 채점, 토큰·비용 집계 및 [비교 화면](model-comparison.md) |

실행 진입점은 `llm_dev.cli:main`이다. 대화형 메뉴도 선택을 CLI 인자로 변환해 같은 함수를 사용한다. 최근 프로젝트와 실행 이력은 표준 라이브러리 SQLite를 사용한다. 테스트는 `LLM_DEV_STATE_DIR`을 임시 경로로 지정해 사용자의 실제 데이터와 분리한다. 프로젝트 설정과 평가 사례는 저장소에서 검토할 수 있다. 백업과 개인 평가 기준은 프로젝트의 `.llm-dev/`에 남는다.

## 기본 개발 루프

```sh
python -m llm_dev --help
python -m unittest discover -s tests -v
python -m llm_dev doctor --strict
python -m pip install ruff==0.17.8 mypy==2.5.0
mypy --platform linux llm_dev
mypy --platform win32 llm_dev
ruff check llm_dev tools tests
ruff format --check llm_dev tools tests
```

단위 테스트는 표준 라이브러리만 사용한다. 심볼릭 링크 생성 권한이 없는 Windows에서는 해당 테스트를 건너뛴다. 링크 동작은 Linux에서도 검사한다.

### 생성한 앱을 실행하는 통합 테스트

테스트는 매번 임시 디렉터리에 프로젝트를 만들고 사용 가능한 루프백 포트를 선택한다. 각각의 HTTP 서비스에서 여섯 사례를 인증 키가 있는 요청과 없는 요청으로 검증한다. 테스트 종료 시 앱 프로세스도 종료한다.

```sh
python -m pip install -r llm_dev/templates/fastapi/requirements.txt.tpl
python -m tests.starters fastapi
python -m tests.starters spring
python -m tests.starters docker
```

Spring은 JDK 21과 Maven이 필요하다. `mvn`이 PATH에 없다면 `MAVEN` 환경변수에 실행 파일 경로를 넣는다. Docker 테스트는 Compose 설정과 서비스 목록을 검증하며 컨테이너나 모델을 내려받지 않는다. 모든 도구가 있다면 `python -m tests.starters all`로 한 번에 실행한다.

### 브라우저

```sh
npm install --no-save --no-package-lock playwright@1.58.2
npx playwright install chromium
python -m tests.browser
```

이미 설치된 Chromium을 쓸 때는 `CHROMIUM_BINARY`를 지정할 수 있다. 브라우저 테스트는 저장한 HTML과 라이브 서버를 열어 검색, 테마, 원문 보기, 내보내기, 양방향 체크박스 수정과 여섯 화면의 반응형 레이아웃을 확인한다. 루프백 모의 모델로 키 입력, 모델 조회, 연결 검사, 진단, 세 가지 평가 입력, 저장과 키 제거도 확인한다. `DASHBOARD_CAPTURE`를 PNG 경로로 지정하면 체험 화면을 저장한다. 대시보드 자산에는 JavaScript 빌드 단계나 Node 런타임이 필요 없다.

## 배포 파일

```sh
# 표준 라이브러리로 zipapp 만들기
python tools/package.py
python -m tests.distribution dist/llm-dev.pyz

# 배포판과 현재 운영체제용 실행 파일 만들기
python -m pip install -U pip setuptools wheel build pyinstaller
python tools/package.py --dist --native
```

`dist/`에 zipapp, wheel, 소스 배포판, 현재 플랫폼용 PyInstaller 실행 파일과 SHA256SUMS가 생성된다. Windows 빌드에는 Tk가 포함된 표준 CPython을 사용한다. macOS에서는 같은 실행 파일로 CLI용 tar.gz와 Finder용 앱 ZIP을 만든다. 앱은 `codesign`으로 임시 서명한다. 게시자 인증서 서명, 공증과 릴리스 게시는 별도 단계다. 브라우저 테스트 환경에서 `node tools/icons.cjs`로 대시보드 로고를 기반으로 한 실행 파일 아이콘을 다시 만들 수 있다.

배포 검사는 인자 없이 실행한 네이티브 파일이 테스트용 브라우저에 전달한 주소, 시작 화면과 종료 API를 확인한다. 별도 프로세스에서 저장한 모델을 최근 목록에서 다시 여는 과정도 검사한다. 운영체제에서 신뢰하는 공개 인증서가 있으면 그중 하나로 추가 CA 로딩과 TLS 초기화도 검사한다.

단위·브라우저 검사는 `LLM_DEV_STATE_DIR`을 임시 폴더로 설정하고 테스트 전용 키 저장소를 사용한다. 브라우저에서 폴더 선택과 취소, 프로젝트 전환, 새 서버의 설정 복원, 저장된 키를 사용한 진단·평가와 삭제를 검증한다. 네이티브 키 저장소를 직접 검증할 때는 임시 프로젝트와 일회용 테스트 키를 사용하고, 검사 후 대시보드에서 해당 항목을 삭제한다.

```powershell
$wheel = (Get-ChildItem dist -Filter '*.whl').FullName
python -m tests.distribution $wheel dist/llm-dev.exe dist/llm-dev.pyz
```

검증기는 소스 트리 밖에서 실행한다. wheel은 빈 가상환경에 `--no-index --no-deps`로 설치하고 진입점을 실행한다. 생성된 앱과 가이드, 진단 실패 코드, 체크박스 편집, 평가 데이터, HTML 자산을 확인한다. 배포 파일에서 대시보드를 직접 시작해 전용 루프백 모델 서버로 모델 목록, 키 인증, AI 제안과 저품질 답변 차단도 검증한다. 실제 클라우드 키가 필요 없다.

## 팀 워크플로

CI에서 애플리케이션 저장소에 CLI를 설치한 후 다음 명령을 사용한다. 실제 응답 파일은 검증 단계에서 준비한다.

```sh
llm-dev doctor --strict --format sarif > checks.sarif
llm-dev eval --predictions evals/predictions.jsonl --json > evaluation.json
llm-dev report -o review.html
```

Git 훅에서는 이 저장소 루트의 `.pre-commit-hooks.yaml`에 선언된 `llm-dev-doctor`를 사용할 수 있다. 작업 중인 애플리케이션에서 이미 CLI를 설치했다면 로컬 훅으로 연결해도 된다.

```yaml
repos:
  - repo: local
    hooks:
      - id: llm-dev-doctor
        name: llm-dev doctor
        entry: llm-dev doctor --strict
        language: system
        pass_filenames: false
        always_run: true
```

진단 대상은 명령을 실행한 시점에 디스크에서 읽을 수 있는 프로젝트 파일이다. Git 이력이나 원격 브랜치는 검사하지 않는다. 이 저장소 자체의 [CI 구성](../.github/workflows/ci.yml)은 기본 테스트, 배포판, 생성 앱, 웹 화면을 분리한다.
