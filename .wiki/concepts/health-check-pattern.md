---
title: 헬스체크 패턴
created: 2026-06-10
updated: 2026-07-31
type: concept
tags: [service-connection, sdk-design, error-handling]
sources: [raw/articles/docmesh-config-api-reference-v0.1.0.md, raw/articles/docmesh-config-examples-v0.1.0.md]
confidence: high
---

# 헬스체크 패턴

`health.py`의 `check_all_services`는 여러 서비스의 연결 상태를
한 번에 확인하고 결과를 집계한다.

## API

```python
from docmesh_py_core import check_all_services, HealthCheckError

result = check_all_services(
    service_checks={
        "minio": minio_wrapper.ping,
        "milvus": milvus_wrapper.ping,
        "postgres": postgres_wrapper.ping,
    },
    required_services={"minio", "postgres"},  # 선택적 — 실패 시 예외 발생
    parallel=True,                              # 선택적 — 병렬 실행
)
```

## 반환 타입

```python
@dataclass(frozen=True)
class HealthCheckResult:
    ok: bool                         # 모든 서비스가 ok인지
    services: list[ServiceHealthStatus]

@dataclass(frozen=True)
class ServiceHealthStatus:
    service: str
    ok: bool
    latency_ms: int
    error: str | None                # 실패 시 마스킹된 에러 메시지
```

## required_services 동작

`required_services`에 포함된 서비스가 실패하면 `HealthCheckError`를 발생시킨다.

- `parallel=False`(기본값): 첫 required 실패에서 즉시 예외를 발생시키고 이후 체크는 실행하지 않는다.
- `parallel=True`: health check를 병렬로 실행한 뒤 입력 순서상 첫 번째 required 실패 서비스에 대해 예외를 발생시킨다.
  이 모드에서는 뒤쪽 서비스도 이미 시작될 수 있지만, 호출자는 여전히 required 실패를 예외로 처리하면 된다.

```python
class HealthCheckError(RuntimeError):
    service: str   # 실패한 서비스명
    error: str     # 마스킹된 에러 설명
```

선택적 서비스(목록에 없음)가 실패해도 `result.ok=False`가 되지만 예외는 발생하지 않는다.

## 레이턴시 측정

`time.perf_counter` (기본)로 ms 단위 측정.
`timer` 파라미터로 교체 가능 → 테스트에서 결정론적 시간 주입:

```python
fake_time = iter([0.0, 0.05])  # 50ms 레이턴시 시뮬레이션
result = check_all_services(checks, timer=lambda: next(fake_time))
```

## 병렬 실행 옵션

`parallel=True`를 주면 내부적으로 thread pool을 사용해 각 `check()`를 동시에 실행한다.
반환되는 `services` 순서는 입력 `service_checks` 순서를 그대로 유지한다.
네트워크 왕복이 많은 MinIO/Milvus/Ollama/NATS 조합에서 전체 헬스체크 시간을 줄이는 데 유용하다.

## Runtime plan과 설정 진단의 경계

현재 `docmesh-py-core`가 re-export하는 [[docmesh-config]]의 `HealthcheckPolicy`는 `RuntimePlan`에 포함되며,
`assemble_service_runtime()`이 startup check의 병렬 실행, timeout, 재시도,
`fail`/`report` 실패 모드를 실제 수명주기에 적용한다.

정책 객체 자체는 실행 가능한 check가 아니라 runtime 계층이 소비할 메타데이터다.
`diagnose_services()`도 DNS·socket·외부 API를 호출하지 않고
환경 설정의 완전성만 판정한다.^[raw/articles/docmesh-config-api-reference-v0.1.0.md] ^[raw/articles/docmesh-config-examples-v0.1.0.md]

따라서 설정 진단의 `complete`와 실제 서비스 상태의 `ok`를 같은 의미로 취급하면 안 된다.
두 계층의 책임 차이는 [[docmesh-config-vs-docmesh-py-core]]에 정리했다.

## Service container와의 연동

```python
from docmesh_py_core import assemble_services

with assemble_services(
    services={"postgres", "minio"},
    required={"postgres"},
) as bundle:
    result = bundle.check(parallel=True)
```

`ServiceBundle`은 선택한 client의 check를 집계하고 context 종료 시 client를 닫는다.
비동기 수명주기 서비스는 `assemble_service_runtime()`과 `ServiceRuntime`을 사용한다.

## 에러 메시지 보안

모든 에러 문자열은 `mask_sensitive_value`를 거쳐 저장된다.
URL의 비밀번호, 토큰, API 키가 로그/응답에 노출되지 않는다.

## 관련 개념

- [[service-factory-registry]] — 서비스 조립과 client 수명주기
- [[sensitive-value-masking]] — 에러 마스킹
- [[docmesh-sdk-overview]] — 전체 SDK 구조
- [[test-strategy]] — 헬스체크 유닛 테스트 패턴
- [[docmesh-config]] — 실행 전 설정·policy 메타데이터
- [[docmesh-config-vs-docmesh-py-core]] — 정책 표현과 실제 실행 비교
