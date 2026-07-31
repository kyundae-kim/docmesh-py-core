# docmesh-py-core 제품 요구사항 정의서 (PRD)

## 1. 제품 목적

`docmesh-py-core`는 DocMesh Python 애플리케이션이 여러 외부 서비스를 **예측 가능하고 안전한 방식으로 연결·운영**하도록 하는 공통 인프라 라이브러리다.

제품은 애플리케이션마다 반복되는 설정 해석, SDK 생성, 연결 상태 확인, 종료 처리, 인증 및 민감정보 보호 코드를 하나의 일관된 경험으로 제공한다. 일반 애플리케이션은 선언형 `RuntimePlan`으로 서비스를 조립하고, SDK를 세밀하게 제어해야 하는 경우에만 서비스별 direct API를 사용한다. 이를 통해 서비스 통합 자체의 복잡도보다 제품 도메인 구현에 집중할 수 있게 한다.

현재 제품 기준 버전은 **v0.6.0**이며 Python 3.11 이상을 지원한다.

## 2. 배경과 해결하려는 문제

DocMesh 애플리케이션은 PostgreSQL, SQLite, MinIO, Milvus, Ollama, Langfuse, NATS, Keycloak처럼 SDK 모델과 운영 특성이 다른 서비스를 함께 사용한다. 서비스별 구현에 맡기면 다음 문제가 반복된다.

- 환경변수 로딩과 검증 규칙이 애플리케이션마다 달라진다.
- 연결 생성·상태 확인·종료의 lifecycle이 일관되지 않다.
- 동기 SDK와 비동기 NATS를 함께 운영하기 어렵다.
- Keycloak 토큰 획득, JWT 검증, 사용자 정보 추출 및 프로비저닝 코드가 중복된다.
- 토큰, 비밀번호, DSN/URI가 로그·오류에 노출될 위험이 있다.
- 시작 실패의 원인과 조치 방법을 서비스별로 다시 해석해야 한다.

## 3. 제품 비전

> DocMesh 애플리케이션이 외부 서비스의 SDK 차이를 직접 흡수하지 않고도, 선언한 서비스 구성만으로 안전하게 시작하고 운영 상태를 판단할 수 있게 한다.

## 4. 제품 목표

### G-1. 일관된 통합 경험 제공

개발자는 서비스마다 다른 설정 방식과 lifecycle을 학습하지 않고, 환경변수와 통일된 공개 API로 필요한 서비스를 선택·조립할 수 있어야 한다.

**성공 상태**

- 8개 지원 서비스가 같은 환경변수 설정·진단·생성·상태 확인·종료 흐름 안에서 사용된다.
- PostgreSQL과 SQLite는 구현상 분리되어도 소비자 관점에서는 유사한 lifecycle 경험을 제공한다.
- NATS의 비동기 특성이 전체 서비스 조립을 방해하지 않는다.
- 일반 애플리케이션은 typed `RuntimePlan` 하나로 서비스 선택, 필수 준비 상태, 대안 그룹 및 startup healthcheck 정책을 선언한다.
- 동기 `ServiceBundle`과 비동기 `ServiceRuntime`은 같은 `RuntimePlan`, typed client 조회 및 구조화 lookup 오류 계약을 사용한다.
- 소비자는 서비스 조회, wrapper 해제 및 concrete client 타입 검증을 하나의 typed 공개 API로 수행한다.
- 선언형 builder와 불변 변형 API로 `RuntimePlan`을 생성·확장하면서 기존 정책을 보존한다.

### G-2. 시작 전 실패를 빠르고 명확하게 발견

애플리케이션은 네트워크 연결 전에 설정 누락, 부분 설정, 대안 서비스 선택 오류, 운영 환경의 취약한 보안 설정을 확인할 수 있어야 한다.

**성공 상태**

- 필요한 서비스만 선택해 검증할 수 있다.
- 필수 서비스와 대안 서비스 조합을 선언적으로 판단할 수 있다.
- 단일 bootstrap이 수행한 secret-safe diagnosis가 성공한 container와 실패 오류에 보존된다.
- 오류는 서비스·환경변수 키·사유·권장 조치를 식별 가능하게 제공한다.
- 모든 공개 SDK 오류를 하나의 JSON-safe 직렬화 경로로 변환할 수 있다.
- 운영 환경의 위험한 TLS/SSL 비활성화 설정은 기동 전에 차단된다.

