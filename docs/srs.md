# docmesh-py-core 소프트웨어 요구사항 정의서 (SRS)

## 1. 문서 목적과 적용 범위

이 문서는 `docmesh-py-core` v0.3.0의 **검증 가능한 소프트웨어 요구사항**을 정의한다. 제품의 목적·목표·비목표와 사용자 가치는 [PRD](./prd.md)를 따른다. 공개 API의 정확한 시그니처와 사용 예제는 [API Reference](./api.md), 환경변수 이름과 값 규칙은 [Configuration Guide](./config.md)를 따른다.

본 SRS의 대상은 Keycloak, PostgreSQL, SQLite, MinIO, Milvus, Ollama, Langfuse, NATS 연결을 위한 설정, client 생성, lifecycle, 상태 확인, 인증, 보안, 관측성 기능이다.

### 1.1 용어

| 용어 | 의미 |
| --- | --- |
| 서비스 | `Service` enum으로 식별되는 지원 외부 시스템 하나 |
| 설정 | 환경변수에서 파싱·검증한 서비스별 config model |
| 선택 서비스 | runtime 또는 loader에 명시적으로 포함한 서비스 |
| 필수 서비스 | 준비 상태가 아니면 startup 또는 집계 healthcheck를 실패시켜야 하는 서비스 |
| 대안 서비스 그룹 | 그룹 안에서 하나 이상이 선택·구성되어야 하는 서비스 집합 |
| 동기 bundle | 동기 서비스의 config, client, check, close를 묶는 `ServiceBundle` |
| 비동기 runtime | 동기·비동기 서비스를 함께 관리하는 `ServiceRuntime` |

## 2. 시스템 경계

### 2.1 포함 기능

- 환경변수 기반 설정 로딩, 사전 진단, 서비스 요구 조합 검증
- 서비스별 factory 또는 NATS builder 생성
- 동기 `ServiceBundle` 및 비동기 `ServiceRuntime` lifecycle 관리
- 개별·집계 healthcheck와 JSON-safe 결과 표현
- 구조화 오류, 재시도 helper, 함수 경계 로깅, 민감정보 마스킹
- Keycloak Access Token 획득, JWT 검증·사용자 정보 추출
- Keycloak Realm, Client, Realm Role, Client Role 프로비저닝

### 2.2 제외 기능

- 외부 서비스 설치·배포 자동화
- 데이터베이스 마이그레이션 및 업무 스키마 관리
- 업무 리소스의 생성·삭제 정책
- 애플리케이션 도메인 로직

## 3. 기능 요구사항

### FR-1. 환경 설정 로딩 및 검증

| ID | 요구사항 |
| --- | --- |
| FR-1.1 | 모든 서비스 연결 설정은 환경변수 또는 `load_service_configs(env=...)`에 전달한 mapping에서 읽어야 한다. |
| FR-1.2 | 설정 model은 생성 시 필수값 누락, 공백 문자열, 타입 오류 및 값 범위 위반을 검증해야 한다. 공백 문자열은 미설정 값으로 취급해야 한다. |
| FR-1.3 | direct `*Config()` 생성의 validation 실패는 Pydantic `ValidationError`로 노출해야 한다. |
| FR-1.4 | `load_service_configs()` 경로의 validation 실패는 구조화된 `ConfigIssue`를 포함하는 `ConfigError`로 래핑해야 한다. |
| FR-1.5 | 서비스 선택을 생략한 `load_service_configs()`는 지원 서비스 전체를 로드해야 하며, 선택을 지정하면 선택된 서비스만 로드하고 나머지는 `None`으로 유지해야 한다. |
| FR-1.6 | `load_available_service_configs()`는 관련 환경변수가 전혀 없는 후보 서비스는 건너뛰고, 일부만 존재하는 부분 설정은 오류로 처리해야 한다. |
| FR-1.7 | `validate_service_requirements()`는 필수 서비스와 `one_of` 대안 서비스 그룹을 선언적으로 검증해야 한다. |
| FR-1.8 | `require_minio_bucket()`은 bucket이 필요한 소비 애플리케이션만 `MINIO_BUCKET` 필수 검증을 opt-in으로 적용할 수 있어야 한다. |
| FR-1.9 | `diagnose_services()`는 client 생성 전 서비스별 `absent`, `complete`, `partial`, `invalid` 상태와 secret-safe issue를 반환해야 한다. |
| FR-1.10 | `diagnose_services()`는 `RuntimePlan`을 사용하여 선택, 필수, 대안 그룹 및 production placeholder 위험을 사전 검증할 수 있어야 한다. |

### FR-2. 서비스 client 생성과 lifecycle 조립

