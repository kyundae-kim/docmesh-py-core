---
title: docmesh-config 적용 최적화
created: 2026-07-31
updated: 2026-07-31
type: query
tags: [configuration, sdk-design, service-connection, error-handling, test-strategy]
sources: [raw/articles/docmesh-config-api-reference-v0.1.0.md, raw/articles/docmesh-config-configuration-v0.1.0.md, raw/articles/docmesh-config-examples-v0.1.0.md, raw/articles/docmesh-config-env-example-v0.1.0.txt]
confidence: high
---

# docmesh-config 적용 최적화

`docmesh-py-core`에 [[docmesh-config]] 0.1.0을 적용할 때의 최적 경계는 **설정 모델·로딩·진단·runtime plan을 upstream 단일 source of truth로 만들고, 이 저장소에는 client 생성·health 실행·수명주기만 남기는 것**이다. 기존 package-root import는 얇은 re-export shim으로 유지해 소비자 호환성을 보존한다.

## 적용 결과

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

따라서 배포 artifact에도 immutable source가 남도록 다음 PEP 508 direct reference를 사용한다.

```toml
"docmesh-config @ git+https://github.com/kyundae-kim/docmesh-config.git@v0.1.0"
```

이 방식으로 wheel 설치 시 tag가 commit `55b58cdcd3fcb74251e675c8db71fa24b71f968a`로 해석되는 것을 확인했다. 향후 `docmesh-config`가 package registry에 정식 배포되면 direct URL을 `docmesh-config==0.1.0`으로 바꾸는 것이 더 표준적인 최종 상태다.

## 회귀 방어

`test_docmesh_config_integration.py`가 다음 계약을 고정한다.

1. 설정 facade의 모델·오류·로더·진단 객체가 upstream과 동일한 객체다.
2. runtime plan 5개 핵심 타입이 upstream과 동일하다.
3. metadata API가 package root에서 공개된다.
4. 배포 dependency가 immutable direct reference이며 uv 전용 source table에만 의존하지 않는다.

기존 mock-level factory 테스트도 `MILVUS_ENDPOINT`와 upstream NATS 기본값을 검증하도록 갱신했다. 이는 [[test-strategy]]와 [[docmesh-config-contract-validation]]의 downstream 계약 테스트를 실제 저장소에 구현한 것이다.

## 검증 증거

- `uv run pytest -q` → `245 passed, 2 skipped, 1 warning`
- `uv build --out-dir /tmp/docmesh-py-core-dist` → sdist/wheel 성공
- 격리 venv에서 wheel 단독 설치 → Git tag의 `docmesh-config==0.1.0` 자동 설치 성공
- 격리 import identity smoke → `wheel smoke: ok`

경고 1건은 OpenTelemetry의 `SelectableGroups` deprecation으로 이번 적용과 무관하다.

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