### G-3. 운영 가능한 lifecycle과 가용성 정보 제공

애플리케이션은 startup, health endpoint, shutdown에서 서비스 상태와 자원 정리를 일관되게 처리할 수 있어야 한다.

**성공 상태**

- 개별 및 전체 서비스 상태를 확인할 수 있다.
- 필수 서비스 실패와 선택 서비스 실패를 구분한다.
- startup과 이미 생성된 runtime의 상태 확인에 같은 `HealthcheckPolicy` 의미를 적용한다.
- 서비스명, healthcheck callback 및 필수 여부가 결합된 runtime health descriptor의 무결성을 검증한다.
- 동기 bundle과 비동기 runtime 모두 startup 실패 시 생성된 자원을 정리한다.
- 명시적으로 선택한 managed NATS 연결은 runtime이 생성·상태 확인·종료하고, 기존 lazy builder 경로도 유지한다.
- framework-neutral lifespan 경계에서 startup, 상태 확인, rollback 및 shutdown을 재사용할 수 있다.
- bootstrap, healthcheck 및 shutdown 이벤트를 backend-neutral observer로 전달할 수 있다.
- 외부 설정·client·네트워크 접근이 필요 없는 canonical empty runtime을 사용할 수 있다.
- 상태 결과는 API/관측성 시스템에 전달하기 쉬운 JSON-safe 형태로 표현된다.

### G-4. 인증과 보안을 기본값으로 제공

Keycloak 기반 인증 흐름과 라이브러리가 제어하는 진단·로그 경로에서의 민감정보 보호를 공통화한다.

**성공 상태**

- Access Token 획득, JWT 검증, 표준 사용자 정보 추출을 재사용할 수 있다.
- Keycloak 인증 client는 안전한 알고리즘 허용 목록과 검증 불변조건이 적용된 상태로 생성되며 소비자의 사후 보안 설정 변경을 요구하지 않는다.
- Realm·Client·Role 초기 구성을 멱등적으로 계획·적용할 수 있다.
- 비밀번호, 토큰, Secret Key, DSN/URI 민감값이 라이브러리 제어 로그와 오류에 노출되지 않는다.

### G-5. 애플리케이션별 선택권 유지

공통 라이브러리는 합리적인 기본 경로를 제공하되, 제품마다 필요한 서비스, startup healthcheck 정책, 서비스별 연결 옵션 및 SDK 확장 옵션을 선택할 수 있어야 한다.

**성공 상태**

- 권장 경로는 runtime-plan-first이지만, CLI·배치·테스트·세부 SDK 제어에는 서비스별 direct API를 사용할 수 있다.
- MinIO bucket 검증과 healthcheck 실행 정책은 소비 애플리케이션이 선택한다.
- 서비스별로 필요한 연결·SDK 확장 옵션은 문서화된 환경변수 설정으로 선택하며, 연결 factory 호출마다 임의 kwargs를 전달하지 않는다.
- 외부 서비스의 업무 리소스 정책은 라이브러리가 강제하지 않는다.

## 5. 대상 사용자와 사용 맥락

| 사용자 | 달성하려는 일 |
| --- | --- |
| DocMesh 백엔드 개발자 | 필요한 서비스 설정과 client를 빠르게 조립하고 애플리케이션 기능을 구현한다. |
| DevOps/플랫폼 엔지니어 | 배포 환경의 설정 완전성·보안성을 사전에 확인하고 startup 상태를 관찰한다. |
| 운영 담당자 | 장애가 난 서비스와 실패 유형을 민감정보 없이 식별하고 조치한다. |

## 6. 제품 범위

### 지원하는 서비스

| 서비스 | 제품이 제공하는 가치 |
| --- | --- |
| Keycloak | 인증, JWT 사용자 정보, Realm/Client/Role 프로비저닝 |
| PostgreSQL | SQL 저장소 연결과 lifecycle 관리 |
| SQLite | 로컬·테스트용 파일/메모리 저장소 연결 |
| MinIO | 객체 저장소 연결 |
| Milvus | 벡터 저장소 연결 |
| Ollama | 모델 서비스 연결 |
| Langfuse | 관측성 서비스 연결 |
| NATS | 비동기 메시징 연결 |

