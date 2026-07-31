# docmesh-py-core

`docmesh-py-core`는 DocMesh 계열 Python 애플리케이션이 외부 서비스를 **일관된 설정 방식**, **서비스별 생성 함수**, **표준 헬스체크**, **안전한 인증/마스킹 정책**으로 연결할 수 있게 돕는 공개용 라이브러리입니다.

이 패키지는 다음 문제를 해결합니다.

- 서비스별 환경변수 로딩/검증 중복
- PostgreSQL, SQLite, MinIO, Milvus, Ollama, Langfuse, NATS, Keycloak 연동 방식 불일치
- Keycloak 토큰 재시도와 공통 retry helper의 중복 구현
- 토큰, 비밀번호, DSN 같은 민감정보의 로그 노출 위험
- Keycloak 토큰 획득/JWT 검증/사용자 정보 추출 코드 중복

## 지원 범위

v0.6.0 기준 주요 기능:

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
uv add git+https://github.com/kyundae-kim/docmesh-py-core.git@v0.6.0
```

### 저장소를 직접 열어 작업할 때

```bash
uv sync
```

요구사항:

- Python 3.11+

## 문서 탐색

- [공개 API 레퍼런스](docs/api.md): `docmesh_py_core.__all__` 전체 inventory, signature, 반환·오류·소유권 계약
- [소비자 예제](docs/examples.md): async runtime, FastAPI, CLI, NATS, Keycloak, 관측성 예제
- [설정 가이드](docs/config.md): 공통 및 8개 서비스 환경변수, 조건·기본값·runtime wiring
- [`.env.example`](.env.example): 모든 설정 key를 포함한 주석형 시작 template
- [PRD](docs/prd.md) / [SRS](docs/srs.md): 제품 목표와 추적 가능한 요구사항

## 빠른 시작

이 패키지는 **runtime-plan-first, direct-api-when-needed** 정책을 따릅니다.

`assemble_service_runtime()`을 일반 애플리케이션의 표준 bootstrap 진입점으로 사용합니다. 서비스 선택, 필수 준비 상태, 대안 서비스와 startup healthcheck 정책은 모두 typed `RuntimePlan`에 선언합니다. 설정과 client는 core가 프로세스 환경변수에서 로드하고 조립합니다.

`assemble_services()`는 동기 전용 direct API이며, `plan=...`으로 정책을 전달합니다. CLI·배치처럼 이벤트 루프가 없고 NATS를 사용하지 않는 제한된 통합에만 사용합니다. 동기·비동기 조립 모두 같은 `RuntimePlan`을 정책 입력으로 사용합니다. 서비스별 `*Config`와 `create_*_client()`는 특정 SDK 옵션이나 domain API를 직접 제어해야 할 때 유지되는 저수준 API입니다.

기존 `docmesh_py_core.config`, `docmesh_py_core.settings`, `docmesh_py_core.runtime_plan` 모듈은 import 호환성을 위한 facade입니다. 신규 코드는 설정·진단·runtime plan API를 `docmesh_config`에서, client·lifecycle API를 `docmesh_py_core` package root에서 import하세요. `docmesh_py_core` package root는 `docmesh-config`의 공개 심볼을 재노출하지 않습니다.

### 표준: `RuntimePlan` 기반 bootstrap

1. 선택 서비스의 환경변수를 프로세스에 설정합니다.
2. 같은 plan으로 `diagnose_services()`를 실행해 네트워크 연결 전에 설정을 확인합니다.
3. `assemble_service_runtime()`으로 client와 lifecycle을 조립합니다.
4. `async with` 종료 시 생성된 client를 정리합니다.

```python
import asyncio

from docmesh_config import (
    HealthcheckPolicy,
    RuntimePlan,
    Service,
    diagnose_services,
)
from docmesh_py_core import service_lifespan


async def main() -> None:
    plan = RuntimePlan(
        services=(Service.SQLITE.required(), Service.NATS.required()),
        healthcheck=HealthcheckPolicy(on_startup=True, timeout_seconds=5),
    )
    diagnosis = diagnose_services(plan=plan)
    if not diagnosis.ok:
        raise RuntimeError(diagnosis.to_dict())

    async with service_lifespan(plan=plan) as runtime:
        nats = runtime.require(Service.NATS)
        assert nats.service_name == "nats"


if __name__ == "__main__":
    asyncio.run(main())