| ID | 요구사항 |
| --- | --- |
| FR-2.1 | 시스템은 Keycloak, PostgreSQL, SQLite, MinIO, Milvus, Ollama, Langfuse, NATS의 client 생성을 지원해야 한다. |
| FR-2.2 | 각 서비스는 다른 서비스의 생성 여부와 독립적으로 생성할 수 있어야 한다. |
| FR-2.3 | 서비스별 `create_*_client()`는 해당 SDK client 또는 `check()`·`close()`를 제공하는 wrapper를 생성해야 한다. |
| FR-2.4 | PostgreSQL과 SQLite는 각각 `create_postgres_client()`와 `create_sqlite_client()`라는 별도 factory를 사용해야 한다. |
| FR-2.5 | PostgreSQL과 SQLite factory는 제품별 SQLAlchemy engine 옵션 및 connect arguments 확장을 지원해야 한다. |
| FR-2.6 | NATS factory는 `NatsConnectionBuilder`를 반환해야 하며 실제 네트워크 연결은 `connect()`, `ping()`, 또는 `check()` 시점까지 지연해야 한다. |
| FR-2.7 | 종료가 필요한 client는 명시적인 `close()` 인터페이스를 제공해야 한다. |
| FR-2.8 | `assemble_services()`는 선택 서비스의 config, clients, checks 및 일괄 종료 인터페이스를 가진 동기 `ServiceBundle`을 생성해야 한다. |
| FR-2.9 | 동기 조립은 선택적으로 startup healthcheck를 수행해야 하며, 생성 또는 startup healthcheck 실패 시 이미 만든 자원을 정리해야 한다. |
| FR-2.10 | `assemble_service_runtime()`은 NATS를 포함한 동기·비동기 서비스를 함께 관리하는 `ServiceRuntime`을 생성해야 한다. |
| FR-2.11 | `ServiceRuntime`은 동기 및 awaitable healthcheck·종료 함수를 모두 처리해야 하며, 실패 시 생성된 client를 best-effort로 정리해야 한다. |
| FR-2.12 | runtime에 저장되는 동기 wrapper와 NATS builder는 `service_name`, `check()`, `close()`를 제공하는 `ServiceHandle` 계약을 충족해야 한다. |

### FR-3. Runtime plan과 선택 정책

| ID | 요구사항 |
| --- | --- |
| FR-3.1 | `RuntimePlan`은 하나 이상의 서비스를 선택해야 한다. |
| FR-3.2 | `RuntimePlan`은 중복 서비스 선택, 빈 대안 그룹, 선택되지 않은 서비스를 포함하는 대안 그룹을 조립 전에 거부해야 한다. |
| FR-3.3 | `HealthcheckPolicy`는 startup check 실행 여부, 병렬 실행, 서비스별 timeout 및 전체 timeout을 선언할 수 있어야 한다. |
| FR-3.4 | 0 이하의 healthcheck timeout은 plan 생성 또는 조립 전에 거부해야 한다. |
| FR-3.5 | `ServiceRuntime.require()`는 미선택 서비스와 선택됐지만 초기화되지 않은 서비스를 구분 가능한 공개 오류로 보고해야 한다. |

### FR-4. SQLite 동작

| ID | 요구사항 |
| --- | --- |
| FR-4.1 | SQLite 설정과 factory는 파일 경로 및 `:memory:` 데이터베이스를 지원해야 한다. |
| FR-4.2 | 상대 SQLite 경로는 현재 작업 디렉터리를 기준으로 해석해야 한다. |
| FR-4.3 | 읽기 전용, WAL, Busy Timeout은 환경변수로 제어할 수 있어야 한다. |
| FR-4.4 | SQLite healthcheck는 `SELECT 1`을 사용해야 한다. |
| FR-4.5 | 라이브러리는 SQLite 파일의 상위 디렉터리를 자동 생성하면 안 된다. |

### FR-5. 상태 확인

| ID | 요구사항 |
| --- | --- |
| FR-5.1 | 시스템은 각 지원 서비스의 상태를 확인하는 `check()` 경로를 제공해야 한다. |
| FR-5.2 | `check_all_services()`와 `async_check_all_services()`는 다수 서비스 상태를 집계해야 한다. |
| FR-5.3 | 서비스별 상태에는 최소 `service`, `ok`, `latency_ms`, `required`, `error`, `error_type`을 포함해야 한다. |
| FR-5.4 | healthcheck 오류 원인과 집계 결과에는 마스킹되지 않은 민감정보가 포함되면 안 된다. |
| FR-5.5 | 집계 API는 `required_services` 또는 runtime 선택 정책으로 필수 서비스 실패를 구분해야 한다. |
| FR-5.6 | 필수 서비스 실패는 해당 서비스 상태 객체를 포함하는 `HealthCheckError`를 발생시켜야 하며, 선택 서비스 실패는 결과 객체에 반영해야 한다. |
| FR-5.7 | 집계 healthcheck는 병렬 실행을 지원해야 하며, 병렬 실행 결과도 입력 서비스 순서를 유지해야 한다. |
| FR-5.8 | 집계 결과와 서비스 상태는 JSON-friendly dict 변환을 제공해야 한다. |
| FR-5.9 | 비동기 집계 healthcheck는 동기 함수와 awaitable 함수를 모두 처리해야 한다. |

