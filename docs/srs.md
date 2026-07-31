# docmesh-py-core 소프트웨어 요구사항 정의서 (SRS)

## 1. 문서 목적과 적용 범위

이 문서는 docmesh-py-core v0.6.0의 **검증 가능한 소프트웨어 요구사항**을 정의한다. 제품의 목적·목표·비목표와 사용자 가치는 [PRD](./prd.md)를 따른다.

본 SRS의 대상은 Keycloak, PostgreSQL, SQLite, MinIO, Milvus, Ollama, Langfuse, NATS 연결을 위한 설정, client 생성, lifecycle, 상태 확인, 인증, 보안, 관측성 기능이다.

### 1.1 용어

| 용어 | 의미 |
| --- | --- |
| 서비스 | 지원하는 외부 시스템 하나 |
| 설정 | 환경변수에서 파싱·검증한 서비스별 설정 정보 |
| 선택 서비스 | 조립 또는 설정 로딩 대상에 명시적으로 포함한 서비스 |
| 필수 서비스 | 준비 상태가 아니면 시작 또는 집계 상태 확인을 실패시켜야 하는 서비스 |
| 대안 서비스 그룹 | 그룹 안에서 하나 이상이 선택·구성되어야 하는 서비스 집합 |
| Runtime plan | 선택 서비스, 필수 준비 상태, 대안 그룹 및 startup healthcheck 정책을 선언하는 immutable 계획 |
| Runtime preset | 자주 쓰는 runtime plan을 생성하는 재사용 가능한 함수 |
| Runtime health descriptor | 정규화된 서비스명, healthcheck callback 및 필수 여부를 결합한 immutable 실행 시점 상태 확인 명세 |
| Managed NATS handle | plan에서 명시적으로 요청했을 때 runtime이 지속 연결의 생성, 상태 확인 및 종료를 소유하는 NATS lifecycle handle |
| Lifecycle observer | bootstrap, healthcheck 및 shutdown의 구조화되고 secret-safe한 lifecycle event를 받는 backend-neutral callback 계약 |
| 동기 서비스 묶음 | 동기 서비스의 설정, 연결 객체, 상태 확인, 종료를 묶은 결과 |
| 비동기 서비스 실행 환경 | 동기·비동기 서비스를 함께 관리하는 실행 결과 |
| Empty runtime | 서비스 설정, client 및 health descriptor가 없고 외부 설정·네트워크 접근 없이 생성되는 비동기 서비스 실행 환경 |

## 2. 시스템 경계

### 2.1 포함 기능

- 환경변수 기반 설정 로딩, 사전 진단, 서비스 요구 조합 검증
- 서비스별 연결 객체 생성
- diagnosis를 보존하는 동기·비동기 서비스 bootstrap과 lifecycle 관리
- opt-in managed NATS 연결 및 framework-neutral lifespan 통합
- 개별·집계 healthcheck와 JSON-safe 결과 표현
- 구조화 오류의 공통 직렬화, 재시도 helper, lifecycle observer, 함수 경계 로깅 및 민감정보 마스킹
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
| FR-1.1 | 모든 서비스 연결 설정은 프로세스 환경변수에서 직접 읽어야 한다. Secret 관리 기능을 사용하는 경우에도 실행 시점에는 환경변수로 주입해야 하며, 호출자가 제공한 환경값 mapping 또는 개별 인자로 연결 설정을 주입하면 안 된다. |
| FR-1.2 | 설정은 생성 시 필수값 누락, 공백 문자열, 타입 오류 및 값 범위 위반을 검증해야 한다. 공백 문자열은 미설정 값으로 취급해야 한다. |
| FR-1.3 | 개별 서비스 설정을 직접 생성할 때의 validation 실패는 표준 validation 오류로 노출해야 한다. |
| FR-1.4 | 통합 설정 로딩 경로의 validation 실패는 서비스명, 환경변수 키, 사유 및 권장 조치를 포함하는 구조화 설정 오류로 변환해야 한다. |
| FR-1.5 | 서비스 선택을 생략하면 지원 서비스 전체를 로드해야 하며, 선택을 지정하면 선택된 서비스만 로드하고 나머지는 미설정 상태로 유지해야 한다. |
| FR-1.6 | 관련 환경변수가 전혀 없는 후보 서비스는 건너뛰고, 일부만 존재하는 부분 설정은 오류로 처리해야 한다. |
| FR-1.7 | 필수 서비스와 대안 서비스 그룹을 선언적으로 검증할 수 있어야 한다. |
| FR-1.8 | bucket이 필요한 소비 애플리케이션만 MinIO bucket의 필수 검증을 선택적으로 적용할 수 있어야 한다. |
| FR-1.9 | 연결 객체 생성 전 서비스별 부재, 완전, 부분, 유효하지 않음 상태, 적용된 non-secret 기본값과 민감정보를 포함하지 않는 진단 문제를 반환해야 한다. |
| FR-1.10 | 서비스 선택, 필수 서비스, 대안 그룹, 운영 환경의 예제값·placeholder 위험 및 transport 보안 위반을 시작 전에 검증할 수 있어야 한다. |
| FR-1.11 | 서비스 설정 객체는 인자 없이 프로세스 환경변수에서만 생성되어야 하며, 생성자에 전달된 mapping 또는 개별 값은 거부해야 한다. |
| FR-1.12 | 대안 서비스 그룹 진단의 strict 선택 모드는 같은 그룹에서 둘 이상이 구성된 모호한 상태를 오류로 보고해야 한다. |
| FR-1.13 | 각 서비스 설정은 해당 SDK가 지원하는 연결·전송·재시도·pool 등 문서화된 서비스별 옵션과 SDK 확장 옵션을 환경변수에서 typed 값으로 읽고 검증할 수 있어야 한다. 임의의 mapping, factory kwargs 또는 검증되지 않은 옵션 전달로 SDK 설정을 우회하면 안 된다. |

