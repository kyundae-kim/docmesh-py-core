---
title: docmesh-config 계약 검증 방법
created: 2026-07-31
updated: 2026-07-31
type: query
tags: [test-strategy, unit-test, configuration, library, sdk-design, error-handling]
sources: [raw/articles/docmesh-config-api-reference-v0.1.0.md, raw/articles/docmesh-config-configuration-v0.1.0.md, raw/articles/docmesh-config-examples-v0.1.0.md, raw/articles/docmesh-config-env-example-v0.1.0.txt]
confidence: high
---

# docmesh-config 계약 검증 방법

`docmesh-config` 계약은 구현 세부사항이 아니라 **배포 artifact, 안정 공개 API, canonical 환경변수, 오류·보안 성질, 진단·runtime plan 의미론**을 계층별로 검증해야 한다. client 생성이나 실제 외부 연결은 이 패키지의 비목표이므로 계약 테스트에 포함하지 않는다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md]

## 검증 기준선

2026-07-31에 GitHub `v0.1.0` 태그(`55b58cdcd3fcb74251e675c8db71fa24b71f968a`)를 clean checkout하여 다음 결과를 확인했다.

- 태그 자체 테스트: `81 passed`
- API 레퍼런스와 package root: 공개 심볼 `36/36` 일치
- `docmesh_config.config` facade: 공개 심볼 `24`개
- 환경변수: 설정 문서 `98`, `.env.example` `98`, 모델에서 계산한 canonical key `98`; 세 집합 완전 일치
- sdist와 wheel 빌드 성공
- 격리된 wheel 설치 후 version/import/SQLite 환경 로딩/API scope smoke test 성공

## 1. 태그 소스 계약 테스트

```bash
git clone --depth 1 --branch v0.1.0 \
  https://github.com/kyundae-kim/docmesh-config.git
cd docmesh-config
uv run --isolated --frozen --with-editable . pytest -q
```

기대 결과는 `81 passed`다. clean checkout에서 `uv run --frozen pytest -q`만 실행하면 프로젝트 자체가 설치되지 않아 `ModuleNotFoundError: docmesh_config`가 발생한다. README의 `pytest` 명령은 package가 이미 설치된 개발환경을 전제로 하므로 CI에서는 `--with-editable .`을 명시한다.

## 2. 계층별 계약 매트릭스

| 계층 | 반드시 검증할 불변식 | 대표 테스트 |
|---|---|---|
| 배포 | version `0.1.0`, wheel import 가능, runtime dependency 설치 | build + 격리 wheel smoke |
| 공개 API | 문서의 36개 심볼과 `docmesh_config.__all__` 완전 일치 | 집합 양방향 차집합이 비어 있음 |
| facade | `docmesh_config.config` 24개 export와 package-root identity | `config.load_service_configs is docmesh_config.load_service_configs` |
| scope | client 생성·health 실행 API가 export되지 않음 | forbidden symbol 집합 검사 |
| 환경변수 | 문서·`.env.example`·모델 canonical key가 98개로 동일 | 세 집합 비교 |
| 설정 모델 | 프로세스 환경 전용, kwargs 거부, 공백=미설정, case-insensitive | `monkeypatch.setenv`, `TypeError`, `ValidationError` |
| 로딩 | 선택 서비스만 로드, absent skip, partial fail | `load_service_configs`, `load_available_service_configs` |
| 진단 | `absent/complete/partial/invalid`, required/one-of/strict 의미론 | `diagnose_services()` 상태·issue 검사 |
| runtime plan | immutable selection, 모순 입력 거부, health policy strict type | `InvalidRuntimePlanError.reason_code` 검사 |
| metadata | plan+진단 결합, 실행 객체·secret 미포함 | `RuntimePlanMetadata.to_dict()` 성질 검사 |
| 보안 | repr/str/dump/error에 secret 미노출 | 원문 secret 부재를 assert |
| 네트워크 경계 | 설정 로딩·진단 중 socket 접근 없음 | `socket.socket`을 실패 stub으로 대체 |

## 3. 공개 API 추적 검증

API 레퍼런스의 공개 심볼 표와 `docmesh_config.__all__`을 **정확한 집합 동등성**으로 비교한다. 개수만 비교하면 한 심볼이 빠지고 다른 심볼이 추가된 오류를 놓칠 수 있다.

```python
assert documented_exports == set(docmesh_config.__all__)
assert len(docmesh_config.__all__) == 36
assert {
    "assemble_service_runtime",
    "create_postgres_client",
    "check_all_services",
    "ServiceClientWrapper",
}.isdisjoint(docmesh_config.__all__)
```

`docmesh_config.config`는 설정·로딩·진단 facade이고 runtime plan, metadata, security helper 전체를 대신하지 않는다. package-root API를 primary contract로 취급한다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md]

## 4. 환경변수 추적 검증

세 source of truth를 파싱해 집합으로 비교한다.

1. 설정 레퍼런스 표의 98개 환경변수
2. `.env.example`의 assignment 98개
3. `CommonConfig`와 `SERVICE_CONFIG_TYPES` 모델 필드에서 `env_key()`로 계산한 98개 key

