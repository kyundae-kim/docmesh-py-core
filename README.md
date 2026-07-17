# docmesh-py-core

`docmesh-py-core`는 DocMesh 계열 Python 애플리케이션이 외부 서비스를 **일관된 설정 방식**, **서비스별 생성 함수**, **표준 헬스체크**, **안전한 인증/마스킹 정책**으로 연결할 수 있게 돕는 공개용 라이브러리입니다.

이 패키지는 다음 문제를 해결합니다.

- 서비스별 환경변수 로딩/검증 중복
- PostgreSQL, SQLite, MinIO, Milvus, Ollama, Langfuse, NATS, Keycloak 연동 방식 불일치
- Keycloak 토큰 재시도와 공통 retry helper의 중복 구현
- 토큰, 비밀번호, DSN 같은 민감정보의 로그 노출 위험
- Keycloak 토큰 획득/JWT 검증/사용자 정보 추출 코드 중복

## 지원 범위

v0.3.0 기준 주요 기능:

- 환경변수 기반 설정 로딩 및 검증
- 네트워크 연결 전 설정 진단과 typed `RuntimePlan`
- 서비스별 클라이언트 생성 인터페이스
- 개별/집계 헬스체크
- 동기 `ServiceBundle` 및 비동기 `ServiceRuntime` lifecycle 관리
- Keycloak Access Token 획득
- JWT 검증 및 표준 사용자 정보 추출
- Keycloak Realm/Client/Role 프로비저닝
- 민감정보 마스킹 유틸리티

## 설치

### uv

```bash
uv add git+https://github.com/kyundae-kim/docmesh-py-core.git
```

브랜치/태그/커밋을 고정하려면:

```bash
uv add git+https://github.com/kyundae-kim/docmesh-py-core.git@main
uv add git+https://github.com/kyundae-kim/docmesh-py-core.git@v0.2.0
```

### 저장소를 직접 열어 작업할 때

```bash
uv sync
```

요구사항:

- Python 3.11+

## 빠른 시작

이 패키지는 **assembly-first, direct-api-when-needed** 정책을 따릅니다.

기존 `docmesh_py_core.config`와 `docmesh_py_core.factories` 모듈은 import 호환성을 위한 호환 facade입니다. 신규 코드는 package root에서 공개 API를 import하고, 비동기 조립에는 typed `RuntimePlan`을 사용하세요. `diagnose_services()`와 `assemble_service_runtime()`의 legacy 선택 인자는 v0.4.0 제거를 목표로 합니다.

- 애플리케이션 startup/shutdown에서 서비스 lifecycle을 관리할 때는 `assemble_services()` 또는 `assemble_service_runtime()`을 먼저 선택합니다.
- Keycloak 인증처럼 특정 기능만 사용하거나, CLI·배치·테스트에서 SDK 옵션과 lifecycle을 직접 제어해야 할 때만 서비스별 config/factory API를 사용합니다.

이 정책에 따라 보통 아래 세 가지 방식으로 시작합니다.

### A. 권장: 동기 서비스 assembly 경로

적합한 상황:

- 애플리케이션 startup에서 동기 서비스 여러 개를 함께 조립함
- 선언적 `required` / `one_of` 검증과 startup healthcheck가 필요함
- 생성된 서비스의 종료를 하나의 bundle로 관리하고 싶음

기본 순서:

1. 환경변수 준비
2. `assemble_services()`로 설정 탐색, 요구조건 검증, client 생성을 수행
3. 필요하면 `check_on_startup=True`로 startup healthcheck 수행
4. context manager 종료 시 생성된 client를 정리

#### 예시: SQLite 조립

```python
from docmesh_py_core import assemble_services

bundle = assemble_services(
    {"SQLITE_PATH": ":memory:"},
    services={"sqlite"},
    required={"sqlite"},
    check_on_startup=True,
)

with bundle:
    sqlite = bundle.clients["sqlite"]
    with sqlite.connect() as conn:
        conn.exec_driver_sql("SELECT 1")
```

### B. 권장: 비동기 runtime assembly 경로

적합한 상황:

- NATS를 포함함
- async healthcheck, timeout, best-effort async cleanup이 필요함
- FastAPI 등 async lifespan에서 서비스를 함께 관리함

```python
from docmesh_py_core import HealthcheckPolicy, RuntimePlan, Service, assemble_service_runtime

plan = RuntimePlan(
    services=(Service.SQLITE.required(), Service.NATS.required()),
    healthcheck=HealthcheckPolicy(on_startup=True, timeout_seconds=5),
)
runtime = await assemble_service_runtime(
    {
        "SQLITE_PATH": ":memory:",
        "NATS_SERVERS": "nats://localhost:4222",
    },
    plan=plan,
)

async with runtime:
    nats = runtime.require(Service.NATS)
```

### C. 필요 시: 서비스별 direct API 경로

적합한 상황:

- Keycloak 토큰/JWT처럼 특정 기능만 직접 사용함
- CLI·배치·테스트에서 특정 SDK의 옵션 또는 lifecycle을 직접 제어함
- aggregate assembly가 제공하지 않는 SDK별 확장 hook이 필요함

#### 예시: Keycloak 토큰 획득

```python
from docmesh_py_core import CommonConfig, KeycloakAuthService, KeycloakConfig

common = CommonConfig()
keycloak = KeycloakConfig()
auth = KeycloakAuthService(keycloak)

token = auth.fetch_access_token(username="alice", password="wonderland")

print(common.env)
print(token.token_type, token.expires_in)
```

