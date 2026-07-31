---
title: docmesh-config 적용 최적화
created: 2026-07-31
updated: 2026-08-01
type: query
tags: [configuration, sdk-design, service-connection, error-handling, test-strategy]
sources: [raw/articles/docmesh-config-api-reference-v0.1.0.md, raw/articles/docmesh-config-configuration-v0.1.0.md, raw/articles/docmesh-config-examples-v0.1.0.md, raw/articles/docmesh-config-env-example-v0.1.0.txt]
confidence: high
---

# docmesh-config 적용 최적화

`docmesh-py-core`에 [[docmesh-config]] 0.1.0을 적용할 때의 최적 경계는 **설정 모델·로딩·진단·runtime plan을 upstream 단일 source of truth로 만들고, 이 저장소에는 client 생성·health 실행·수명주기만 남기는 것**이다. 기존 package-root import는 얇은 re-export shim으로 유지해 소비자 호환성을 보존한다.

## 2026-08-01 소비자 구현 소스 최소화 재평가

현재 경계 자체는 적절하지만, upstream 공개 API가 **진단 결과와 실제 로드 설정을 한 번에 반환하지 않기 때문에** 실행 계층이 설정 내부 구현을 다시 조립하고 있다. 가장 큰 개선 효과는 패키지를 합치는 것이 아니라, `docmesh-config`가 설정 해석의 완결된 공개 API를 제공하는 데서 나온다.

### 확인된 downstream 중복과 결합

- `service_assembly.py:9-19`는 `_diagnose_service`, `_production_placeholder_issues`, `_requirement_issues`, `runtime_security_issues`처럼 package-root 안정 API가 아닌 내부 심볼을 import한다.
- `service_assembly.py:34-131`의 98줄짜리 preflight는 서비스 설정 로드, production 보안, required/one-of, MinIO bucket 요구, diagnosis 조립을 다시 구현한다.
- `service_catalog.py` 175줄은 config 모델에서 환경변수 메타데이터를 재추출하면서 조건부 필수 규칙과 production 제약을 별도 표로 유지한다.
- `runtime_presets.py` 46줄은 순수한 `RuntimePlan` 조합을 downstream에서 다시 제공한다.
- 설정 호환 facade 6개는 합계 109줄이다. 이는 즉시 삭제 대상이 아니라 다음 major에서 제거할 migration 비용이다.

### 개선 우선순위

| 우선순위 | `docmesh-config` 개선 | 소비자 효과 | 최소 인수 기준 |
|---|---|---|---|
| P0 | 공개 `resolve_runtime_plan(plan, selection_mode=...) -> ResolvedRuntimePlan` 추가 | downstream의 98줄 preflight와 private import 제거 | 선택 설정을 정확히 한 번 로드하고 `ServiceConfigs`, `EnvironmentDiagnosis`, selected/configured 집합을 함께 반환; 실패 `ConfigError`에도 동일 diagnosis 보존 |
| P0 | 선언형 builder `build_runtime_plan(enabled, required=..., one_of=..., healthcheck=...)` 추가 | `Service.required()` 반복과 subset 검증 boilerplate 제거 | `required ⊆ enabled`, 대안 그룹 포함관계, 빈/중복 선택을 canonical 오류로 검증 |
| P0 | 불변 변형 API `plan.with_services(...)`, `plan.with_required_services(...)` 추가 | 앱별 preset이 기존 plan을 통째로 재구성하는 코드 제거 | 순서·one-of·health 정책·bucket 요구 보존, 반복 적용 멱등, 미선택 서비스 required 승격은 명시적 오류 |
| P1 | `CONFIGURATION_CATALOG` 또는 `describe_configuration()` 공개 | 환경변수 template·reference·catalog의 수동 메타데이터 중복 제거 | env key, required/conditional, non-secret default, secret 여부, production constraint를 canonical 모델에서 제공 |
| P1 | 범용 production health 정책 또는 preset 제공 | downstream `production_runtime_plan()` 축소 | 특정 framework/client를 참조하지 않는 순수 plan API로 제한 |
| P2 | package registry 정식 배포와 버전 호환 정책 제공 | Git/uv 전용 설치 glue와 wheel 배포 실패 위험 제거 | wheel `Requires-Dist`가 registry에서 해석 가능한 exact/compatible version을 가짐 |

