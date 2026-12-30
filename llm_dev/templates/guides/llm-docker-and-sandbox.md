# Day 0 · 로컬 인프라와 실행 격리

## 필요한 서비스 고르기

| 모드 | 실행 구성 |
| --- | --- |
| `none` | 로컬 앱과 파일만 사용 |
| `vector_only` | Qdrant, Redis, Ollama |
| `local_efk` | 위 세 서비스와 Elasticsearch, Fluent Bit, Kibana |
| `remote_es` | 위 세 서비스와 원격 Elasticsearch로 전달하는 Fluent Bit |

Compose를 생성한 프로젝트에서는 아래 순서로 확인한다. 이 구성은 로컬 개발용이다. 기본 로컬 Elasticsearch는 인증이 꺼져 있고 포트는 루프백에만 연결된다. 원격 모드에서는 TLS와 신뢰할 CA, 접근 권한을 확인한 뒤 실제 로그를 전달한다.

```sh
docker compose -f docker-compose.llm-dev.yml config -q
docker compose -f docker-compose.llm-dev.yml up -d
docker compose -f docker-compose.llm-dev.yml ps
docker compose -f docker-compose.llm-dev.yml down
```

## 생성 코드 처리

샘플 앱은 생성 코드를 실행하지 않는다. 실행이 꼭 필요하면 별도 워커에서 허용된 작업만 수행하고 호스트 소켓, 운영 시크릿과 공유 쓰기 경로를 제거한다. 네트워크, CPU, 메모리, 프로세스 수, 출력 크기, 실행 시간 제한을 확인한다.

- [ ] 프로젝트에 필요한 컨테이너와 공개 포트 목록 확정하기
- [ ] 도구 실행을 차단하거나 격리 환경의 제한과 종료 정책 검증하기