포인트:

- 서비스별 `*Config()` 직접 생성은 pydantic `ValidationError`를 그대로 발생시킵니다.
- `KeycloakAuthService`, `KeycloakProvisioner`는 direct API가 적합한 대표 사례입니다.

#### 예시: PostgreSQL factory 직접 사용

적합한 상황:

- PostgreSQL 한 서비스만 직접 구성함
- SQLAlchemy `engine_options` 또는 `client_factory`를 직접 제어함
- CLI·배치·단위 테스트에서 aggregate lifecycle이 필요하지 않음

기본 순서:

1. 환경변수 준비
2. `load_service_configs(services={"postgres"})`로 PostgreSQL 설정 로딩/검증
3. 필요한 서비스만 `create_*_client()`로 생성
4. 시작 시점에 `check()` 또는 `check_all_services()` 호출
5. 종료 시 `close_service_clients()` 또는 개별 `close()` 호출

#### 예시: PostgreSQL 사용

```python
from docmesh_py_core import close_service_clients, create_postgres_client, load_service_configs

settings = load_service_configs(services={"postgres"})
postgres = create_postgres_client(settings.require_postgres())

postgres.check()

with postgres.connect() as conn:
    conn.exec_driver_sql("SELECT 1")

close_service_clients([postgres])
```

#### 예시: SQLite 사용

```python
from docmesh_py_core import create_sqlite_client, load_service_configs

settings = load_service_configs(services={"sqlite"})
sqlite = create_sqlite_client(settings.require_sqlite())

sqlite.check()

with sqlite.connect() as conn:
    conn.exec_driver_sql("SELECT 1")

sqlite.close()
```

#### 예시: 필요한 서비스만 선택 로딩하는 direct 경로

적합한 상황:

- 공용 라이브러리/모듈이 특정 서비스 몇 개만 사용함
- 사용하지 않는 서비스 env까지 강제하고 싶지 않음
- 테스트/로컬 도구/부분 기능 앱에서 설정 결합을 줄이고 싶음

기본 순서:

1. 환경변수 준비
2. `load_service_configs(services={...})`로 필요한 서비스만 선택 로딩
3. 로드된 설정만 `create_*_client()`로 조립
4. 필요한 검증만 수행
5. 종료 시 개별 `close()` 또는 `close_service_clients()` 호출

#### 예시: SQLite + NATS만 사용

```python
from docmesh_py_core import create_nats_client, create_sqlite_client, load_service_configs

settings = load_service_configs(
    services={"sqlite", "nats"},
)

sqlite = create_sqlite_client(settings.require_sqlite())
sqlite.check()

builder = create_nats_client(settings.require_nats())

assert settings.keycloak is None
assert settings.minio is None
```

포인트:

- `services`를 지정하면 필요한 서비스만 검증/로딩합니다.
- 선택되지 않은 서비스 설정 필드는 `None`입니다.
- `create_nats_client(...)`는 `NatsConnectionBuilder`를 반환합니다.

### 예시: 서비스별 Keycloak config로 토큰 획득 및 사용자 정보 추출

```python
from docmesh_py_core import KeycloakAuthService, KeycloakConfig

keycloak = KeycloakConfig()
auth = KeycloakAuthService(keycloak)

token = auth.fetch_access_token(username="alice", password="wonderland")
user = auth.extract_user_info("Bearer <jwt>")

print(token.token_type, token.expires_in)
print(user.sub, user.preferred_username)
```

## 공개 API 개요

대표 공개 타입/함수:

- 설정: 서비스별 `*Config`, `ServiceConfigs`, `load_service_configs`, `load_available_service_configs`, `diagnose_services`
- 생성 함수: 8개 서비스의 `create_*_client`
- 계획/카탈로그: `Service`, `ServiceSelection`, `RuntimePlan`, `HealthcheckPolicy`, `SERVICE_CATALOG`
- 런타임: `ServiceBundle`, `ServiceRuntime`, `ServiceHandle`, `assemble_services`, `assemble_service_runtime`
- 헬스/종료: `check_all_services`, `async_check_all_services`, `close_service_clients`, `async_close_service_clients`
- Keycloak: `KeycloakAuthService`, `KeycloakProvisioner`
- 에러: `DocMeshError` 기반 설정·조회·가용성·종료 오류와 Keycloak 인증/JWT 오류

자세한 목록은 [docs/api.md](./docs/api.md)를 참고하세요.

- 환경변수와 조건부 필수값: [docs/config.md](./docs/config.md)
- 복사·응용 가능한 통합 예제: [docs/examples.md](./docs/examples.md)
- 테스트 marker와 실행 방법: [docs/test.md](./docs/test.md)

## 설계 요약

- 애플리케이션 lifecycle에는 `assemble_services()` 또는 `assemble_service_runtime()`을 우선 권장합니다.
- 서비스별 config/factory API는 direct-api-when-needed 경로로 유지합니다.
- `load_service_configs()`는 direct 경로에서 서비스 묶음을 검증하는 기본 로더입니다.
- 서비스 생성은 `ServiceFactoryRegistry` 대신 `create_*_client()` 함수 중심입니다.
- `ServiceClientWrapper`는 `check()`/`close()`/민감정보 마스킹을 표준화합니다.
- NATS만 예외적으로 `NatsConnectionBuilder`를 반환하며 실제 연결은 비동기로 수행됩니다.