### 제공하는 제품 역량

- 환경변수 기반 설정 로딩, 진단, 요구 조합 검증
- 서비스별 연결 옵션 및 SDK 확장 설정의 환경변수 기반 파싱·검증
- `RuntimePlan` builder·불변 변형 API, 서비스 카탈로그 및 재사용 가능한 runtime preset을 통한 선언형 bootstrap
- diagnosis를 보존하는 단일 bootstrap과 `RuntimePlan` 기반 동기/비동기 lifecycle assembly
- 서비스별 client factory와 동기/비동기 container의 대칭적인 typed concrete client 접근
- 정책 기반 runtime 상태 확인, runtime health descriptor 및 서비스별·집계 healthcheck
- opt-in managed NATS 연결과 기존 lazy connection builder
- framework-neutral lifespan adapter 및 lifecycle observer
- 외부 서비스 의존성이 없는 canonical empty runtime
- 구조화된 오류의 공통 JSON-safe 직렬화, 재시도, 함수 경계 로깅, 민감정보 마스킹
- `SERVICE_CATALOG` 기반 환경변수 template·설정 reference 생성
- package-root 공개 API와 호환 facade를 API 레퍼런스에서 전수 관리하고, 각 API family를 실행 예제·설정 규칙·`.env.example` key로 연결하는 소비자 추적성
- 안전한 기본 검증 정책이 적용된 Keycloak client, 토큰 획득, JWT 검증·사용자 정보 추출 및 프로비저닝 orchestration

## 7. 제품 원칙

1. **환경변수 우선**: 연결 정보는 환경변수 또는 그에 준하는 Secret 주입 경로에서 오며, 설정 객체 생성 시 임의의 mapping·개별 인자로 우회 주입하지 않는다. 실제 서비스 통합 테스트도 별도 설정 subclass나 test 전용 기본값 대신 같은 서비스 설정 객체를 현재 프로세스 환경변수에서 직접 생성한다.
2. **안전한 기본값**: 운영 환경에서는 TLS 검증과 민감정보 비노출을 기본으로 한다.
3. **명시적 lifecycle**: 생성된 자원의 상태 확인과 종료 책임이 드러나야 한다.
4. **선택적 조립**: 애플리케이션이 실제로 사용하는 서비스만 검증·생성한다.
5. **SDK 차이의 흡수**: 서비스 고유 특성은 보존하되 소비자에게 일관된 계약을 제공한다.
6. **진단 가능성**: 오류는 원인뿐 아니라 복구 방향을 제시하며 secret을 포함하지 않는다.
7. **비파괴적 운영**: 프로비저닝은 선언에서 제거된 원격 리소스를 자동 삭제하지 않는다.
8. **계획 우선, 직접 API 보조**: 일반 애플리케이션 lifecycle은 typed runtime plan으로 선언하고, direct API는 필요한 SDK 세부 제어에 한정한다.
9. **소비자 문서 추적성**: 공개 API, 실행 예제, typed config와 환경변수 template 사이의 연결을 명시하고 package export 또는 설정 field가 추가될 때 누락을 식별할 수 있어야 한다.

## 8. 비목표

다음은 제품의 현재 책임 범위가 아니다.

- 외부 서비스 설치, 배포, 스케일링 자동화
- DB 스키마·마이그레이션 관리
- MinIO bucket, Milvus collection, NATS stream의 업무 리소스 생성·삭제 정책
- Ollama 모델 다운로드와 모델 lifecycle 관리
- Langfuse 대시보드 구성
- FastAPI 등 특정 application framework의 필수 runtime dependency
- 애플리케이션의 도메인·비즈니스 로직
- 호출자가 직접 기록하는 값 또는 generic 함수 경계 로그의 모든 secret 자동 정제
- 외부 서비스 설정을 위한 호출자 제공 mapping·개별 인자 기반 주입 경로

## 9. 성공 지표와 완료 판단

현재 제품 목표는 아래 상태가 모두 충족될 때 달성된 것으로 판단한다.

