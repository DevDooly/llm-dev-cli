# Day 4 · 답변 회귀 테스트

`evals/cases.jsonl`의 한 줄은 하나의 질문과 기대 조건이다. `id`로 응답을 연결한다. 기대 문구, 금지 문구, 출처 집합, 지연과 사용량 상한을 따로 확인한다.

```json
{"id":"loan-limit","input":"몇 권까지 대출되나요?","contains":["5권"],"excludes":["무제한"],"sources":["loans"],"max_latency_ms":2000}
```

```sh
llm-dev eval --sample
llm-dev eval --predictions evals/predictions.jsonl --min-pass 100
```

## 모델로 채점하기

`reference`는 정답의 근거, `rubric`은 채점 지침이다. `llm-dev eval --judge --provider ollama --save`로 실제 응답을 채점하고 `llm-dev view`에서 항목별 점수를 살펴본다. 외부 모델을 사용할 때는 질문과 답변을 보낼 수 있는지 먼저 확인한다.

## 수치와 사람이 함께 확인할 부분

고정된 문구와 출처가 맞아도 문장 전체가 거짓일 수 있다. 검색 단계에서는 정답 문서가 상위 결과에 포함됐는지, 생성 단계에서는 개별 주장이 문맥에 근거하는지 구분한다. RAGAS나 평가 모델을 추가한다면 평가자 모델, 기준표, 입력 자료의 반출 범위를 기록하고 사람이 채점한 사례와 일치도를 비교한다.

- [ ] 정상, 근거 부족, 권한 거부, 개인정보 사례를 실제 도메인으로 교체하기
- [ ] 응답 지연과 토큰 또는 비용 한도 설정하기
- [ ] 자동 평가가 놓친 잘못된 답을 검토하고 기준 보완하기