### FR-2. 서비스 client 생성과 lifecycle 조립

| ID | 요구사항 |
| --- | --- |
| FR-2.1 | 시스템은 Keycloak, PostgreSQL, SQLite, MinIO, Milvus, Ollama, Langfuse, NATS의 client 생성을 지원해야 한다. |
| FR-2.2 | 각 서비스는 다른 서비스의 생성 여부와 독립적으로 생성할 수 있어야 한다. |
| FR-2.3 | 서비스별 연결 생성 기능은 해당 SDK 연결 객체 또는 상태 확인·종료를 제공하는 wrapper를 생성해야 한다. |
| FR-2.4 | PostgreSQL과 SQLite는 각각 별도 연결 생성 경로를 사용해야 한다. |
| FR-2.5 | PostgreSQL과 SQLite factory는 각 서비스 설정에서 검증된 SQLAlchemy engine 옵션 및 connect arguments 확장만 적용해야 한다. factory 호출자의 임의 kwargs는 허용하면 안 된다. |
| FR-2.6 | NATS 연결은 실제 네트워크 연결을 연결, ping 또는 상태 확인을 요청하는 시점까지 지연해야 한다. 단, `RuntimePlan`에서 managed ownership을 명시한 경우 runtime bootstrap이 지속 연결을 생성할 수 있다. |
| FR-2.7 | 종료가 필요한 연결 객체는 명시적인 종료 기능을 제공해야 한다. |
| FR-2.8 | 동기 조립은 선택 서비스의 설정, 연결 객체, 상태 확인 및 일괄 종료 기능을 가진 결과를 생성해야 한다. |
| FR-2.9 | 동기 조립은 선택적으로 startup healthcheck를 수행해야 하며, 생성 또는 startup healthcheck 실패 시 이미 만든 자원을 정리해야 한다. |
| FR-2.10 | 비동기 조립은 NATS를 포함한 동기·비동기 서비스를 함께 관리하는 실행 환경을 생성해야 한다. |
| FR-2.11 | 비동기 실행 환경은 동기 및 비동기 상태 확인·종료 작업을 모두 처리해야 하며, 실패 시 생성된 연결 객체를 best-effort로 정리해야 한다. |
| FR-2.12 | 실행 환경에 저장되는 동기 wrapper와 NATS connection builder는 서비스명, 상태 확인, 종료 기능을 공통으로 제공해야 한다. |
| FR-2.13 | 일반 애플리케이션의 표준 bootstrap은 `RuntimePlan`을 입력으로 받는 비동기 조립 경로여야 한다. 동기 조립은 NATS를 포함하면 안 되며, NATS가 필요하면 비동기 조립 경로로 안내해야 한다. |
| FR-2.14 | NATS factory는 연결을 즉시 열지 않는 builder를 반환해야 한다. builder의 상태 확인은 임시 연결을 열어 flush 또는 동등한 ping을 수행한 뒤 해당 연결을 종료해야 한다. |
| FR-2.15 | 모든 서비스 factory는 해당 서비스 설정에 정의된 연결 옵션과 SDK 확장 옵션을 생성 시 적용해야 하며, 지원하지 않거나 검증에 실패한 옵션은 연결 생성 전에 설정 오류로 보고해야 한다. |
| FR-2.16 | `ServiceRuntime`은 이미 생성된 runtime에 검증된 `HealthcheckPolicy`를 적용하는 공개 비동기 API를 제공해야 한다. 명시적 호출은 `on_startup` 값과 관계없이 상태 확인을 실행하고 병렬 실행, 서비스별 timeout, 전체 timeout, required 실패에 대한 재시도 횟수·간격 및 실패 모드를 startup 조립 경로와 동일하게 적용해야 한다. 최종 required 실패에서 `REPORT`는 실패 결과를 반환하고 `FAIL`은 전체 결과를 포함하는 구조화 오류를 발생시켜야 하며, 이 명시적 호출 자체가 runtime을 종료하면 안 된다. |
| FR-2.17 | `ServiceBundle`과 `ServiceRuntime`은 서비스 선택 여부와 초기화 여부를 검증하고, wrapper가 있으면 concrete client를 해제하며, 호출자가 지정한 기대 타입을 container에서 검증한 뒤 해당 타입으로 반환하는 동일한 generic typed client 접근 API를 제공해야 한다. 미선택, 미초기화 및 concrete 타입 불일치는 각각 같은 공개 오류 계층으로 보고해야 한다. wrapper가 아닌 lifecycle handle은 그 handle 자체를 타입 검증 대상으로 사용해야 한다. |
| FR-2.18 | 시스템은 서비스 설정 loader, client factory, healthcheck callback 및 네트워크 I/O를 호출하지 않고 생성되는 canonical empty `ServiceRuntime` factory를 제공해야 한다. 생성된 runtime은 선택·필수 서비스, client 및 health descriptor가 모두 비어 있어야 하고, 상태 확인은 성공한 빈 집계 결과를 반환하며, 종료는 멱등적이어야 한다. Empty runtime factory는 `RuntimePlan` 기반 조립과 별도 경로이며 FR-3.1의 비어 있지 않은 서비스 선택 규칙을 변경하지 않는다. |
| FR-2.19 | 동기 조립의 canonical 공개 경로는 async 조립과 동일한 `RuntimePlan`을 sole policy input으로 받아야 하며 별도의 서비스 선택·required·대안 그룹·startup health flag와 plan을 혼합하면 안 된다. 동기 조립은 선택, required, 대안 그룹 및 동기 healthcheck에 적용 가능한 `HealthcheckPolicy` 의미를 async 조립과 일치시켜야 하고, NATS 또는 awaitable lifecycle을 포함한 plan은 client 생성 전에 구조화 오류로 거부하고 async 조립 경로를 안내해야 한다. 기존 서비스별 direct factory는 유지해야 한다. |
| FR-2.20 | 동기 및 비동기 assembly는 하나의 canonical preflight에서 선택 서비스 결정, 설정 로드와 diagnosis, required·대안 검증, client 조립, startup readiness 및 실패 rollback을 수행해야 한다. 성공한 `ServiceBundle`·`ServiceRuntime`과 설정·조립·startup 실패의 구조화 오류는 해당 preflight에서 생성된 동일한 secret-safe diagnosis를 보존해야 하며, assembly는 diagnosis를 위해 같은 서비스 설정을 중복 로드하면 안 된다. standalone `diagnose_services()`는 네트워크 접근 없는 사전 점검 API로 유지해야 한다. |
| FR-2.21 | `RuntimePlan`은 NATS의 lazy builder ownership과 managed connection ownership을 명시적으로 선택할 수 있어야 하며 기본값은 기존 lazy builder여야 한다. Managed mode에서 `ServiceRuntime`은 지속 연결을 생성하고 typed managed handle로 반환하며 healthcheck, startup 실패 rollback, 정상·예외 종료에서 drain 또는 동등한 종료를 정확히 한 번 수행해야 한다. 직접 `NatsConnectionBuilder`를 사용하는 경로는 특수 연결 제어용 공개 escape hatch로 유지해야 한다. |
| FR-2.22 | 시스템은 특정 application framework를 필수 의존하지 않는 framework-neutral lifespan adapter와 복사 가능한 사용 예제를 제공해야 한다. Adapter는 native async context manager를 사용해 runtime bootstrap, startup 실패 rollback 및 정상·예외 shutdown을 보장하고 소비 애플리케이션의 event loop를 생성하거나 종료하면 안 된다. FastAPI 등 framework별 연결은 core dependency가 아닌 예제 또는 얇은 integration 경계로 제공해야 한다. |

