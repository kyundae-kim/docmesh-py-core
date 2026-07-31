# Wiki Log

> `docmesh-py-core` SDK 위키의 모든 작업을 시간순으로 기록. Append-only.
> Format: `## [YYYY-MM-DD] action | subject`
> Actions: ingest, update, query, lint, create, archive, delete
> 500개 항목 초과 시 `log-YYYY.md`로 회전 후 새로 시작.

## [2026-08-01] query | 소비자 구현 소스 최소화를 위한 docmesh-config 개선점

- live repo와 설치된 `docmesh-config` 0.1.0 공개 API를 재검증
- 확인된 개선 우선순위:
  - P0: 설정을 한 번만 읽고 config+diagnosis를 반환하는 public runtime resolver
  - P0: 선언형 RuntimePlan builder와 불변 변형 API
  - P1: canonical configuration catalog와 범용 production policy
  - P2: package registry 배포와 호환 facade 제거 계획
- 근거:
  - downstream preflight 98줄과 `docmesh_config` private 심볼 import 확인
  - config facade 109줄, runtime preset 46줄, service catalog 175줄 확인
  - `uv run pytest -q` → 229 passed, 3 warnings
  - `uv build` 성공, wheel metadata는 `Requires-Dist: docmesh-config`로 source 위치를 보존하지 않음
- 업데이트 파일:
  - `queries/docmesh-config-adoption-optimization.md`
  - `index.md`

## [2026-07-31] query | docmesh-config 적용 최적화

- live repo에 `docmesh-config` 0.1.0을 설정·진단·runtime plan 단일 source of truth로 적용
- 호환 shim을 유지하면서 중복 구현을 제거해 순 837줄 삭제
- canonical 계약 전환: `MILVUS_ENDPOINT`, NATS 기본 이름, SQLite 경로 정규화, selected/configured 진단 구분
- 검증:
  - `uv run pytest -q` → 245 passed, 2 skipped, 1 warning
  - sdist/wheel build 성공
  - 격리 wheel 설치에서 uv source table만으로는 dependency resolution 실패함을 재현
  - PEP 508 immutable Git reference 전환 후 격리 설치 및 import identity smoke 성공
- 생성 파일:
  - `queries/docmesh-config-adoption-optimization.md`
- 업데이트 파일:
  - `entities/docmesh-config.md`
  - `comparisons/docmesh-config-vs-docmesh-py-core.md`
  - `concepts/settings-system.md`
  - `concepts/docmesh-sdk-overview.md`
  - `concepts/health-check-pattern.md`
  - `concepts/sensitive-value-masking.md`
  - `index.md`

## [2026-07-31] query | docmesh-config 계약 검증 방법

- GitHub `v0.1.0` 태그를 clean checkout하여 실제 계약 검증
- 확인 결과:
  - `uv run --isolated --frozen --with-editable . pytest -q` → 81 passed
  - API 문서와 package-root 공개 심볼 36/36 일치
  - config facade 공개 심볼 24개 확인
  - 문서·`.env.example`·설정 모델 환경변수 98/98/98 일치
  - sdist/wheel 빌드 및 격리 wheel smoke 성공
  - clean checkout의 단순 `uv run --frozen pytest`는 package 미설치로 import 실패함을 확인
- 생성 파일:
  - `queries/docmesh-config-contract-validation.md`
- 업데이트 파일:
  - `entities/docmesh-config.md` — 계약 검증 query backlink 추가
  - `index.md` — Queries 등록, Total pages=24

## [2026-07-31] ingest | docmesh-config v0.1.0 API, configuration, examples, environment template

- GitHub 원본 4건을 버전 고정 불변 소스로 수집하고 본문 SHA-256 기록
- 생성 파일:
  - `raw/articles/docmesh-config-api-reference-v0.1.0.md`
  - `raw/articles/docmesh-config-configuration-v0.1.0.md`
  - `raw/articles/docmesh-config-examples-v0.1.0.md`
  - `raw/articles/docmesh-config-env-example-v0.1.0.txt`
  - `entities/docmesh-config.md`
  - `comparisons/docmesh-config-vs-docmesh-py-core.md`