`docs/srs.md`의 FR-3.9와 FR-3.10도 이미 선언형 builder와 불변 변형의 canonical 소유자를 `docmesh-config`로 지정한다. 반면 설치된 0.1.0의 `RuntimePlan`은 dataclass 생성자와 `to_dict()`만 제공하며 builder/변형 API는 없다.

### upstream으로 옮기지 않을 것

- SDK client factory, 실제 network healthcheck, rollback/close, managed NATS ownership은 [[service-factory-registry]]와 [[health-check-pattern]]이 다루는 실행 계층 책임으로 남긴다.
- `.env` 자동 로드, 설정 생성자 kwargs, 불투명한 backend 선택 스위치를 추가하지 않는다. 환경변수 직접 로딩과 명시적 typed plan은 유지한다.
- 앱별 FastAPI adapter나 domain-specific preset을 `docmesh-config`에 넣지 않는다. 범용 builder와 변형 API로 앱이 한두 줄 preset을 만들 수 있게 하는 편이 경계를 보존한다.

### 권장 적용 순서

1. `ResolvedRuntimePlan` 계약과 mock-level 단위 테스트를 upstream에 먼저 추가한다.
2. downstream preflight를 공개 resolver 호출로 교체하고 private import가 0개인지 계약 테스트로 고정한다.
3. builder·불변 변형을 추가한 뒤 local preset을 얇은 alias 또는 앱별 recipe로 축소한다.
4. configuration catalog를 upstream에 두고 core catalog에는 factory와 sync/async 실행 메타데이터만 남긴다.
5. 다음 major에서 호환 facade를 제거한다. 이 단계는 deprecation 기간 이후에만 수행한다.

핵심 성공 지표는 **기능 수가 아니라 소비자 코드의 정책 재구현 제거**다. `docmesh-py-core`에는 plan을 받아 client를 만드는 코드만 남고, 설정 해석·진단·계획 변형·환경변수 설명은 모두 `docmesh-config` 공개 API로 닫혀야 한다.

## 2026-07-31 적용 결과

2026-07-31 live repo에 다음 구조를 적용했다.

- `settings.py`, `config_loading.py`, `config_diagnostics.py`, `config_errors.py`, `runtime_plan.py`, `config.py`는 `docmesh_config` 객체를 직접 re-export한다.
- `docmesh_py_core.CommonConfig`, `ConfigError`, `ServiceConfigs`, `Service`, `RuntimePlan`, `HealthcheckPolicy` 등은 upstream 객체와 identity가 같다.
- `RuntimePlanMetadata`와 `build_runtime_plan_metadata()`를 package root에 추가해 실행 전 plan·진단 메타데이터를 소비할 수 있게 했다.
- `service_factories.py`, `service_assembly.py`, `health.py`, `keycloak.py`는 이 저장소에 남아 실제 client 생성, readiness, 종료, 인증·프로비저닝을 담당한다.
- 중복 구현 제거 결과 현재 tracked 변경과 신규 계약 테스트를 합쳐 **순 837줄 삭제**다.

이 경계는 [[docmesh-config-vs-docmesh-py-core]]의 “구성 가능한 실행 계획”과 “실제 실행 계층” 분리를 코드 수준에서 실현한다.

## canonical 계약 전환

| 항목 | 이전 `docmesh-py-core` | 적용 후 |
|---|---|---|
| Milvus 필드/환경변수 | `uri` / `MILVUS_URI` | `endpoint` / `MILVUS_ENDPOINT` |
| NATS 기본 client name | `docmesh-py-core` | `docmesh-config` |
| SQLite 상대 경로 | 문자열 보존 | 로드 시 절대 경로로 정규화 |
| 진단 서비스 집합 | `selected_services`에 complete만 저장 | plan 선택은 `selected_services`, 실제 완료는 `configured_services` |
| `ConfigIssue` | error 정보 | `severity`까지 포함 |
| runtime plan | 로컬 중복 타입 | upstream 타입 + metadata API |

