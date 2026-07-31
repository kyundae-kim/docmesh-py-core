---
title: docmesh-py-core SDK 개요
created: 2026-06-10
updated: 2026-07-31
type: concept
tags: [sdk-design, configuration, service-connection, auth]
sources: [raw/articles/prd.md, raw/project-docs/config.md, raw/articles/docmesh-config-api-reference-v0.1.0.md]
confidence: high
---

# docmesh-py-core SDK 개요

Python 기반 범용 SDK. 외부 프로젝트/리포지토리가 `pip install` 후 즉시 서비스에 연결하고
인증 기능을 사용할 수 있도록 설계된 공통 라이브러리다.

## 설계 원칙

- **환경 변수 우선**: 모든 연결 정보는 환경 변수로 공급. 코드에 자격증명 미기재.
- **명시적 실패**: 필수 변수 누락 시 `ConfigError`로 즉시 실패. 기본값으로 침묵하지 않음.
- **선택 서비스 격리**: 선택 서비스 장애가 다른 서비스 클라이언트 생성에 연쇄 전파되지 않게 설계.
- **의존성 주입**: HTTP 클라이언트, 검증키, admin client 등은 생성자에서 교체 가능 → 유닛 테스트 용이.
- **민감정보 비노출**: 로그·예외·헬스체크 결과에 token/password/secret/DSN 원문을 남기지 않음.

## 공개 API (top-level imports)

```python
from docmesh_py_core import (
    # 설정
    CommonConfig, ServiceConfigs, ConfigError, SqliteConfig,
    load_service_configs, load_available_service_configs,
    diagnose_services,

    # 실행 계획과 서비스 조립
    RuntimePlan, Service, HealthcheckPolicy,
    ServiceBundle, ServiceRuntime,
    assemble_services, assemble_service_runtime,
    ServiceClientWrapper, NatsConnectionBuilder,

    # 헬스체크
    check_all_services, HealthCheckError,

    # Keycloak 인증
    KeycloakAuthService, KeycloakProvisioner,
    AccessTokenResult, AuthenticatedUser,
    KeycloakTokenError, KeycloakTokenAuthenticationError,
    KeycloakTokenConfigurationError, KeycloakTokenTemporaryError,
    TokenValidationError,

    # 보안/관측성/범용 유틸
    mask_sensitive_value, build_service_log_event,
    configure_logging, retry_call,
)
```

## PRD 기준 컴포넌트 맵

| 컴포넌트 | 책임 | 현재 대표 페이지 |
|------|------|------|
| 설정 컴포넌트 | 환경변수 로드, 타입 검증, 조건부 필수 규칙 | [[settings-system]] |
| 클라이언트 팩토리 | 서비스별 생성 인터페이스, 지연 연결, 종료 처리 | [[service-factory-registry]] |
| 상태 확인 | 서비스별 ping/check와 전체 집계 | [[health-check-pattern]] |
| 인증 | Keycloak 토큰 획득, JWT 검증, 사용자 정보 추출 | [[keycloak-auth-flow]] |
| 프로비저닝 | Realm/Client/Role 선언 반영, 멱등성, Dry-run | [[keycloak-provisioning]] |
| 오류/보안 공통 | 마스킹, 오류 분류, 로그 위생 | [[sensitive-value-masking]] |

## 모듈 구조

| 모듈 | 역할 |
|------|------|
| `settings.py`, `config_loading.py` | `docmesh-config` 모델·loader 호환 re-export |
| `config_diagnostics.py`, `runtime_plan.py` | upstream 진단·typed plan 호환 re-export |
| `config.py`, `factories.py` | 설정·서비스 API의 호환 facade |
| `service_catalog.py`, `service_clients.py` | 서비스 descriptor와 client factory |
| `service_assembly.py`, `service_containers.py` | 동기·비동기 조립, health, 종료 수명주기 |
| `health.py` | [[health-check-pattern]] — 다중 서비스 헬스체크 |
| `keycloak.py` | [[keycloak-auth-flow]], [[keycloak-provisioning]] — 토큰 발급·검증·사용자 정보·프로비저닝 |
| `security.py` | [[sensitive-value-masking]] — 로그/에러 메시지 내 민감 정보 마스킹 |
| `observability.py` | [[observability-utilities]] — 구조화 서비스 로그 이벤트 생성 |
| `retry.py` | [[pagination-and-retry]] — 지수 백오프 재시도 |

## 지원 서비스

[[keycloak]], [[postgres]], [[sqlite]], [[minio]], [[milvus]], [[ollama]], [[langfuse]], [[nats]]

SQLite는 PRD상 로컬 개발·단위 테스트·경량 통합 테스트에서 PostgreSQL 대체 저장소로
취급되며, 명시적 backend selector 대신 `configs.sqlite is not None` 여부로 선택한다.

## docmesh-config와의 패키지 경계

[[docmesh-config]] 0.1.0은 이 SDK의 canonical 설정·진단·runtime plan 계층이며 client 생성이나
외부 연결은 수행하지 않는다.^[raw/articles/docmesh-config-api-reference-v0.1.0.md]
현재 저장소는 upstream 객체를 re-export하고 실제 client 조립·health·종료·인증만 소유한다.
적용 결과는 [[docmesh-config-adoption-optimization]], 책임 비교는 [[docmesh-config-vs-docmesh-py-core]]에 정리했다.

## 표준 사용 흐름

현재 공개 API와 구현을 기준으로 한 표준 흐름은 다음과 같다.

1. 프로세스 환경변수 준비
2. `RuntimePlan`으로 선택·필수·대안 서비스와 health policy 선언
3. 동기 서비스는 `assemble_services()`, 비동기 수명주기는 `assemble_service_runtime()`으로 조립
4. startup policy 또는 container의 `check()`로 실제 연결 상태 확인
5. context manager 또는 `close()`로 모든 client 종료

이 흐름은 [[settings-system]], [[service-factory-registry]], [[health-check-pattern]]을 하나의 앱 수명주기로 묶는다.

## 빠른 시작의 전제

현재 구현은 선택한 서비스만 로드한다. `load_service_configs(services=...)`는 선택한 설정의
완전성을 강제하고, `load_available_service_configs()`는 환경변수가 존재하는 후보만 로드한다.
따라서 가장 작은 성공 예제는 필요한 서비스 block만 준비할 수 있지만, 일부 변수만 설정된
서비스는 조용히 무시되지 않고 `ConfigError`로 실패한다.

## 소비 프로젝트용 문서 구조

현재 저장소에는 `docs/prd.md`, `docs/srs.md`, `docs/config.md`가 있다.
이전 위키가 참조하던 `docs/sdk.md`, `docs/api.md`, `docs/test.md`는 현재 존재하지 않으므로,
공개 API는 live package root와 테스트를 함께 확인해야 한다. 설정 계약은 `docs/config.md`,
제품·소프트웨어 요구사항은 `docs/prd.md`와 `docs/srs.md`를 기준으로 한다.

## 테스트 전략

- 유닛 테스트: `./test_docmesh_py_core/` — mock 레벨
- 인테그레이션 테스트: `DOCMESH_ENV=integration` 환경 변수로 활성화
- 상세: [[test-strategy]]

## 범용 유틸리티 묶음

- [[observability-utilities]] — 구조화 로그 이벤트
- [[pagination-and-retry]] — 재시도 보조 도구