### FR-6. 오류 처리, 재시도 및 관측성

| ID | 요구사항 |
| --- | --- |
| FR-6.1 | 시스템은 설정, client 생성·wrapper, healthcheck, runtime plan·lookup, 가용성, startup, shutdown 오류를 구분 가능한 공개 타입으로 제공해야 한다. |
| FR-6.2 | 필수 환경변수 누락 오류는 원인이 된 환경변수 키를 식별해야 한다. |
| FR-6.3 | `retry_call()`은 재시도 가능한 동기 operation에 대해 횟수 제한과 지수 backoff를 지원해야 한다. |
| FR-6.4 | Keycloak의 영구 인증 오류는 자동 재시도하면 안 되며, 일시적 오류는 재시도 가능해야 한다. |
| FR-6.5 | `configure_logging()`과 `build_service_log_event()`는 서비스 연결·토큰 시도 결과를 구조화 로그 이벤트로 기록할 수 있어야 한다. |
| FR-6.6 | 라이브러리가 제어하는 wrapper, healthcheck, 구조화 이벤트의 `error`와 민감 `extra` 경로는 비밀번호, 토큰, Secret Key, DSN/URI 민감값을 마스킹해야 한다. |
| FR-6.7 | `build_service_log_event(host=...)`와 generic 함수 경계 logging에 전달되는 값은 자동 secret 정제 대상이 아니므로, 해당 호출자는 secret-safe 값을 전달해야 한다. |

최소 공개 오류 범위는 `ConfigError`, `ServiceClientError`, `ServiceClientWrapperError`, `HealthCheckError`, `KeycloakTokenConfigurationError`, `KeycloakTokenAuthenticationError`, `KeycloakTokenTemporaryError`, `KeycloakTokenError`, `TokenValidationError`, `InvalidRuntimePlanError`, `UnknownServiceError`, `ServiceLookupError`, `ServiceNotSelectedError`, `ServiceNotInitializedError`, `ServiceUnavailableError`, `StartupCheckError`, `ShutdownError`, `ServiceCloseError`를 포함해야 한다.

### FR-7. Keycloak 프로비저닝

| ID | 요구사항 |
| --- | --- |
| FR-7.1 | `KeycloakProvisioner`는 Admin client를 통해 Realm, Client, Realm Role, Client Role 생성·갱신 orchestration을 수행해야 한다. |
| FR-7.2 | 동일 선언을 반복 적용해도 동일한 최종 상태를 보장해야 한다. |
| FR-7.3 | 선언에서 제거된 원격 리소스를 자동으로 삭제하면 안 된다. |
| FR-7.4 | 실제 변경 없이 계획만 반환하는 dry-run을 제공해야 한다. |
| FR-7.5 | 결과는 `created`, `updated`, `unchanged`, `failed`, `planned` 상태를 구분해야 한다. |
| FR-7.6 | 부분 실패 후에도 재실행하여 목표 상태에 도달할 수 있어야 한다. |

### FR-8. Keycloak Access Token 획득

| ID | 요구사항 |
| --- | --- |
| FR-8.1 | `KeycloakAuthService`는 OIDC Token Endpoint에서 Access Token을 획득해야 한다. |
| FR-8.2 | 기본 grant는 `password`여야 하며 `client_credentials` grant도 명시적으로 지원해야 한다. |
| FR-8.3 | 선택적 `scope` 전달을 지원해야 한다. |
| FR-8.4 | 성공 결과는 최소 Access Token, Token Type, Expires In을 포함해야 한다. |
| FR-8.5 | 실패는 설정 오류, 인증 실패, 일시적 오류로 구분해야 한다. |
| FR-8.6 | Access Token 및 Refresh Token 원문은 로그, 예외, 구조화 이벤트에 노출되면 안 된다. |
| FR-8.7 | `password` grant에서 username/password 함수 인자가 제공되면 이를 우선 사용하고, 생략되면 config의 `token_username`/`token_password`를 사용해야 한다. |

### FR-9. JWT 검증 및 사용자 정보 추출