- 업데이트 파일:
  - `concepts/settings-system.md` — 환경변수 전용 로딩 계약과 패키지별 환경 키 차이 반영
  - `concepts/health-check-pattern.md` — policy metadata와 실제 check 실행 경계 반영
  - `concepts/sensitive-value-masking.md` — 별도 패키지의 secret-safe 출력 계약 반영
  - `concepts/docmesh-sdk-overview.md` — 현재 공개 설정·조립 API 및 패키지 경계 반영
  - `index.md` — 23개 페이지, 실제 raw source 6건으로 갱신
- 검증 중 기존 `raw/project-docs/api.md`, `sdk.md`, `test.md` 대상 문서가 제거되어 관련 source 참조 14건이 깨진 상태임을 확인했으나, 선택한 경계 중심 수집 범위에서는 대량 정리하지 않음

## [2026-07-17] update | PostgreSQL DSN deprecation

- `POSTGRES_DSN`과 개별 연결 필드의 혼용 금지 계약 반영
- 신규 설정·예제는 `POSTGRES_HOST`/`PORT`/`DB`/`USER`/`PASSWORD` 방식으로 통일
- 업데이트 파일:
  - `concepts/settings-system.md`
  - `concepts/test-strategy.md`
  - `entities/postgres.md`
- 유지 확인: `index.md` 페이지 수 변화 없음

## [2026-06-19] ingest | docs/sdk.md

- `raw/project-docs/sdk.md`는 living doc 심볼릭 링크로 최신 본문을 그대로 참조
- 업데이트 파일:
  - `concepts/docmesh-sdk-overview.md` — 표준 사용 흐름, 빠른 시작의 전제, 소비자용 문서 진입 순서 보강
  - `concepts/service-factory-registry.md` — 필요한 서비스만 생성, readiness 구성, `close_all()`, NATS 비동기 사용 팁 반영
  - `entities/nats.md` — 소비 프로젝트 관점의 `NatsConnectionBuilder` 사용법과 비동기 연결 패턴 추가
- 유지 확인:
  - `index.md` — 총 페이지 수 변화 없음 (`21`)

## [2026-06-19] ingest | docs/config.md

- `raw/project-docs/config.md`는 living doc 심볼릭 링크로 최신 본문을 그대로 참조
- 업데이트 파일:
  - `concepts/settings-system.md` — `KEYCLOAK_JWKS_CACHE_TTL_SECONDS`, 프로비저닝 인증 모드, SQLite 상대경로, `DOCMESH_ENV=integration` 규칙 반영
  - `concepts/keycloak-auth-flow.md` — JWKS TTL/refresh 동작과 key rotation 대응 설명 보강
- 유지 확인:
  - `entities/sqlite.md` — config 문서와 이미 합치되는 SQLite 요구사항(상대경로, WAL, busy timeout, `:memory:`) 재확인
  - `index.md` — 총 페이지 수 변화 없음 (`21`)

## [2026-06-19] ingest | docs/api.md

- `raw/project-docs/api.md`는 living doc 심볼릭 링크로 최신 본문을 그대로 참조
- 생성 파일:
  - `concepts/observability-utilities.md` — `build_service_log_event()` 구조화 로그 유틸리티 정리
  - `concepts/serialization-and-snapshots.md` — `to_serializable()`와 `build_settings_snapshot()` 정리
  - `concepts/pagination-and-retry.md` — `Page`와 `retry_call()` 공통 유틸리티 정리
- 업데이트 파일:
  - `concepts/docmesh-sdk-overview.md` — 공개 API 범위를 범용 유틸리티까지 확장 반영
  - `concepts/service-factory-registry.md` — 표준 예외 계약 및 관측성 연결 보강
  - `index.md` — Concepts 섹션/Total pages 갱신

## [2026-06-19] ingest | docs/prd.md 재흡수

- raw source drift 확인: `docs/prd.md`와 기존 `raw/articles/prd.md`의 sha256 불일치 확인 후 raw source 갱신
- 갱신 파일:
  - `raw/articles/prd.md` — SQLite, 컴포넌트 구성, 완료 기준, 위험/대응이 반영된 최신 PRD 본문 + sha256 갱신
  - `concepts/docmesh-sdk-overview.md` — PRD 기준 컴포넌트 맵 및 SQLite/PRD 문서 역할 반영
  - `concepts/keycloak-auth-flow.md` — scope/refresh token/부분 클레임/오류 구분 요구사항 반영
  - `concepts/keycloak-provisioning.md` — 신규 생성. 선언형 프로비저닝, Dry-run, 멱등성, 부분 실패 계약 정리
  - `concepts/test-strategy.md` — SQLite/프로비저닝/uv run pytest 기반 최신 검증 계약 반영
  - `entities/sqlite.md` — 상대경로, read-only, WAL, 잘못된 경로 요구사항 반영
  - `index.md` — Concepts 섹션과 Total pages 갱신

