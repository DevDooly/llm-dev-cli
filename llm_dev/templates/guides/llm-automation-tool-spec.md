# Day 4 · 자동화와 CI

CI에서 프로젝트 루트를 기준으로 점검한다. 검사 경고까지 실패로 처리하려면 `--strict`를 사용한다. 첫 적용 시 기존 경고를 검토하고 팀이 실제로 관리할 범위를 정한다.

```sh
llm-dev doctor --strict --format sarif
llm-dev eval --predictions evals/predictions.jsonl --min-pass 100 --json
llm-dev report -o review.html
```

`doctor`와 `eval`은 조건 미달 시 1, 잘못된 입력이나 설정에는 2를 반환한다. 리포트에는 작업 제목과 파일명이 들어간다. 공유 전에 공개 범위를 확인한다.

- [ ] 고의로 실패하는 회귀 사례로 CI가 배포를 중단하는지 확인하기
- [ ] 자동 점검 결과와 사람이 승인한 항목을 구분해 검토하기