### FR-3. 서비스 조립 계획과 선택 정책

| ID | 요구사항 |
| --- | --- |
| FR-3.1 | 서비스 조립 계획은 하나 이상의 서비스를 선택해야 한다. |
| FR-3.2 | 서비스 조립 계획은 중복 서비스 선택, 빈 대안 그룹, 선택되지 않은 서비스를 포함하는 대안 그룹을 조립 전에 거부해야 한다. |
| FR-3.3 | 상태 확인 정책은 시작 시 실행 여부, 병렬 실행, 서비스별 timeout, 전체 timeout, 실패 시 시작 중단 여부 및 재시도 횟수·간격을 선언할 수 있어야 한다. |
| FR-3.4 | 0 이하의 상태 확인 timeout은 계획 생성 또는 조립 전에 거부해야 한다. |
| FR-3.5 | 서비스 조회는 미선택 서비스와 선택됐지만 초기화되지 않은 서비스를 구분 가능한 공개 오류로 보고해야 한다. |
| FR-3.6 | startup 상태 확인 정책은 실행 계획만 제어해야 하며 별도의 환경변수 스위치가 명시적 실행 계획을 변경하면 안 된다. |
| FR-3.7 | 선언한 서비스를 필수로 확인하는 운영 구성 및 Keycloak을 포함하는 인증 구성을 재사용 가능한 실행 계획 preset으로 제공해야 한다. |
| FR-3.8 | 상태 확인 정책은 재시도 횟수를 1 이상, 재시도 간격을 0 이상으로 검증해야 한다. |
| FR-3.9 | 시스템은 enabled 서비스, required 서비스, 대안 서비스 그룹 및 `HealthcheckPolicy`를 각각 입력받아 canonical `RuntimePlan`으로 정규화하는 공개 선언형 builder를 제공해야 한다. enabled는 선택 서비스 집합을 의미하며, builder는 하나 이상의 enabled 서비스, `required ⊆ enabled`, 대안 그룹의 enabled 포함 여부와 기존 FR-3.1~FR-3.4의 모든 무결성 규칙을 검증해야 한다. canonical 구현과 공개 API는 `docmesh-config`가 소유하며, `docmesh-py-core`는 해당 타입을 입력으로 사용하되 package root에서 재노출하지 않아야 한다. |
| FR-3.10 | `RuntimePlan`은 기존 객체를 변경하지 않고 서비스를 선택 집합에 추가하거나 이미 선택된 서비스를 required로 승격한 새 plan을 반환하는 공개 불변 변형 API를 제공해야 한다. 변형은 서비스 선언 순서, 대안 그룹, healthcheck 정책, MinIO bucket 요구 및 그 밖의 기존 정책을 보존하고 전체 무결성을 다시 검증해야 하며, 동일 변형의 반복은 멱등적이어야 한다. 미선택 서비스를 required로 승격하거나 기존 정책을 무효화하는 변형은 자동으로 정책을 삭제하지 말고 구조화 계획 오류로 거부해야 한다. canonical 구현과 공개 API는 `docmesh-config`가 소유하며, `docmesh-py-core`는 해당 타입을 입력으로 사용하되 package root에서 재노출하지 않아야 한다. |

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
| FR-5.1 | 시스템은 각 지원 서비스의 상태를 확인하는 기능을 제공해야 한다. |
| FR-5.2 | 시스템은 동기·비동기 방식으로 다수 서비스의 상태를 집계해야 한다. |
| FR-5.3 | 서비스별 상태에는 최소 서비스명, 성공 여부, 응답 시간, 필수 여부, 오류 내용, 오류 유형을 포함해야 한다. |
| FR-5.4 | healthcheck 오류 원인과 집계 결과에는 마스킹되지 않은 민감정보가 포함되면 안 된다. |
| FR-5.5 | 집계 상태 확인은 서비스 선택 정책에 따라 필수 서비스 실패를 구분해야 한다. |
| FR-5.6 | 필수 서비스 실패는 해당 서비스 상태를 포함하는 구분 가능한 오류를 발생시켜야 하며, 선택 서비스 실패는 결과에 반영해야 한다. |
| FR-5.7 | 집계 healthcheck는 병렬 실행을 지원해야 하며, 병렬 실행 결과도 입력 서비스 순서를 유지해야 한다. |
| FR-5.8 | 집계 결과와 서비스 상태는 JSON-friendly dict 변환을 제공해야 한다. |
| FR-5.9 | 비동기 집계 healthcheck는 동기 함수와 awaitable 함수를 모두 처리해야 한다. |
| FR-5.10 | 시스템은 정규화된 서비스명, 호출 가능한 healthcheck callback 및 required 여부를 결합한 immutable runtime health descriptor를 공개해야 한다. Runtime의 healthcheck 실행과 상태 결과는 이 descriptor를 기준으로 서비스명과 required 여부를 결정해야 한다. |
| FR-5.11 | Runtime 생성 시 health descriptor의 서비스명과 lifecycle handle의 서비스명 일치, callback 호출 가능 여부, 서비스별 descriptor 중복 부재 및 descriptor가 선택·초기화된 서비스만 참조하는지를 검증해야 한다. 모든 초기화된 서비스와 모든 required 서비스에는 정확히 하나의 descriptor가 있어야 하며, required 서비스가 초기화되지 않았거나 healthcheck 가능하지 않으면 상태 확인에서 누락하지 말고 runtime 조립을 구조화 오류로 실패시켜야 한다. |