```python
assert documented_env == template_env == model_env
```

추가로 8개 `Service` 각각에 대해 최소 환경변수를 `monkeypatch.setenv()`로 주입하고 해당 설정 타입이 생성되는지 확인한다. 생성자 keyword 주입은 `TypeError`여야 하며, 실제 `.env` 자동 로딩에 기대지 않는다. ^[raw/articles/docmesh-config-configuration-v0.1.0.md]

## 5. 로딩·진단 의미론 검증

### 로딩

- 명시한 서비스만 `ServiceConfigs`에 채워진다.
- 환경변수가 전혀 없는 optional 후보는 `None`이다.
- 일부 필드만 있는 서비스는 skip되지 않고 `ConfigError`다.
- `require_*()`가 unloaded 서비스를 요청하면 `service_not_loaded` issue가 발생한다.
- production의 비보안 transport는 `production_transport_security`로 실패한다.
- 로딩 중 socket 접근은 없어야 한다.

### 진단

- 상태는 `absent`, `complete`, `partial`, `invalid` 중 하나다.
- strict one-of 그룹에 둘 이상 설정되면 `ambiguous_service_alternative`다.
- required 서비스 누락은 `missing_required_service`다.
- production placeholder와 transport 오류는 원문 secret 없이 보고된다.
- `services`와 `applied_defaults`는 immutable이고, `to_dict()`는 매번 독립 컨테이너를 반환한다.

진단은 실제 readiness가 아니라 환경 구성의 완전성을 검사한다. DNS, socket, 외부 API가 호출되지 않는다는 negative contract를 반드시 포함한다. ^[raw/articles/docmesh-config-examples-v0.1.0.md]

## 6. Runtime plan·metadata 검증

- 빈 서비스 선택, 중복 서비스, 빈 one-of 그룹, 선택되지 않은 대안을 거부한다.
- `HealthcheckPolicy`의 timeout·attempts·retry delay는 유한한 올바른 타입과 범위만 허용한다.
- `minio_bucket_required=True`이면 MinIO가 plan에 선택되어야 한다.
- `build_runtime_plan_metadata()`는 configured/required/alternative/state를 결합한다.
- metadata 직렬화에는 client나 설정 원문이 없어야 한다.

`HealthcheckPolicy`는 상태 확인을 실행하지 않는 메타데이터라는 경계를 [[health-check-pattern]]과 함께 검증한다. ^[raw/articles/docmesh-config-api-reference-v0.1.0.md]

## 7. Wheel 소비자 smoke test

```bash
uv build --out-dir dist
uv venv /tmp/docmesh-config-smoke
uv pip install --python /tmp/docmesh-config-smoke/bin/python \
  dist/docmesh_config-0.1.0-py3-none-any.whl
SQLITE_PATH=:memory: /tmp/docmesh-config-smoke/bin/python -c '
from importlib.metadata import version
import docmesh_config as d
assert version("docmesh-config") == "0.1.0"
assert len(d.__all__) == 36
assert d.SqliteConfig().path == ":memory:"
assert "check_all_services" not in d.__all__
'
```

editable source 테스트만 통과하고 wheel에 모듈이 누락되는 패키징 회귀를 막기 위한 별도 gate다.

## 8. Downstream 계약 테스트

`docmesh-py-core`가 향후 [[docmesh-config]]에 의존한다면 자체 테스트 아래에 최소 소비자 계약을 둔다.

- package-root import와 필요한 심볼 존재
- `monkeypatch.setenv()` 기반 SQLite 최소 성공 경로
- partial PostgreSQL이 구조화된 `ConfigError`로 실패
- `MILVUS_ENDPOINT` 사용 및 `MILVUS_URI` 미지원 확인
- `RuntimePlanMetadata.to_dict()`가 JSON-friendly하고 secret-safe인지 확인
- config package가 client 생성·실제 health check를 수행하지 않는지 확인

현재 두 패키지는 독립 구현이므로 모델 객체를 섞는 호환성 테스트보다 [[docmesh-config-vs-docmesh-py-core]]에 기록된 환경 키와 책임 경계를 먼저 고정해야 한다.

## 권장 CI gate

1. `uv run --isolated --frozen --with-editable . pytest -q`
2. 문서 API 36개 ↔ `__all__` 집합 비교
3. 문서 env 98개 ↔ `.env.example` 98개 ↔ 모델 env 98개 비교
4. `uv build` 및 격리 wheel smoke
5. downstream consumer contract tests

1~4는 `docmesh-config` 릴리스 gate, 5는 소비 프로젝트 gate로 분리한다.

## 관련 페이지

- [[docmesh-config]] — 검증 대상 패키지 계약
- [[docmesh-config-vs-docmesh-py-core]] — 현재 SDK와의 차이
- [[settings-system]] — 환경변수와 설정 모델 검증
- [[sensitive-value-masking]] — secret-safe 성질 검증
- [[test-strategy]] — 프로젝트 공통 테스트 원칙