## [2026-06-16] query | 다음 개발 우선순위 재평가

- 질의: "다음 개발 할 것은?"
- 근거 확인:
  - `uv run pytest -q` → 46 passed, 10 warnings
  - `pytest -q` → 가상환경 밖 의존성 부재로 collection 실패
  - `test_integration_services.py` 의 `pytest.mark.keycloak`, `pytest.mark.health` 미등록 경고 확인
- 업데이트 파일:
  - `queries/future-development-roadmap.md` — 테스트 실행 계약, 마커 등록, 문서-구현 drift 기준으로 우선순위 재검증

## [2026-06-16] update | 테스트 실행 계약 정리

- 사용자 지시: 기존 로드맵의 1번(P0 테스트 체계 안정화) 진행
- 변경 사항:
  - `pyproject.toml` — `unit`, `integration`, `security`, `keycloak`, `health` pytest 마커 등록
  - `docs/test.md` — 표준 실행 명령을 `uv run pytest` 기준으로 갱신
  - `test_docmesh_py_core/test_project_contract.py` — 마커 등록/문서 실행 계약 회귀 테스트 추가
- 검증:
  - `uv run pytest -q test_docmesh_py_core/test_project_contract.py` → green
  - `uv run pytest -q` → 48 passed, 1 warning

## [2026-06-16] update | Keycloak 테스트 파일 분리

- 사용자 지시: 기존 로드맵의 2번 진행
- 변경 사항:
  - `test_docmesh_py_core/test_security.py` 신규 추가 — 인증 실패 메시지 마스킹 회귀 테스트 분리
  - `test_docmesh_py_core/test_keycloak_provisioning.py` 신규 추가 — dry-run/created/updated/failed provisioning 테스트 분리
  - `test_docmesh_py_core/test_keycloak.py` — 토큰 획득/JWT 검증 중심으로 정리, provisioning/security 테스트 제거
  - `test_docmesh_py_core/test_project_contract.py` — 문서가 기대하는 테스트 파일 구조 회귀 테스트 추가
- 검증:
  - `uv run pytest -q test_docmesh_py_core/test_project_contract.py test_docmesh_py_core/test_security.py test_docmesh_py_core/test_keycloak_provisioning.py test_docmesh_py_core/test_keycloak.py` → 12 passed
  - `uv run pytest -q` → 50 passed, 1 warning

## [2026-06-16] update | 헬스체크 병렬 옵션 추가

- 사용자 지시: 기존 로드맵의 3번 진행
- 변경 사항:
  - `docmesh_py_core/health.py` — `check_all_services(..., parallel=True)` 옵션 추가
  - 병렬 모드에서도 `services` 반환 순서는 입력 순서 유지
  - 병렬 모드에서도 required 서비스 실패 시 마스킹된 `HealthCheckError` 보장
  - `test_docmesh_py_core/test_health.py` — 병렬 실행/입력 순서/required failure 마스킹 회귀 테스트 추가
  - `docs/test.md`, `concepts/health-check-pattern.md` — 병렬 health-check 동작 문서화
- 검증:
  - `uv run pytest -q test_docmesh_py_core/test_health.py` → 4 passed
  - `uv run pytest -q` → 52 passed, 1 warning

## [2026-06-11] query | 향후 개발 로드맵 제안

- 질의: "향후 개발할 내용은? 개선할 점이나 신규 기능 등"
- 생성 파일:
  - `queries/future-development-roadmap.md` — 테스트 안정화, 관측성, 인증/저장소 고도화, 공통 유틸리티 확장 우선순위 정리
- 업데이트 파일:
  - `index.md` — Queries 섹션 등록, Total pages=16

## [2026-06-11] update | SDK 소비자 문서 구조 반영