### FR-6. 오류 처리, 재시도 및 관측성

| ID | 요구사항 |
| --- | --- |
| FR-6.1 | 시스템은 설정, client 생성·wrapper, healthcheck, runtime plan·lookup, 가용성, startup, shutdown 오류를 구분 가능한 공개 타입으로 제공해야 한다. |
| FR-6.2 | 필수 환경변수 누락 오류는 원인이 된 환경변수 키를 식별해야 한다. |
| FR-6.3 | 재시도 기능은 재시도 가능한 동기 작업에 대해 횟수 제한과 지수 backoff를 지원해야 한다. |
| FR-6.4 | Keycloak의 영구 인증 오류는 자동 재시도하면 안 되며, 일시적 오류는 재시도 가능해야 한다. |
| FR-6.5 | logging 설정과 서비스 이벤트 생성 기능은 서비스 조립, 공개 lifecycle 및 외부 I/O 경계의 결과를 기록할 수 있어야 한다. 생성자, 설정 validator 및 private helper는 함수 경계 logging 적용 대상이 아니다. |
| FR-6.6 | 라이브러리가 제어하는 wrapper, healthcheck, 구조화 이벤트의 오류 및 민감 부가 정보 경로는 비밀번호, 토큰, Secret Key, DSN/URI 민감값을 마스킹해야 한다. |
| FR-6.7 | 호스트 정보와 generic 함수 경계 logging에 전달되는 값은 자동 secret 정제 대상이 아니므로, 해당 호출자는 secret-safe 값을 전달해야 한다. |
| FR-6.8 | 시스템은 설정, assembly, lookup, concrete client 타입 불일치, healthcheck, startup, shutdown 및 Keycloak token·JWT 오류를 포함한 모든 공개 SDK 오류를 하나의 JSON-safe 공개 직렬화 API로 변환해야 한다. 직렬화 결과는 최소 오류 타입, secret-safe 메시지, service, reason code 및 remediation을 포함하고, 설정 issue·health failure·shutdown failure와 같은 구조화 상세를 JSON-safe 형태로 보존해야 한다. |
| FR-6.9 | 시스템은 bootstrap, client 생성, healthcheck, retry 및 shutdown의 시작·성공·실패를 backend-neutral lifecycle observer에 구조화 event로 전달할 수 있어야 한다. Event는 최소 service, operation, outcome 및 가능한 경우 latency와 retry count를 포함하고 secret-safe해야 하며, logging 또는 metric backend를 강제하면 안 된다. Observer 실패는 primary lifecycle 결과나 원래 오류를 대체하면 안 된다. |

