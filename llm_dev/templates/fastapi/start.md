Python 3.10 이상에서 가상환경을 활성화한 뒤 실행합니다.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

다른 터미널에서 `llm-dev eval --endpoint http://127.0.0.1:8000/ask --save`를 실행하세요. `GET /health`는 상태를 확인하고 `POST /ask`는 `{"question":"평일 운영 시간은?"}`을 받습니다. `APP_API_KEY`를 두 터미널에서 설정하면 `X-API-Key` 인증을 사용할 수 있습니다.

기본 동작은 키워드로 공개 자료를 찾아 해당 문장을 반환합니다. 로컬 Ollama에 설치한 모델 이름을 `OLLAMA_MODEL`로 지정하면 검색 후 `prompts/answer.md`로 문장을 생성합니다. 모델이 응답하지 않으면 검색한 원문으로 돌아갑니다. 모델의 실제 지연에 맞게 평가 기준을 검토하세요. 호출량은 프로세스 전체에 분당 60회로 제한합니다. 운영 전에는 인증, 사용자별 한도, 개인정보 필터와 접근 제어를 별도로 검증하세요.
