# @PROJECT@

가상의 **새봄도서관** 운영 규정으로 검색과 응답을 연습하는 로컬 프로젝트입니다. 시작할 때 API 키, 유료 모델, Docker는 필요하지 않습니다. 실제 서비스에 연결하기 전에 [개발 가이드](docs/llm-development/README.md)를 열고 예시 데이터를 팀의 검증 사례로 교체하세요.

## 처음 실행하기

@START@

## 프로젝트 점검

```sh
llm-dev doctor
llm-dev status --all
llm-dev eval --sample
llm-dev view --edit
```

`--sample`은 예시 응답으로 평가 형식을 확인합니다. 자체 응답 파일이 준비되면 `llm-dev eval --predictions evals/predictions.jsonl`로 검증하세요. 각 줄에 `id`, `answer`, `sources` 배열, `latency_ms`를 기록합니다. 테스트 데이터에는 실제 사용자 정보를 넣지 마세요.

`docker-compose.llm-dev.yml`이 있는 경우 `docker compose -f docker-compose.llm-dev.yml config -q`로 설정을 먼저 확인하세요. 컨테이너 실행과 애플리케이션 연동은 선택 사항입니다.