```

`service_lifespan()`은 특정 웹 framework에 의존하지 않으며 현재 event loop 안에서만 동작합니다. 직접 event loop를 생성하거나 종료하지 않고, 정상 종료와 body 예외 모두에서 runtime을 정리합니다. FastAPI에서는 같은 adapter를 얇게 연결할 수 있습니다.

FastAPI는 `docmesh-py-core`의 dependency가 아니므로 아래 adapter를 사용하는 소비 애플리케이션에서 별도로 설치해야 합니다.

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from docmesh_py_core import service_lifespan

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with service_lifespan(plan=plan) as runtime:
        app.state.services = runtime
        yield

app = FastAPI(lifespan=lifespan)
```

#### Startup healthcheck 정책

startup healthcheck는 `RuntimePlan.healthcheck`만 제어합니다. `DOCMESH_HEALTHCHECK_ENABLED`는 지원하지 않습니다. 환경변수는 서비스 연결과 실행 환경 보안 설정을 제공하고, runtime plan은 시작 시 상태 확인과 실패 처리를 결정합니다.

| 제어 대상 | 선언 위치 |
| --- | --- |
| 서비스 endpoint·자격증명·SDK 기본값 | 서비스별 환경변수 |
| 개발/운영 보안 모드 | `DOCMESH_ENV`, `DOCMESH_SECURITY_MODE` |
| 시작 시 check 실행·병렬 실행·timeout | `HealthcheckPolicy` |
| 실패 시 시작 중단 또는 결과 보고 | `HealthcheckPolicy.failure_mode` |
| startup check 재시도 횟수·간격 | `HealthcheckPolicy.attempts`, `retry_delay_seconds` |

기본값은 startup check를 실행하지 않는 것입니다. 실행할 때는 `StartupFailureMode.FAIL`이 필수 서비스 실패 후 시작을 중단하며, `StartupFailureMode.REPORT`는 실패 결과를 `runtime.startup_healthcheck_result`에 남기고 runtime을 반환합니다.

동기 `assemble_services()`는 병렬 실행, 재시도, 재시도 간격과 실패 모드를 적용합니다. 서비스별 또는 전체 timeout이 필요한 startup check는 `assemble_service_runtime()`을 사용해야 하며, 동기 조립은 해당 timeout 정책을 client 생성 전에 구조화 오류로 거부합니다.

조립 후 동일한 정책 의미로 명시적 상태 확인을 수행하려면 `await runtime.check_with_policy(policy)`를 사용합니다. 이 호출은 `policy.on_startup`과 관계없이 실행되며 runtime을 종료하지 않습니다.

#### 대표 plan preset과 서비스 카탈로그

- `production_runtime_plan(services)`: 선언한 서비스를 모두 필수로 두고 병렬 startup check, timeout, 3회 재시도를 적용하는 운영 구성
- `authenticated_runtime_plan(services)`: Keycloak을 필수 서비스로 추가하고 나머지 선택의 required/optional 의미를 유지하는 인증 포함 구성

`SERVICE_CATALOG`의 각 descriptor는 `environment_variables()`로 필수 여부, 조건부 필수 규칙, 기본값, secret 여부와 production 제약을 제공합니다. `required_environment()`는 그중 필수·조건부 필수 항목만 반환합니다. 카탈로그는 환경변수 값을 읽거나 secret 원문을 노출하지 않습니다.

`generate_environment_template()`과 `generate_configuration_reference()`는 이 카탈로그만을 기준으로 deterministic하고 secret-safe한 환경변수 template과 Markdown reference를 생성합니다.

`diagnose_services()`는 서비스별 상태와 문제 외에도 완전한 설정에 적용된 non-secret 기본값을 `applied_defaults`로 반환합니다. production transport 보안 위반도 client 조립 전에 같은 진단 결과에서 확인할 수 있습니다.

### 필요 시: direct API 경로

적합한 상황:

- Keycloak 토큰/JWT처럼 특정 기능만 직접 사용함
- CLI·배치·테스트에서 특정 SDK의 옵션 또는 lifecycle을 직접 제어함
- aggregate assembly가 제공하지 않는 SDK별 확장 hook이 필요함

#### 예시: Keycloak 토큰 획득

```python
from docmesh_config import KeycloakConfig
from docmesh_py_core import KeycloakAuthService


def authenticate(username: str, password: str) -> dict[str, object]:
    auth = KeycloakAuthService(KeycloakConfig())
    token = auth.fetch_access_token(username=username, password=password)
    # access_token/refresh_token 원문과 token 객체 전체는 출력하지 않습니다.
    return {
        "token_type": token.token_type,
        "expires_in": token.expires_in,
        "scope": token.scope,
    }
```

포인트:

- 서비스별 `*Config()` 직접 생성은 pydantic `ValidationError`를 그대로 발생시킵니다.
- `KeycloakAuthService`, `KeycloakProvisioner`는 direct API가 적합한 대표 사례입니다.

#### 예시: PostgreSQL factory 직접 사용