- `docs/sdk.md` 추가 반영: `raw/project-docs/sdk.md` 심볼릭 링크 생성
- `docs/api.md` 수정 반영: `raw/project-docs/api.md` 최신 상태 참조 유지
- `raw/project-docs/config.md`, `raw/project-docs/test.md` 링크도 함께 정비
- 업데이트 파일:
  - `concepts/docmesh-sdk-overview.md` — 소비 프로젝트용 문서 구조(`sdk.md`/`api.md` 역할 분리) 추가, top-level import와 지원 서비스 최신화
  - `concepts/settings-system.md` — SQLite optional settings와 `SQLITE_*` 규칙 반영
  - `concepts/service-factory-registry.md` — `create_client(...)` 기준으로 예제 수정, SQLite 서비스 추가
  - `entities/sqlite.md` — SQLite 엔티티 페이지 신규 생성
  - `index.md` — SQLite 엔티티 등록, Total pages=15, Raw sources=5

## [2026-06-11] update | SQLite 적용 설계안 수정

- 사용자 피드백 반영: backend 선택 스위치(`DOCMESH_DB_BACKEND`) 제안 제거
- 업데이트 파일:
  - `queries/sqlite-adoption-plan.md` — switch 없는 SQLite 적용 방향으로 수정

## [2026-06-11] query | SQLite 적용 설계안

- 질의: "wiki를 참고하여 sqlite를 적용하면 어떻게 만들거야?"
- 생성 파일:
  - `queries/sqlite-adoption-plan.md` — SQLite 설정, 팩토리, 헬스체크, 테스트 설계안
- 업데이트 파일:
  - `index.md` — Queries 섹션 등록, Total pages=14

## [2026-06-10] ingest | docs/ 프로젝트 문서 4종 흡수

- `docs/prd.md` → `raw/articles/prd.md` (sha256 프론트매터 포함, 불변 원본)
- `docs/api.md` → `raw/project-docs/api.md` (심볼릭 링크, 코드와 함께 변함)
- `docs/config.md` → `raw/project-docs/config.md` (심볼릭 링크)
- `docs/test.md` → `raw/project-docs/test.md` (심볼릭 링크)
- 보강된 페이지 (concepts/):
  - `settings-system.md` — MAX_RETRIES·REQUEST_TIMEOUT 변수 전체 추가, 교차 검증 규칙·체크리스트 보강
  - `test-strategy.md` — 전체 테스트 파일 구조, pytest 마커, 릴리스 체크리스트 추가
- 보강된 페이지 (entities/):
  - `minio.md` — REQUEST_TIMEOUT_SECONDS, MAX_RETRIES 추가
  - `milvus.md` — CONNECT_TIMEOUT, REQUEST_TIMEOUT, MAX_RETRIES 추가
  - `ollama.md` — MAX_RETRIES 추가
  - `langfuse.md` — REQUEST_TIMEOUT, MAX_RETRIES 추가
  - 6개 엔티티 전체: sources frontmatter 업데이트
- `index.md`: Raw sources 카운트(4) 추가



- 소스 스캔: `docmesh_py_core/` 전체 5개 모듈 + 테스트 6개 파일
- 생성 페이지 (concepts/):
  - `docmesh-sdk-overview.md` — SDK 전체 구조
  - `settings-system.md` — pydantic-settings 계층 및 환경 변수 목록
  - `service-factory-registry.md` — ServiceClientWrapper, NatsConnectionBuilder
  - `keycloak-auth-flow.md` — 토큰 발급, JWT 검증, 사용자 정보 추출
  - `health-check-pattern.md` — 다중 서비스 헬스체크
  - `sensitive-value-masking.md` — 민감 정보 자동 마스킹
  - `test-strategy.md` — mock 레벨 + DOCMESH_ENV=integration 패턴
- 생성 페이지 (entities/):
  - `keycloak.md`, `nats.md`, `postgres.md`, `minio.md`,
  - `milvus.md`, `ollama.md`, `langfuse.md`
- `index.md` 업데이트: 13개 페이지 등록

## [2026-06-10] create | Wiki initialized

- Domain: Python 기반 범용 SDK (`docmesh-py-core`) 설계 및 개발 지식베이스
- 다루는 영역: 서비스 연결 관리, 인증 & 사용자, 공통 유틸리티, 테스트 전략
- 생성 파일:
  - `SCHEMA.md` — 도메인 정의, 컨벤션, 태그 taxonomy, 페이지 임계값
  - `index.md` — 섹션별 콘텐츠 카탈로그
  - `log.md` — 이 파일
  - `raw/articles/`, `raw/papers/`, `raw/transcripts/`, `raw/assets/`
  - `entities/`, `concepts/`, `comparisons/`, `queries/`
