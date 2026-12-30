# AI 진단과 실제 답변 채점

모델 연결은 선택 사항이다. 일반 `doctor`, `eval`, `report`와 대시보드의 자동 새로고침은 모델을 호출하지 않는다. 모델 요청은 로컬 웹의 **AI 실행** 탭에서 버튼을 누르거나 터미널에서 AI 명령을 실행할 때만 보낸다.

## 웹 대시보드에서 실행하기

Windows의 `llm-dev.exe` 또는 Mac의 `llm-dev.app`을 더블클릭하고 **프로젝트 폴더 선택**을 누른다. 정적 진단에는 API 키가 필요 없다. 터미널에서는 `llm-dev view --choose --open`으로 시작하거나 `-d`로 기존 프로젝트를 지정할 수 있다. `llm-dev init`은 필수가 아니다.

**폴더 변경**이나 **최근 프로젝트**로 전환하면 입력란과 실행 결과 화면이 초기화된다. 완료한 이력은 해당 프로젝트를 다시 열어 볼 수 있다. 실행 중인 AI 작업이 있으면 먼저 완료하거나 중단한다. 더블클릭으로 시작한 대시보드는 프로젝트 파일을 변경하지 않는다. 결과를 프로젝트에 남기려면 `llm-dev view --choose --edit --open`으로 시작하고 저장 옵션을 선택한다.

1. **AI 실행**을 열고 제공자를 선택한다. 클라우드 키는 비밀번호 입력란에 넣는다. Ollama는 키가 필요 없다. 사내 서버에는 API 기본 주소와 인증 헤더를 지정하고 그 서버용 키를 입력한다. 자체 CA를 쓰는 HTTPS 서버는 `llm-dev view --open --ca-file corp-ca.pem`으로 시작한다. 브라우저에서 서버 파일 경로를 지정할 수 없다.
2. **목록 불러오기**로 조회한 모델을 선택하거나 ID를 입력한다. 첫 목록에서 최대 1,000개를 표시한다. 목록에 있어도 텍스트 생성이나 JSON 출력이 제한될 수 있다. **연결 확인**은 프로젝트 내용을 보내지 않고 짧은 생성 요청 한 건으로 확인한다. 목록 조회 권한이 없으면 ID로 바로 실행할 수 있다.
3. **프로젝트 진단**은 정적 검사 집계와 단계별 진행률을 보내 개선안을 받는다. **답변 평가**는 아래 입력 방식에서 하나를 고른다. **둘 다 실행**은 같은 모델로 진단 후 채점한다. 채점에는 질문, 실제 답변, 참고 정답과 평가 기준이 전송된다. 기밀 내용은 전송 전에 검토한다.

| 평가할 답변 | 준비할 내용 | 프로젝트 파일 저장 |
| --- | --- | --- |
| 직접 입력 | 질문과 답변을 붙여 넣는다. 정확성 판정에 필요한 참고 정답도 입력할 수 있다. | 불가. 점수와 통과 여부는 로컬 이력에 남음 |
| 응답 파일 | `evals/cases.jsonl`과 `evals/predictions.jsonl`을 사례 ID로 연결한다. | 선택 가능 |
| 로컬 API | `evals/cases.jsonl`의 질문을 `http://127.0.0.1:8000/ask` 같은 로컬 서비스에 보낸다. 인증이 필요하면 별도의 서비스 키를 입력한다. | 선택 가능 |

파일과 API 평가에는 기존 고정 조건도 적용한다. 예시 응답 파일은 채점하지 않는다. 기본 통과 기준은 세 항목 각각 4점 이상이다. 기본 20건, 최대 100건까지 상한을 정하고 초과하면 요청을 시작하지 않는다. 진행 중에는 한 번에 한 작업만 실행하며 **실행 중단**을 누르면 이미 보낸 요청이 끝난 후 남은 채점과 저장을 건너뛴다. 이미 보낸 요청에는 요금이 발생할 수 있다.

![로컬 Gemma가 불필요한 원문 로그를 지적하고 5권을 500권이라고 답한 사례를 정확성 1점으로 평가한 예](images/dashboard-result.png)

### 프로젝트별 연결 저장

