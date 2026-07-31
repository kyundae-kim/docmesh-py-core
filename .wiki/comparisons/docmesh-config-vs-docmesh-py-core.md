---
title: docmesh-config와 docmesh-py-core 설정 계층 비교
created: 2026-07-31
updated: 2026-07-31
type: comparison
tags: [comparison, configuration, sdk-design, service-connection, decision]
sources: [raw/articles/docmesh-config-api-reference-v0.1.0.md, raw/articles/docmesh-config-configuration-v0.1.0.md, raw/articles/docmesh-config-examples-v0.1.0.md, raw/articles/docmesh-config-env-example-v0.1.0.txt]
confidence: high
---

# docmesh-config와 docmesh-py-core 설정 계층 비교

`docmesh-config` 0.1.0과 2026-07-31의 적용 후 `docmesh-py-core`를 비교한다. 설정·진단·runtime plan은 같은 upstream 객체를 사용하고, 실행 책임과 배포 단위만 나뉜다.

## 비교

| 차원 | `docmesh-config` 0.1.0 | 현재 `docmesh-py-core` |
|---|---|---|
| 배포 단위 | 별도 `docmesh_config` 패키지 | `docmesh_py_core` 내부 모듈 |
| 현재 의존 관계 | 설정 전용 공개 API 제공 | Git tag `v0.1.0`에 직접 의존하고 공개 객체 re-export |
| 설정 입력 | 환경변수 전용, 생성자 keyword 거부 | 같은 upstream 객체 사용 |
| 서비스 모델 | 8개 config와 `ServiceConfigs` | 같은 upstream 객체 사용 |
| 진단 | 네트워크 없는 `diagnose_services()` | 같은 upstream 진단을 package root에서 공개 |
| runtime plan | 선택·필수·대안·health policy, MinIO bucket 요구 포함 | 같은 plan을 실제 assembly가 소비 |
| plan 메타데이터 | `RuntimePlanMetadata`, `build_runtime_plan_metadata()` 제공 | package root에서 re-export |
| client 생성 | 비목표 | 서비스 factory와 client wrapper 제공 |
| 실행 수명주기 | health policy를 표현만 함 | `assemble_services()`, `assemble_service_runtime()`, 실제 check/close 실행 |
| 인증 기능 | Keycloak 설정만 제공 | 토큰 획득·JWT 검증·프로비저닝 제공 |
| Milvus 키 | `MILVUS_ENDPOINT` | `MILVUS_ENDPOINT` |
| NATS 기본 이름 | `docmesh-config` | `docmesh-config` |

외부 패키지의 설정·진단·plan 메타데이터 계약은 API와 설정 레퍼런스에 명시되어 있고, 예제는 모든 경로가 외부 연결 없이 실행됨을 보여 준다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md] ^[raw/articles/docmesh-config-configuration-v0.1.0.md] ^[raw/articles/docmesh-config-examples-v0.1.0.md]

## 공통 설계 원칙

- 프로세스 환경변수만 설정 입력으로 사용하고 `.env`는 호출 애플리케이션이나 배포 계층이 명시적으로 주입한다. ^[raw/articles/docmesh-config-configuration-v0.1.0.md]
- 서비스가 명시적으로 선택되면 불완전한 설정을 즉시 실패시키고, 자동 탐색에서도 partial 설정을 무시하지 않는다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md]
- required 서비스와 one-of 대안 그룹을 설정 로딩과 별개인 typed plan으로 표현한다. ^[raw/articles/docmesh-config-examples-v0.1.0.md]
- 설정·진단·오류 직렬화에서 secret, endpoint credential, token을 마스킹한다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md]

## 책임 경계 해석

[[docmesh-config]]는 **구성 가능한 실행 계획을 만드는 계층**, `docmesh-py-core`는 **그 계획으로 실제 서비스 client를 조립하고 운영하는 계층**이다. 적용 후에는 양쪽 모델을 변환하거나 섞지 않고 `docmesh_py_core`의 호환 facade가 upstream 객체 자체를 반환한다.

canonical 환경 키와 기본값은 upstream을 따른다. `MILVUS_URI`→`MILVUS_ENDPOINT`, NATS 기본 이름, SQLite 경로 정규화, 진단의 selected/configured 구분을 문서·fixture·factory와 함께 전환했다. 구현 및 배포 검증은 [[docmesh-config-adoption-optimization]]에 기록했다.

## 관련 개념

- [[docmesh-config]] — 외부 패키지의 API와 계약
- [[settings-system]] — 현재 저장소 설정 구현
- [[health-check-pattern]] — plan 정책과 실제 check 실행
- [[sensitive-value-masking]] — 양쪽의 출력 보안
- [[service-factory-registry]] — client 생성·종료 책임
- [[docmesh-config-adoption-optimization]] — 적용 결과와 패키징 결정