최소 공개 오류 범위는 설정, 연결 객체 생성·wrapper, concrete client 타입 불일치, health descriptor 무결성, 상태 확인, Keycloak token 설정·인증·일시 오류, token 검증, 잘못된 서비스 조립 계획, 알 수 없는 서비스, 서비스 조회·미선택·미초기화, 서비스 가용성, 시작 및 종료 오류를 포함해야 한다.

### FR-7. Keycloak 프로비저닝

| ID | 요구사항 |
| --- | --- |
| FR-7.1 | Keycloak 프로비저닝 기능은 관리용 연결을 통해 Realm, Client, Realm Role, Client Role 생성·갱신 orchestration을 수행해야 한다. |
| FR-7.2 | 동일 선언을 반복 적용해도 동일한 최종 상태를 보장해야 한다. |
| FR-7.3 | 선언에서 제거된 원격 리소스를 자동으로 삭제하면 안 된다. |
| FR-7.4 | 실제 변경 없이 계획만 반환하는 dry-run을 제공해야 한다. |
| FR-7.5 | 결과는 생성됨, 갱신됨, 변경 없음, 실패, 계획됨 상태를 구분해야 한다. |
| FR-7.6 | 부분 실패 후에도 재실행하여 목표 상태에 도달할 수 있어야 한다. |