특히 Milvus 키는 compatibility alias를 두지 않고 canonical `MILVUS_ENDPOINT`로 한 번에 전환했다. 두 키를 동시에 오래 지원하면 설정 source of truth가 다시 둘로 갈라지므로 `.env.example`, 테스트 fixture, factory mapping, 문서를 같은 변경에서 갱신하는 편이 낫다.

## 패키징 최적화

처음의 `dependencies = ["docmesh-config"]`와 `[tool.uv.sources]` 조합은 개발 환경에서는 동작하지만 wheel의 `Requires-Dist`에는 source URL이 기록되지 않는다. 실제 격리 wheel 설치에서는 package registry에 `docmesh-config`가 없어 dependency resolution이 실패했다.

당시에는 배포 artifact에도 immutable source가 남도록 다음 PEP 508 direct reference를 사용했다.

```toml
"docmesh-config @ git+https://github.com/kyundae-kim/docmesh-config.git@v0.1.0"
```

당시 이 방식으로 wheel 설치 시 tag가 commit `55b58cdcd3fcb74251e675c8db71fa24b71f968a`로 해석되는 것을 확인했다. 그러나 2026-08-01 live repo는 다시 `dependencies = ["docmesh-config"]`와 `[tool.uv.sources]` 조합이며, 새 wheel의 metadata도 `Requires-Dist: docmesh-config`만 기록한다. 따라서 격리 설치 위험이 재발한 상태이고, package registry 정식 배포 또는 PEP 508 immutable reference 복원이 필요하다.

## 회귀 방어

`test_docmesh_config_integration.py`가 다음 계약을 고정한다.

1. 설정 facade의 모델·오류·로더·진단 객체가 upstream과 동일한 객체다.
2. runtime plan 5개 핵심 타입이 upstream과 동일하다.
3. metadata API가 package root에서 공개된다.
4. 배포 dependency가 immutable direct reference이며 uv 전용 source table에만 의존하지 않는다.

기존 mock-level factory 테스트도 `MILVUS_ENDPOINT`와 upstream NATS 기본값을 검증하도록 갱신했다. 이는 [[test-strategy]]와 [[docmesh-config-contract-validation]]의 downstream 계약 테스트를 실제 저장소에 구현한 것이다.

## 2026-07-31 검증 증거

- `uv run pytest -q` → `245 passed, 2 skipped, 1 warning`
- `uv build --out-dir /tmp/docmesh-py-core-dist` → sdist/wheel 성공
- 격리 venv에서 wheel 단독 설치 → Git tag의 `docmesh-config==0.1.0` 자동 설치 성공
- 격리 import identity smoke → `wheel smoke: ok`

경고 1건은 OpenTelemetry의 `SelectableGroups` deprecation으로 이번 적용과 무관하다.

## 2026-08-01 재검증 증거

- `uv run pytest -q` → `229 passed, 3 warnings`
- 설치된 `docmesh-config` metadata version → `0.1.0`
- `docmesh_config.__all__`과 signature 확인 → public resolver/builder/불변 변형 API 없음
- `uv build` → sdist/wheel 성공, wheel metadata는 `Requires-Dist: docmesh-config`
- 경고 2건은 NATS integration test에서 async `check()`/`close()`를 await하지 않은 문제이며 config 개선 범위와 별개다.

## 후속 권고

1. `docmesh-config`를 package registry에 배포한 뒤 direct Git dependency를 exact version dependency로 교체한다.
2. release CI에서 wheel 격리 설치와 upstream identity smoke를 유지한다.
3. `docmesh-config` 버전 상승 시 [[docmesh-config-contract-validation]]의 API·환경변수·진단 계약 검증을 먼저 실행한다.
4. 실행 계층이 upstream private module에 접근하지 않도록 package-root/public facade import만 허용한다.

## 관련 페이지

- [[docmesh-config]] — upstream 패키지 계약
- [[docmesh-config-vs-docmesh-py-core]] — 설정과 실행 책임 경계
- [[settings-system]] — canonical 환경변수와 로딩 규칙
- [[health-check-pattern]] — declarative policy와 실제 readiness 실행
- [[docmesh-config-contract-validation]] — upstream/downstream 계약 검증