적합한 상황:

- PostgreSQL 한 서비스만 직접 구성함
- 환경변수 기반 typed pool·연결 옵션을 적용함
- CLI·배치·단위 테스트에서 aggregate lifecycle이 필요하지 않음

기본 순서:

1. 환경변수 준비
2. `load_service_configs(services={"postgres"})`로 PostgreSQL 설정 로딩/검증
3. 필요한 서비스만 `create_*_client()`로 생성
4. 시작 시점에 `check()` 또는 `check_all_services()` 호출
5. 종료 시 `close_service_clients()` 또는 개별 `close()` 호출

#### 예시: PostgreSQL 사용

```python
from docmesh_config import load_service_configs
from docmesh_py_core import close_service_clients, create_postgres_client

settings = load_service_configs(services={"postgres"})
postgres = create_postgres_client(settings.require_postgres())

postgres.check()

with postgres.connect() as conn:
    conn.exec_driver_sql("SELECT 1")

close_service_clients([postgres])
```

#### 예시: SQLite 사용

```python
from docmesh_config import load_service_configs
from docmesh_py_core import create_sqlite_client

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
import asyncio

from docmesh_config import load_service_configs
from docmesh_py_core import create_nats_client, create_sqlite_client


async def main() -> None:
    settings = load_service_configs(services={"sqlite", "nats"})
    sqlite = create_sqlite_client(settings.require_sqlite())
    try:
        sqlite.check()
        builder = create_nats_client(settings.require_nats())
        await builder.check()  # 임시 연결은 내부에서 종료됩니다.

        connection = await builder.connect()
        try:
            await connection.flush()
        finally:
            await connection.drain()  # persistent 연결은 호출자가 소유합니다.
    finally:
        sqlite.close()


if __name__ == "__main__":
    asyncio.run(main())
```

포인트:

- `services`를 지정하면 필요한 서비스만 검증/로딩합니다.
- 선택되지 않은 서비스 설정 필드는 `None`입니다.
- `create_nats_client(...)`는 `NatsConnectionBuilder`를 반환합니다.

### 예시: 서비스별 Keycloak config로 토큰 획득 및 사용자 정보 추출

```python
from docmesh_config import KeycloakConfig
from docmesh_py_core import KeycloakAuthService


def authenticate(username: str, password: str, authorization: str) -> dict[str, object]:
    auth = KeycloakAuthService(KeycloakConfig())
    token = auth.fetch_access_token(username=username, password=password)
    user = auth.extract_user_info(authorization)
    return {
        "token_type": token.token_type,
        "expires_in": token.expires_in,
        "sub": user.sub,
        "preferred_username": user.preferred_username,
    }
```

## 관측성 정책

- 함수 경계 로그는 공개 lifecycle, 서비스 조립, 외부 I/O 진입점에 적용합니다.
- 생성자, property, 설정 validator, private helper에는 경계 로그를 적용하지 않습니다.
- 재시도·지연시간·실패 원인은 서비스별 structured event로 기록하고 민감정보를 마스킹합니다.

## 공개 API 개요

대표 공개 타입/함수:

- 생성 함수: 8개 서비스의 `create_*_client`
- 계획 연동/카탈로그: `docmesh_config.RuntimePlan`을 입력으로 받는 API, `SERVICE_CATALOG`, runtime plan preset
- 런타임: `ServiceBundle`, `ServiceRuntime`, `ServiceHandle`, `assemble_services`, `assemble_service_runtime`
- 헬스/종료: `check_all_services`, `async_check_all_services`, `close_service_clients`, `async_close_service_clients`
- Keycloak: `KeycloakAuthService`, `KeycloakProvisioner`
- 에러: `DocMeshError` 기반 설정·조회·가용성·종료 오류와 Keycloak 인증/JWT 오류

## 설계 요약

- 일반 애플리케이션 lifecycle에는 typed `RuntimePlan`과 `assemble_service_runtime()`을 표준으로 사용합니다.
- `assemble_services()`는 NATS가 없는 동기 전용 direct 통합에 한정합니다.
- 서비스별 config는 `docmesh_config`에서 가져오고, core의 서비스별 factory는 direct-api-when-needed 경로로 유지합니다.
- `docmesh_config.load_service_configs()`는 direct 경로에서 서비스 묶음을 검증하는 기본 로더입니다.
- 서비스 생성은 `ServiceFactoryRegistry` 대신 `create_*_client()` 함수 중심입니다.
- `ServiceClientWrapper`는 `check()`/`close()`/민감정보 마스킹을 표준화합니다.
- NATS만 예외적으로 `NatsConnectionBuilder`를 반환하며 실제 연결은 비동기로 수행됩니다.