### FR-8. Keycloak Access Token 획득

| ID | 요구사항 |
| --- | --- |
| FR-8.1 | Keycloak 인증 기능은 OIDC Token Endpoint에서 Access Token을 획득해야 한다. |
| FR-8.2 | 기본 grant는 사용자명·비밀번호 방식이어야 하며 client 자격증명 방식도 명시적으로 지원해야 한다. |
| FR-8.3 | 선택적 `scope` 전달을 지원해야 한다. |
| FR-8.4 | 성공 결과는 최소 Access Token, Token Type, Expires In을 포함해야 한다. |
| FR-8.5 | 실패는 설정 오류, 인증 실패, 일시적 오류로 구분해야 한다. |
| FR-8.6 | Access Token 및 Refresh Token 원문은 로그, 예외, 구조화 이벤트에 노출되면 안 된다. |
| FR-8.7 | 사용자명·비밀번호 방식에서 호출 시 자격증명을 제공하면 이를 우선 사용하고, 생략되면 서비스 설정의 token용 자격증명을 사용해야 한다. |

### FR-9. JWT 검증 및 사용자 정보 추출

| ID | 요구사항 |
| --- | --- |
| FR-9.1 | Bearer Token 형식 및 JWT 문자열 입력을 지원해야 한다. |
| FR-9.2 | 사용자 정보 추출 전에 서명, 만료, issuer 및 선택적 audience를 검증해야 한다. |
| FR-9.3 | HS256과 RS256 검증 경로를 지원해야 한다. |
| FR-9.4 | RS256 검증은 JWKS cache와 refresh를 지원해야 한다. |
| FR-9.5 | 결과는 주체 식별자, 선호 사용자명, 이메일, 이름·성, 전체 이름, realm role, client role 및 원본 claim을 표준 정보로 제공해야 한다. |
| FR-9.6 | 주체 식별자가 없을 때 토큰 식별자를 대체 식별자로 사용할 수 있어야 한다. |
| FR-9.7 | Realm Role과 Client Role은 분리해 반환해야 한다. |
| FR-9.8 | 서명 실패, 만료, 필수 claim 누락, 미지원 알고리즘은 구분 가능한 token 검증 오류로 보고해야 한다. |
| FR-9.9 | Keycloak 인증 client factory는 검증된 환경변수 설정만으로 JWT 알고리즘 허용 목록과 verification key resolution 정책이 적용된 client를 생성해야 하며, 소비자가 생성 후 보안 속성을 변경해야 정상 검증할 수 있는 상태를 반환하면 안 된다. 기본 검증 경로는 RS256과 JWKS를 사용해야 하며, HS256은 환경변수에서 명시적으로 선택되고 검증 key가 유효한 경우에만 사용할 수 있어야 한다. |

## 4. 보안 요구사항

| ID | 요구사항 |
| --- | --- |
| SR-1 | 민감정보는 환경변수 또는 Secret 관리 기능을 통해 주입해야 한다. |
| SR-2 | production으로 판정되는 환경에서는 TLS 검증을 기본 활성화해야 한다. |
| SR-3 | production 환경에서는 `KEYCLOAK_VERIFY_SSL=false`, `MINIO_SECURE=false`, `MINIO_CERT_CHECK=false`, `MILVUS_SECURE=false`, `OLLAMA_VERIFY_SSL=false`를 허용하면 안 된다. |
| SR-4 | DSN/URI를 출력할 때 사용자명, 비밀번호, 토큰 및 민감 query parameter를 마스킹해야 한다. |
| SR-5 | 환경변수 원문, Access Token, Refresh Token 원문을 로그·관측성 이벤트에 기록하면 안 된다. |
| SR-6 | 서비스 이벤트의 호스트 정보와 함수 경계 logging이 기록하는 예외 메시지는 자동 정제 대상이 아니므로, 호출자 경계에서 secret을 제거해야 한다. |
| SR-7 | JWT 검증은 토큰 header가 알고리즘 정책을 결정하게 해서는 안 되며 factory가 구성한 고정 허용 목록과 비교해야 한다. `none` 및 명시적으로 허용되지 않은 알고리즘을 거부하고 서명, 만료 및 issuer 검증을 항상 수행해야 하며, audience가 설정된 경우 audience 검증도 비활성화할 수 없어야 한다. |

