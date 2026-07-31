---
title: docmesh-config
created: 2026-07-31
updated: 2026-07-31
type: entity
tags: [library, configuration, sdk-design, service-connection, error-handling]
sources: [raw/articles/docmesh-config-api-reference-v0.1.0.md, raw/articles/docmesh-config-configuration-v0.1.0.md, raw/articles/docmesh-config-examples-v0.1.0.md, raw/articles/docmesh-config-env-example-v0.1.0.txt]
confidence: high
---

# docmesh-config

`docmesh-config` 0.1.0은 DocMesh 애플리케이션의 서비스 설정, 환경 진단, runtime plan 메타데이터를 제공하는 별도 Python 패키지다. 안정 API는 `docmesh_config.__all__`과 package-root import를 기준으로 하며, 외부 서비스에 직접 연결하거나 client를 만들지는 않는다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md]

## 핵심 계약

- 설정 입력은 프로세스 환경변수 전용이다. `DocmeshBaseSettings` 하위 모델은 생성자 keyword 값을 거부하고 `.env` 파일도 자동으로 읽지 않는다. ^[raw/articles/docmesh-config-configuration-v0.1.0.md]
- `ServiceConfigs`는 common 설정과 Keycloak, PostgreSQL, SQLite, MinIO, Milvus, Ollama, Langfuse, NATS의 선택적 설정을 묶는다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md]
- `load_service_configs()`는 명시적으로 선택한 서비스를 완전하게 로드하고, `load_available_service_configs()`는 인식 가능한 환경변수가 있는 후보만 로드한다. 부분 설정은 조용히 건너뛰지 않고 구조화된 `ConfigError`로 처리한다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md]
- `diagnose_services()`는 네트워크 연결 없이 각 서비스를 `absent`, `complete`, `partial`, `invalid`로 분류한다. ^[raw/articles/docmesh-config-examples-v0.1.0.md]
- `RuntimePlan`과 `HealthcheckPolicy`는 서비스 선택·필수 여부·대안 그룹·startup 정책을 표현하지만 상태 확인을 직접 실행하지 않는다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md]
- production에서는 Keycloak, MinIO, Milvus, Ollama의 안전하지 않은 transport 설정과 placeholder credential을 진단하거나 거부한다. ^[raw/articles/docmesh-config-configuration-v0.1.0.md]

## 공개 API 묶음

| 영역 | 대표 심볼 |
|---|---|
| 설정 | `CommonConfig`, `DocmeshBaseSettings`, 8개 서비스별 config |
| 로딩 | `ServiceConfigs`, `load_service_configs`, `load_available_service_configs` |
| 진단 | `diagnose_services`, `validate_service_requirements`, `require_minio_bucket` |
| 계획 | `Service`, `ServiceSelection`, `RuntimePlan`, `HealthcheckPolicy` |
| 메타데이터 | `RuntimePlanMetadata`, `build_runtime_plan_metadata` |
| 보안·오류 | `mask_sensitive_value`, `ConfigIssue`, `ConfigError`, `DocmeshConfigError` |

## docmesh-py-core와의 경계

2026-07-31 현재 이 저장소는 `docmesh-config` 0.1.0을 immutable Git tag로 의존한다. `docmesh_py_core` package root 공개 API에서는 설정 모델·로딩·진단·runtime plan 객체를 재노출하지 않으며, 소비자는 해당 API를 `docmesh_config`에서 직접 import한다. 기존 `docmesh_py_core.config`, `settings`, `runtime_plan` 모듈은 소비자 import 호환성을 위한 얇은 shim이다.

`docmesh-config`는 환경 입력과 실행 전 메타데이터를 담당하고, `docmesh-py-core`는 그 객체를 받아 client 생성, 동기·비동기 조립, 실제 health check, 종료 수명주기, Keycloak 인증·프로비저닝을 더한다. 적용 구조와 wheel 패키징 결정은 [[docmesh-config-adoption-optimization]], 상세 경계는 [[docmesh-config-vs-docmesh-py-core]]를 참조한다.

## 0.1.0에서 주의할 차이

- Milvus canonical 변수는 `MILVUS_ENDPOINT`이며 이 저장소도 해당 키로 전환했다. `MILVUS_URI` alias는 없다. ^[raw/articles/docmesh-config-configuration-v0.1.0.md]
- PostgreSQL은 개별 `POSTGRES_HOST`/`DB`/`USER`/`PASSWORD`만 문서화하며 `POSTGRES_DSN`을 제공하지 않는다. ^[raw/articles/docmesh-config-configuration-v0.1.0.md]
- Keycloak token grant 기본값은 `password`다. ^[raw/articles/docmesh-config-configuration-v0.1.0.md]
- NATS client name 기본값은 양쪽 모두 `docmesh-config`다. ^[raw/articles/docmesh-config-env-example-v0.1.0.txt]

## 관련 개념

- [[settings-system]] — 현재 저장소의 환경변수 설정 계약과 차이
- [[health-check-pattern]] — 정책 메타데이터와 실제 상태 확인 실행의 경계
- [[sensitive-value-masking]] — 양 패키지가 공유하는 secret-safe 출력 원칙
- [[service-factory-registry]] — `docmesh-py-core`가 담당하는 client 생성 계층
- [[docmesh-config-contract-validation]] — API·환경변수·진단·wheel 계약 검증 절차
- [[docmesh-config-adoption-optimization]] — 실제 적용 구조, migration, wheel 검증 결과