| 목표 | 검증 가능한 결과 |
| --- | --- |
| 일관된 통합 | 8개 서비스의 설정 객체와 생성 인터페이스, `RuntimePlan` builder·불변 변형 API, 동기·비동기 container의 대칭적인 typed 접근 및 조립 경로가 제공된다. |
| 빠른 진단 | 필수값 누락, 타입·범위 오류, 서비스 조합 오류와 bootstrap 성공·실패에 보존되는 diagnosis를 테스트로 검증한다. |
| 안정적 운영 | startup·기생성 runtime의 정책 기반 healthcheck, health descriptor 무결성, empty runtime, framework-neutral lifespan, startup 실패 정리, sync/async 종료 인터페이스 및 lazy·managed NATS lifecycle을 테스트로 검증한다. |
| 보안 기본값 | 민감정보 비노출, production TLS 제약 및 factory가 적용하는 JWT 알고리즘·검증 불변조건을 테스트로 검증한다. |
| 인증 재사용 | Keycloak token, JWT, provisioning의 성공·실패·멱등성 흐름을 테스트로 검증한다. |
| 소비자 경계 단순화 | 모든 공개 오류가 공통 JSON-safe 직렬화 경로를 사용하고 lifecycle observer와 catalog 기반 설정 문서 생성 경로가 제공된다. |
| 소비자 문서 완전성 | package root 및 호환 facade의 공개 export가 API 레퍼런스에 전수 기록되고, 공개 API family가 예제·설정 가이드·`.env.example`로 추적되며 모든 인식 환경변수 key가 설정 가이드와 template에 한 번 이상 나타난다. |
| 실제 연결 신뢰성 | 실제 외부 서비스 연동은 pytest `integration` marker로 분리하고, 공통 실서비스 gate는 `DOCMESH_ENV=integration`으로 실행 환경을 식별하며, 운영 코드와 동일한 서비스 설정 class가 현재 프로세스 환경변수를 직접 읽도록 검증한다. 서비스별 설정이 불완전하면 해당 검증만 건너뛴다. |

## 10. 주요 위험과 제품 대응

| 위험 | 제품 대응 방향 |
| --- | --- |
| SDK별 동기/비동기 차이 | 공통 lifecycle 계약을 제공하고 NATS는 비동기 runtime에서 다룬다. |
| 민감정보 로그 노출 | 중앙 마스킹과 구조화 오류·이벤트를 제공한다. |
| preflight와 assembly 진단 불일치 | assembly가 실행한 canonical diagnosis를 성공 container와 실패 오류에 보존한다. |
| NATS 지속 연결의 소유권 누락 | opt-in managed handle의 생성·상태 확인·종료를 runtime이 소유하고 lazy builder를 호환 경로로 유지한다. |
| 공개 오류별 응답 변환 중복 | 모든 공개 SDK 오류를 공통 secret-safe 직렬화 경로로 수렴한다. |
| 모든 서비스를 검사해 기동 지연 | 서비스 선택과 병렬 healthcheck를 지원한다. |
| SQLite와 PostgreSQL의 차이 | 별도 factory를 유지하면서 유사한 wrapper 경험을 제공한다. |
| 과도한 Keycloak 권한 | 최소 권한 자격증명 사용을 권장하고 안전한 프로비저닝 흐름을 제공한다. |
| 토큰 header에 따른 검증 정책 완화 | factory가 고정된 알고리즘 허용 목록과 필수 검증 불변조건을 완성한 client를 생성한다. |
| 토큰 클레임 해석 불일치 | 표준 사용자 정보 스키마와 회귀 테스트로 일관성을 유지한다. |
| test 전용 설정과 운영 설정의 동작 불일치 | 통합 테스트에서 별도 `IntegrationConfig`, test 전용 env file 또는 기본 환경 mapping을 만들지 않고 운영 코드와 같은 설정 class와 프로세스 환경변수를 사용한다. |
| 공개 API·설정과 소비자 문서의 drift | package `__all__`, 호환 facade `__all__`, 설정 모델의 환경변수 key를 각각 API inventory와 설정 가이드·`.env.example`의 기준 목록과 대조한다. |

## 11. SRS와의 관계

이 문서는 **왜 이 제품이 필요한지, 어떤 사용자 결과를 만들고 무엇을 범위에서 제외하는지**를 정의한다. 구현 가능한 동작, 입력·출력, 오류, 보안 및 인수 조건은 [SRS](./srs.md)에서 요구사항 식별자로 관리한다.