## 5. 비기능 요구사항

| ID | 요구사항 |
| --- | --- |
| NFR-1 | 라이브러리는 Python 3.11 이상을 지원해야 한다. |
| NFR-2 | 서비스 healthcheck는 독립적으로 실행 가능해야 하며 집계 시 병렬 실행을 지원해야 한다. |
| NFR-3 | 반복 연결·종료 후 client 또는 connection 자원이 누수되면 안 된다. |
| NFR-4 | PostgreSQL 연결 pool, NATS 재연결 정책 및 각 서비스의 문서화된 SDK 확장 옵션은 환경변수 기반의 typed 서비스 설정으로 조정 가능해야 한다. |
| NFR-5 | 라이브러리는 소비 애플리케이션의 이벤트 루프를 임의로 생성하거나 종료하면 안 된다. |
| NFR-6 | 외부 서비스 없이 환경변수 validation, 진단, 마스킹, logging, runtime plan 및 empty runtime을 단위 테스트할 수 있어야 한다. Empty runtime 단위 테스트에서는 설정 loader, client factory 및 네트워크 경계를 mock으로 감시하여 호출되지 않음을 검증할 수 있어야 한다. |
| NFR-7 | 실제 외부 서비스 연동 검증은 pytest `integration` marker로 단위 테스트와 분리해야 한다. 공통 실서비스 gate가 적용되는 검증은 `DOCMESH_ENV=integration`으로 실행 환경을 식별하고, marker 선택·실행 환경 식별·서비스별 설정 완전성을 서로 다른 조건으로 처리해야 한다. 서비스 설정이 불완전하면 해당 서비스 검증만 건너뛰며, 외부 서비스가 필요 없는 SQLite `:memory:` 검증과 Keycloak discovery·token처럼 서비스 설정 완전성으로 실행 대상을 판별하는 검증은 공통 환경 gate 없이 실행할 수 있어야 한다. |
| NFR-8 | 환경변수 template과 설정 reference를 생성하는 tooling은 `SERVICE_CATALOG`의 환경변수 key, required 조건, non-secret 기본값 및 production 제약을 canonical source로 사용해야 한다. 생성 결과는 deterministic하고 secret 원문을 포함하지 않아야 하며, 별도의 수동 metadata 복제를 요구하면 안 된다. |
| NFR-9 | 통합 테스트는 운영 코드와 동일한 서비스 설정 class를 현재 프로세스 환경변수에서 직접 생성해야 한다. 서비스별 `IntegrationConfig` subclass, test 전용 `env_file`, 기본 통합 환경 mapping 또는 호출자 제공 설정값으로 production 설정 로딩 계약을 우회하면 안 된다. |
| NFR-10 | 소비자 문서는 `docmesh_py_core.__all__`의 모든 package-root 공개 심볼과 호환 facade의 `__all__`을 API inventory로 추적해야 한다. 각 공개 API family는 최소 하나의 사용 예와 관련 typed config·환경변수 또는 설정 비적용 사유로 연결해야 하며, 설정 모델이 인식하는 모든 환경변수 key와 별도 logging helper key는 설정 가이드와 `.env.example`에 누락 없이 기록해야 한다. Python 예제는 문법적으로 유효하고 문서의 상대 링크와 anchor가 해석 가능해야 한다. |

## 6. 인수 기준과 추적성

다음 항목은 해당 요구사항의 최소 인수 기준이다.

