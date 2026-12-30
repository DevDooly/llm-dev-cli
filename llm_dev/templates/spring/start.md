JDK 21과 Maven으로 실행합니다.

```sh
mvn test
mvn spring-boot:run
```

다른 터미널에서 `llm-dev eval --endpoint http://127.0.0.1:8080/ask --save`를 실행하세요. `GET /health`는 상태를 확인하고 `POST /ask`는 `{"question":"평일 운영 시간은?"}`을 받습니다. `APP_API_KEY`를 두 터미널에서 설정하면 `X-API-Key` 인증을 사용할 수 있습니다.

`AnswerService`는 공개 자료에서 키워드로 찾은 문장을 반환합니다. 실제 모델을 붙일 때는 요청 준비와 답변 검증을 분리하고, `prompts/answer.md`와 시간 제한을 적용하세요. 호출량은 프로세스 전체에 분당 60회로 제한합니다. 운영 전에는 사용자별 한도와 인증, 개인정보 필터를 별도로 검증하세요.