| ID | 요구사항 |
| --- | --- |
| FR-9.1 | Bearer Token 형식 및 JWT 문자열 입력을 지원해야 한다. |
| FR-9.2 | 사용자 정보 추출 전에 서명, 만료, issuer 및 선택적 audience를 검증해야 한다. |
| FR-9.3 | HS256과 RS256 검증 경로를 지원해야 한다. |
| FR-9.4 | RS256 검증은 JWKS cache와 refresh를 지원해야 한다. |
| FR-9.5 | 결과는 `sub`, `preferred_username`, `email`, `given_name`, `family_name`, `name`, `realm_roles`, `client_roles`, `claims` 표준 필드를 제공해야 한다. |
| FR-9.6 | `sub`가 없을 때 `jti`를 대체 식별자로 사용할 수 있어야 한다. |
| FR-9.7 | Realm Role과 Client Role은 분리해 반환해야 한다. |
| FR-9.8 | 서명 실패, 만료, 필수 claim 누락, 미지원 알고리즘은 구분 가능한 `TokenValidationError` 계열 오류로 보고해야 한다. |

## 4. 보안 요구사항

| ID | 요구사항 |
| --- | --- |
| SR-1 | 민감정보는 환경변수 또는 Secret 관리 기능을 통해 주입해야 한다. |
| SR-2 | production으로 판정되는 환경에서는 TLS 검증을 기본 활성화해야 한다. |
| SR-3 | production 환경에서는 `KEYCLOAK_VERIFY_SSL=false`, `MINIO_SECURE=false`, `MILVUS_SECURE=false`를 허용하면 안 된다. |
| SR-4 | DSN/URI를 출력할 때 사용자명, 비밀번호, 토큰 및 민감 query parameter를 마스킹해야 한다. |
| SR-5 | 환경변수 원문, Access Token, Refresh Token 원문을 로그·관측성 이벤트에 기록하면 안 된다. |
| SR-6 | `build_service_log_event()`의 `host`와 `log_function_boundary()`가 기록하는 예외 메시지는 자동 정제 대상이 아니므로, 호출자 경계에서 secret을 제거해야 한다. |

## 5. 비기능 요구사항

| ID | 요구사항 |
| --- | --- |
| NFR-1 | 라이브러리는 Python 3.11 이상을 지원해야 한다. |
| NFR-2 | 서비스 healthcheck는 독립적으로 실행 가능해야 하며 집계 시 병렬 실행을 지원해야 한다. |
| NFR-3 | 반복 연결·종료 후 client 또는 connection 자원이 누수되면 안 된다. |
| NFR-4 | PostgreSQL 연결 pool과 NATS 재연결 정책은 설정·SDK 확장 경로로 조정 가능해야 한다. |
| NFR-5 | 라이브러리는 소비 애플리케이션의 이벤트 루프를 임의로 생성하거나 종료하면 안 된다. |
| NFR-6 | 외부 서비스 없이 환경변수 validation, 진단, 마스킹, logging, runtime plan을 단위 테스트할 수 있어야 한다. |
| NFR-7 | 실제 외부 서비스 연동 검증은 pytest `integration` marker로 단위 테스트와 분리해야 한다. |

## 6. 인수 기준과 추적성

다음 항목은 해당 요구사항의 최소 인수 기준이다.

| 인수 기준 | 추적 요구사항 |
| --- | --- |
| 8개 서비스 설정 객체의 생성과 선택 로딩 | FR-1, FR-2 |
| 필수 환경변수 누락, 공백, 타입·범위 오류, partial 설정 진단 | FR-1 |
| runtime plan 선택·대안 그룹·timeout 거부 | FR-3 |
| PostgreSQL/SQLite factory 및 SQLite 메모리·읽기 전용·경로 동작 | FR-2, FR-4 |
| 서비스 health 결과 형식, 병렬 순서, 필수 실패 처리 | FR-5 |
| startup 실패 정리와 client 종료 인터페이스 | FR-2, NFR-3 |
| 민감정보 마스킹과 production TLS 제약 | FR-6, SR-1~SR-6 |
| Keycloak provisioning 생성·멱등성·dry-run·부분 실패 | FR-7 |
| Keycloak token 획득의 성공·인증 실패·일시 오류 처리 | FR-6, FR-8 |
| JWT 사용자 정보, algorithm/claim 오류, JWKS TTL·rotation | FR-9 |
| `configure_logging`, `retry_call`, `build_service_log_event` | FR-6 |
| pytest `integration` marker 선택 계약 | NFR-6, NFR-7 |

## 7. 문서 책임 분리

- [PRD](./prd.md): 목적, 사용자 가치, 제품 목표, 범위, 비목표, 성공 지표
- 본 SRS: 구현·검증 가능한 기능, 보안·비기능 요구사항, 인수 기준
- [Configuration Guide](./config.md): 환경변수 값과 validation 세부 규칙
- [API Reference](./api.md): 공개 API의 시그니처, 반환값, 오류, lifecycle 계약
- [API Examples](./examples.md): 소비 애플리케이션의 통합 예시