| 인수 기준 | 추적 요구사항 |
| --- | --- |
| 8개 서비스 설정 객체의 생성, 선택 로딩 및 서비스별 연결·SDK 확장 옵션 검증 | FR-1, FR-2 |
| 필수 환경변수 누락, 공백, 타입·범위 오류, partial 설정 진단 및 인자 주입 거부 | FR-1 |
| runtime plan 선택·대안 그룹·timeout·재시도 정책 거부, 선언형 builder, 불변 변형 및 preset 동작 | FR-3 |
| PostgreSQL/SQLite factory 및 SQLite 메모리·읽기 전용·경로 동작 | FR-2, FR-4 |
| 동기·비동기 assembly가 같은 `RuntimePlan`을 사용하고 NATS·awaitable plan의 sync 거부를 보고하는 계약 | FR-2.13, FR-2.19 |
| 동기·비동기 container의 typed client 접근, wrapper 해제·concrete 타입 검증과 미선택·미초기화·타입 불일치 오류 | FR-2.17, FR-6 |
| 단일 preflight의 diagnosis가 성공 container와 설정·조립·startup 오류에 보존되고 설정을 중복 로드하지 않는 계약 | FR-1.9, FR-2.20 |
| 서비스 health 결과 형식, descriptor 무결성, 병렬 순서 및 필수 실패 처리 | FR-5 |
| startup 및 기생성 runtime의 동일 `HealthcheckPolicy` 재시도·timeout·실패 모드 | FR-2.16, FR-3, FR-5 |
| startup 실패 정리, client 종료 인터페이스, canonical empty runtime 및 NATS lazy·managed ownership | FR-2, NFR-3, NFR-6 |
| managed NATS의 persistent connection 생성·health·rollback 및 정확히 한 번 drain | FR-2.21, NFR-3 |
| framework-neutral lifespan의 startup·rollback·정상 및 예외 shutdown | FR-2.22, NFR-5 |
| 민감정보 마스킹, production TLS 제약 및 JWT 알고리즘·검증 불변조건 | FR-6, FR-9.9, SR-1~SR-7 |
| 모든 공개 SDK 오류의 단일 JSON-safe·secret-safe 직렬화와 구조화 상세 보존 | FR-6.8 |
| lifecycle observer event의 내용·비밀정보 보호·backend 중립성 및 observer 실패 격리 | FR-6.9 |
| `SERVICE_CATALOG` 기반 deterministic 환경변수 template·설정 reference 생성 | NFR-8 |
| Keycloak provisioning 생성·멱등성·dry-run·부분 실패 | FR-7 |
| Keycloak token 획득의 성공·인증 실패·일시 오류 처리 | FR-6, FR-8 |
| JWT 사용자 정보, algorithm/claim 오류, JWKS TTL·rotation | FR-9 |
| logging 설정, 재시도, 구조화 서비스 이벤트 생성 | FR-6 |
| pytest `integration` marker, `DOCMESH_ENV=integration` 실행 환경 식별, 서비스별 설정 완전성에 따른 선택적 skip 및 운영 코드와 동일한 설정 class의 직접 환경변수 로딩 계약 | NFR-6, NFR-7, NFR-9 |
| package root·호환 facade 공개 export inventory, API→example→config→`.env.example` 추적표, 전체 환경변수 key parity, Python 예제 문법 및 상대 링크 검증 | NFR-8, NFR-10 |

### 6.1 신규 피드백 우선순위와 추적성

아래 우선순위는 이번 신규 피드백 범위에만 적용하며 기존 요구사항의 우선순위를 재정의하지 않는다.

| 피드백 ID | 우선순위 | 추적 요구사항 | 적용 범위 |
| --- | --- | --- | --- |
| CORE-RUN-001 | P0 | FR-2.16 | 이미 생성된 runtime에 대한 정책 실행 |
| CORE-SEC-001 | P0 | FR-9.9, SR-7 | 안전하게 완성된 Keycloak client와 JWT 검증 불변조건 |
| CORE-SYNC-001 | P0 | FR-2.17, FR-2.19 | 동기·비동기 plan 및 typed container 계약 대칭화 |
| CORE-BOOT-001 | P0 | FR-2.20 | diagnosis를 보존하는 단일 bootstrap |
| CORE-CLIENT-001 | P1 | FR-2.17 | typed concrete client 접근 |
| CORE-HEALTH-001 | P1 | FR-5.10, FR-5.11 | 공개 runtime health descriptor와 무결성 검증 |
| CORE-RUN-002 | P1 | FR-2.18, NFR-6 | canonical empty runtime |
| CORE-NATS-001 | P1 | FR-2.6, FR-2.14, FR-2.21 | opt-in managed NATS connection과 lazy builder 호환성 |
| CORE-ERR-001 | P1 | FR-6.8 | 모든 공개 SDK 오류의 공통 직렬화 |
| CORE-PLAN-001 | P2 | FR-3.9 | 선언형 `RuntimePlan` builder |
| CORE-PLAN-002 | P2 | FR-3.10 | 불변 `RuntimePlan` 변형 API |
| CORE-LIFE-001 | P2 | FR-2.22, NFR-5 | framework-neutral lifespan adapter와 예제 |
| CORE-OBS-001 | P2 | FR-6.9 | backend-neutral lifecycle observer |
| CORE-DOC-001 | P2 | NFR-8 | catalog 기반 설정 문서 생성 |
| CORE-DOC-002 | P2 | NFR-10 | 공개 API·예제·설정·환경변수 template의 소비자 추적성 |