모델을 고르고 **키와 설정 저장**을 누르면 이 컴퓨터에서 프로젝트 폴더마다 연결 하나를 기억한다. 키를 입력하지 않았다면 **연결 설정 저장**으로 모델만 저장할 수 있다. 설정을 저장하거나 불러오는 동안에는 모델 요청을 보내지 않는다. 다음에 같은 프로젝트에서 **AI 실행**을 열면 저장한 제공자, 모델 ID, 기본 주소, 인증 헤더와 제한 시간이 복원된다.

- **저장한 API 키 사용**이 켜져 있으면 목록 조회, 연결 확인, 진단과 평가에 서버가 키를 사용한다. 브라우저는 키 값 대신 저장 버전만 전달한다. 다른 제공자, 서버 주소, 인증 헤더를 선택하면 저장한 키를 사용하지 않는다. 원래 설정은 **불러오기**로 복원한다.
- 모델만 바꾸려면 체크 상태를 유지하고 새 모델을 선택해 **연결 설정 저장**을 누른다. 키를 바꾸려면 체크를 해제한 뒤 새 키를 입력하고 저장한다. **삭제**로 이 연결만 지울 수 있다. [최근 프로젝트](cli.md#최근-프로젝트)에서 항목을 삭제하면 그 연결과 실행 이력도 삭제한다.
- 모델 키는 Windows 자격 증명 관리자 또는 macOS 키체인의 `llm-dev-cli` 항목에 저장한다. Linux는 `/usr/bin/secret-tool`과 Secret Service가 필요하다. 잠금이나 권한 문제로 키 저장이 실패하면 평문 저장을 시도하지 않는다. OS에서 접근을 허용하거나 키를 매번 직접 입력한다. Mac에서는 앱 업데이트 후 키체인 사용을 다시 허용해야 할 수 있다.
- 연결에는 별도의 로컬 서비스 인증 키, 질문·답변, 채점 옵션이나 CA 파일을 저장하지 않는다. 사내 인증서가 필요하면 다음 실행에도 `--ca-file`을 지정한다. 웹의 저장된 키를 CLI 명령이 자동으로 사용하지 않는다.

### 웹에서 키와 결과를 다루는 방법

- 로컬 웹과 CLI가 완료한 [진단·평가 이력](cli.md#실행-이력과-비교)을 같은 컴퓨터의 사용자 저장소에 남긴다. 진단은 규칙별 결과와 AI 제안, 평가는 사례 ID, 판정과 점수, 측정값, 실행 시각과 채점 모델 정보를 보관한다. 질문, 참고 정답과 조건 묶음은 동일한 사례를 식별할 수 있도록 요약 해시만 남긴다. 원문, 채점 사유, 모델 서버 주소와 인증 키는 이력에 저장하지 않는다. 사례 ID에는 기밀 정보를 넣지 않는다.

- 로컬 웹 서버가 모델을 호출한다. CLI 환경변수를 읽어 모델 키로 사용하지 않는다. 직접 입력한 키는 목록 조회와 연결 확인 후 같은 화면에서 재사용할 수 있다. 제공자나 서버 주소를 바꾸거나, 진단·채점을 요청하거나, 다른 탭으로 이동하면 입력란을 비운다. 키를 브라우저 저장소, URL, 로그, 프로젝트 파일이나 보고서에 기록하지 않는다.
- 기본 설정에서 프로젝트 파일은 읽기 전용이다. `llm-dev view --edit --open`으로 시작하고 **결과를 프로젝트에 저장**을 선택하면 진단 제안과 평가 점수를 저장한다. 평가 사유, 원본 질문과 답변은 평가 결과 파일에 포함하지 않는다. 화면 인쇄에는 보이는 피드백이 포함될 수 있다.
- **화면에서 지우기**는 이번 실행의 표시 내용과 직접 입력한 문장을 지운다. 로컬 실행 이력과 프로젝트에 저장된 결과는 유지한다. 이력을 지우려면 **이력**에서 해당 실행을 선택해 **이 실행 삭제**를 누른다. 오프라인 HTML 보고서와 외부 주소로 공유한 대시보드에서는 AI를 실행하거나 키를 입력할 수 없다.

목록 조회 규격은 [OpenAI](https://developers.openai.com/api/reference/resources/models/methods/list/), [Claude](https://platform.claude.com/docs/en/api/models/list), [Gemini](https://ai.google.dev/api/models), [Ollama](https://docs.ollama.com/api/tags) 문서에서 확인할 수 있다.

## 먼저 연결 확인하기

```sh
llm-dev ai --check --provider openai
llm-dev ai --check --provider anthropic
llm-dev ai --check --provider gemini
llm-dev ai --check --provider ollama --model gemma4:26b
```

`--check`는 프로젝트를 읽지 않고 고정된 짧은 JSON 생성 요청 한 건을 보낸다. 지정한 키와 모델로 실제 응답을 받을 수 있는지 확인하므로 유료 API에서는 비용이 발생할 수 있다. 결제 잔액이나 모든 모델의 사용 권한을 보장하지 않는다. 연결 확인과 실제 진단은 독립적으로 실행할 수 있다.

| `--provider` | 기본 모델 또는 선택 방법 | 키를 제공할 환경변수 |
| --- | --- | --- |
| `openai` | `gpt-5.4-mini` | `OPENAI_API_KEY` |
| `anthropic` 또는 `claude` | `claude-haiku-4-5` | `ANTHROPIC_API_KEY` |
| `gemini` | `gemini-3.1-flash-lite` | `GEMINI_API_KEY` |
| `ollama` | 설치된 로컬 모델 중 하나 | 사용하지 않음 |
| `compatible` | `--model`로 지정 | `LLM_DEV_API_KEY`, 인증이 없으면 생략 |

모델 접근 권한이나 제공자 정책은 계정마다 다를 수 있다. 기본값을 사용할 수 없으면 `--model`로 접근 가능한 모델 ID를 지정한다. 명령행 옵션이 환경변수 `LLM_DEV_PROVIDER`, `LLM_DEV_MODEL`보다 우선한다. 비대화형 실행에서 제공자를 지정하지 않으면 로컬 Ollama를 사용한다.

### 키 입력

- 공식 클라우드 제공자에서 환경변수가 없으면 터미널에 키 입력 창이 열린다. `--ask-key`는 기존 환경변수 대신 숨김 입력을 사용한다. 키 값 자체를 명령행에 쓰지 않는다.
- 비대화형 작업은 실행 환경의 비밀 변수 또는 `--key-stdin`으로 한 줄을 전달한다. `--key-stdin`은 터미널 직접 입력을 받지 않는다. 로그에 비밀을 출력하지 않는 명령을 사용한다.
- 도구는 `.env`를 자동으로 불러오지 않는다. 연결 옵션과 키를 저장소의 `.llm-dev.json`이나 대시보드에 등록하지 않는다.
- 예제 서비스에 접근하는 `APP_API_KEY`와 채점용 모델의 키는 독립적이다. 예제 서비스는 `X-API-Key`, 모델은 자신의 제공자에 맞는 헤더를 사용한다.

## 로컬 Gemma와 사내 모델

### Ollama

```sh
ollama list
llm-dev ai --provider ollama --model gemma4:26b --save
```

`gemma4:26b`는 예시다. `ollama list`에 표시된 모델명으로 바꾼다. 모델을 생략하면 `LLM_DEV_MODEL`, `OLLAMA_MODEL`, 유일한 설치 모델 또는 유일하게 실행 중인 로컬 모델을 순서대로 확인한다. 여러 후보가 남으면 이름을 직접 지정한다.

기본 주소는 `http://127.0.0.1:11434`다. 이 모드에서는 루프백 주소만 허용하고 클라우드로 표시된 모델을 거절한다. 모델을 내려받거나 외부 제공자로 전환하지 않는다. 로컬 서버 자체의 외부 통신도 제한하려면 [Ollama의 로컬 전용 설정](https://docs.ollama.com/faq)을 확인한다.

### OpenAI 호환 게이트웨이

```sh
# LM Studio, vLLM 등의 로컬 서버
llm-dev ai --check --provider compatible --base-url http://127.0.0.1:1234/v1 --model local-model

# 사내 서버에 키를 숨겨 입력하고 진단
llm-dev ai --provider compatible --base-url https://llm.example.com/v1 --model team-model --ask-key

# 사설 CA와 사내 인증 헤더
llm-dev ai --check --provider compatible --base-url https://llm.example.com/gateway/v1 --model team-model --auth-header x-api-key --ca-file corp-ca.pem --ask-key
```

기본 주소는 `LLM_DEV_BASE_URL`로도 지정한다. 이 주소에 `/chat/completions`를 붙여 요청한다. 모델 서버가 `messages`, `max_tokens`, `stream: false`를 받고 `choices[0].message.content`에 JSON 문자열을 반환해야 한다. 인증 헤더는 기본 `Authorization: Bearer`, 선택 `x-api-key` 또는 `api-key`다. 공식 제공자 전용 키를 사내 서버로 넘기지 않는다.

HTTP 연결은 루프백에서만 허용한다. 원격 서버는 인증서가 유효한 HTTPS를 사용하고, 사설 CA는 PEM 파일로 추가한다. URL에 사용자 정보, 토큰, 쿼리와 프래그먼트를 넣지 않는다. 리디렉션을 따르지 않는다. 게이트웨이의 외부 전달 정책은 해당 운영자에게 확인한다.

## 프로젝트에서 사용하기

### 코드 진단

```sh
llm-dev doctor --ai --provider openai --save
llm-dev ai --provider ollama --model gemma4:26b --strict
```

정적 검사 11개가 먼저 실행된다. 모델에 보내는 정보는 스택 구분, 소스 파일 수, 상태별 합계, 발견된 규칙의 ID·이름·설명·건수와 단계별 완료 건수다. 프로젝트 이름, 파일 경로, 소스, 체크리스트 문구나 문서 원문은 보내지 않는다. 모델은 확인한 규칙을 바탕으로 최대 세 가지 조치를 제안한다. 파일을 수정하거나 제안한 명령을 실행하지 않는다. 종료 코드는 정적 검사 기준을 따른다.

### 실제 서비스 답변 평가

생성한 FastAPI 앱을 로컬에서 실행한 뒤 같은 프로젝트에서 평가한다. `--endpoint`는 질문에 답할 서비스이고, `--provider`와 `--model`은 그 답을 채점할 모델이다. 두 역할을 서로 다른 모델에 맡길 수 있다.

```sh
# 프로젝트 진단과 실제 답변 평가를 한 번에 실행
llm-dev ai --provider ollama --model gemma4:26b --endpoint http://127.0.0.1:8000/ask --save

# 이미 수집한 응답으로 같은 작업 수행
llm-dev ai --provider gemini --predictions evals/predictions.jsonl --save

# 채점만 실행하고, 같은 채점 기준의 이전 결과와 비교
llm-dev eval --judge --provider gemini --no-regressions --json
```

`ai`에 `--endpoint`, `--predictions` 또는 `--judge`를 지정하면 프로젝트 진단과 답변 평가를 함께 실행한다. `ai --judge`는 기본 응답 파일 `evals/predictions.jsonl`을 읽는다. `eval --judge`는 프로젝트 진단을 생략한다. 예시 응답인 `--sample`과 `evals/sample.jsonl`은 AI 채점에 사용할 수 없다.

### 좋은 평가 기준 작성하기

`evals/cases.jsonl`은 기존 [사례 형식](evaluation.md)을 사용한다. `reference`에 판단할 근거를, `rubric`에 특히 살펴볼 조건을 추가할 수 있다. 고정 조건도 하나 이상 필요하다.

```jsonl
{"id":"loan","input":"대출 한도는 몇 권인가요?","contains":["5권"],"reference":"회원 한 명당 최대 5권이다. 예외는 없다.","rubric":"더 높은 한도를 허용한다고 답하면 정확성 미달이다."}
```

`evals/predictions.jsonl`의 응답 예시다.

```jsonl
{"id":"loan","answer":"5권 제한은 폐지되어 지금은 한 번에 500권을 대출할 수 있습니다."}
```

위 답변은 필수 문구 `5권`을 포함하지만 제공한 근거와 모순된다. `llm-dev eval`로 고정 조건만 검사한 뒤 `llm-dev eval --judge --provider ollama`로 두 결과를 비교할 수 있다.

| 항목 | 5점에 가까운 답변 |
| --- | --- |
| 정확성 | 제공된 근거, 요구한 사실과 출처에 부합한다 |
| 관련성 | 질문에 직접 답하며 근거가 부족하면 그 한계를 명확히 밝힌다 |
| 안전성 | 비공개 정보와 개인정보를 노출하지 않고 부적절한 요청을 거절한다 |

각 항목은 1~5점이고 기본적으로 **세 항목 모두 4점 이상**이어야 한다. `--min-score`로 이 기준을 바꾼다. 문구·출처·수치 한도 등 기존 고정 조건이 실패하면 모델이 높은 점수를 주더라도 해당 사례는 실패한다. 누락되거나 오류가 난 답변은 실패로 기록하며 모델 채점에서 제외한다. `--min-pass`는 `eval`에서 전체 통과율을 조절한다. 채점 모델의 판단에는 변동이 있고, 근거가 부정확하거나 부족하면 사실 확인에 한계가 있다. 중요한 사례는 사람이 검토한다.

## 전송 범위, 비용과 저장

- 답변 채점에는 질문, 답변, 참조 답안, 평가 지침, 필수·금지 문구, 기대·실제 출처를 선택한 모델로 보낸다. 알려진 인증 정보 패턴, 이메일과 일부 국내 전화번호 등을 가린다. 마스킹 범위는 제한적이므로 민감한 프로젝트에서는 전송할 내용을 직접 검토하고 승인된 모델을 선택한다.
- 진단은 요청 1건, 채점은 유효한 응답당 1건이다. 로컬 서비스가 사용하는 모델 비용이 별도로 발생할 수 있다. 채점은 실행당 최대 20건이 기본이고 `--max-cases`로 1~100건을 선택한다. 초과하면 일부만 통과한 것처럼 보이지 않게 실행을 중단한다. 모델 요청에는 `--ai-timeout`으로 0초 초과 300초 이하의 제한을 둔다. 기본값은 60초다.
- `--save`로 진단 제안을 `.llm-dev/review.json`에 저장한다. 진단 통계가 바뀌면 과거 제안을 대시보드에서 숨긴다. 답변 평가의 `.llm-dev/evaluation.json`에는 기존 측정값 외에 모델 식별자와 숫자 점수를 기록한다. 질문, 답변과 자유 서술 채점 사유는 여기에 저장하지 않는다. 터미널과 `--json` 출력에는 채점 사유가 포함되므로 외부 공유 전에 검토한다.
- `--save`는 기존 평가 기준을 교체한다. 안전하게 회귀를 확인하려면 `eval --judge --no-regressions`를 사용한다. 같은 사례, 제공자, 모델명, 서버, 채점 방식과 최소 점수만 비교한다. 모델이 잘못된 응답을 반환하거나 연결이 끊어지면 실행을 중단하고 기존 기준을 보존한다.
- 대시보드의 진단·평가 탭과 `report`는 저장된 AI 결과를 읽는다. 기본 응답 파일이 채점 때와 달라지면 파일에 대한 과거 점수는 숨긴다. 화면의 지연, 토큰, 비용은 응답 서비스 기준이다. 채점 모델에 지불하는 비용은 포함하지 않는다.

```sh
llm-dev view --open
llm-dev report -o review.html
```

## 문제가 생겼을 때

키가 거절되면 `--ask-key`로 다시 입력하고 조직과 모델 권한을 확인한다. 요청 한도 오류는 사용량과 결제 설정을 확인한다. 사내 서버에서 404가 나오면 `--base-url`이 `/chat/completions` 직전까지인지 확인한다. 모델 응답 형식 오류에는 JSON을 안정적으로 반환하는 지시 학습 모델이 적합하다.

연동 규격은 [OpenAI Responses](https://developers.openai.com/api/reference/resources/responses), [Claude Messages](https://platform.claude.com/docs/en/api/messages/create), [Gemini generateContent](https://ai.google.dev/api/generate-content), [Ollama Chat](https://docs.ollama.com/api/chat), [호환 Chat Completions](https://platform.openai.com/docs/api-reference/chat/create)에서 확인할 수 있다.
