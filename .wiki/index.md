# Wiki Index

> `docmesh-py-core` SDK 지식베이스 콘텐츠 카탈로그.
> 새 세션 시작 시 이 파일을 먼저 읽어 기존 페이지를 파악할 것.
> Last updated: 2026-08-01 | Total pages: 25 | Raw sources: 6

---

## Entities
<!-- 알파벳순 — 서비스, 라이브러리, 외부 시스템 등 구체적 존재 -->

- [[docmesh-config]] — 환경변수 전용 설정·진단·runtime plan 메타데이터를 제공하는 별도 패키지
- [[keycloak]] — IAM 서버. 토큰 발급·JWT 검증·사용자 정보·프로비저닝
- [[langfuse]] — LLM 관찰성 플랫폼. 비활성화 가능, flush() close 패턴
- [[milvus]] — 벡터 DB. `list_collections()` 헬스체크
- [[minio]] — S3 호환 오브젝트 스토리지. `list_buckets()` 헬스체크
- [[nats]] — 메시지 브로커. 비동기 연결 빌더 패턴
- [[ollama]] — 로컬 LLM 추론 서버. `ps()` 헬스체크
- [[postgres]] — 관계형 DB. SQLAlchemy Engine, `SELECT 1` 헬스체크
- [[sqlite]] — 경량 관계형 DB. optional settings, `:memory:` 지원, `SELECT 1` 헬스체크

---

## Concepts
<!-- 알파벳순 — 설계 원칙, 패턴, 기술 개념 -->

- [[docmesh-sdk-overview]] — SDK 전체 구조, 공개 API, 모듈 역할 요약
- [[health-check-pattern]] — 다중 서비스 헬스체크 집계, required_services, 타이머 주입
- [[keycloak-auth-flow]] — 토큰 발급(grant type별), JWT 검증(HS256/RS256), 사용자 정보 추출
- [[keycloak-provisioning]] — Realm/Client/Role 선언 반영, Dry-run, 멱등성, 부분 실패 처리
- [[observability-utilities]] — 구조화 서비스 로그 이벤트와 민감정보 자동 마스킹
- [[pagination-and-retry]] — `Page` 모델과 지수 백오프 `retry_call()` 유틸리티
- [[serialization-and-snapshots]] — `to_serializable()`와 안전한 설정 스냅샷 생성
- [[sensitive-value-masking]] — 로그/에러 내 password·token·secret 자동 마스킹
- [[service-factory-registry]] — ServiceClientWrapper, NatsConnectionBuilder, 서비스 추가 패턴
- [[settings-system]] — pydantic-settings 계층, 환경 변수 목록, 교차 검증 규칙
- [[test-strategy]] — 유닛(mock 주입) vs 인테그레이션(DOCMESH_ENV=integration) 테스트

---

## Comparisons
<!-- 두 접근법의 비교 분석 -->

- [[docmesh-config-vs-docmesh-py-core]] — 공유 upstream 설정 계층과 SDK 실행 계층의 책임 차이

---

## Decisions (ADR)
<!-- 명시적 설계 결정 기록 -->

_(아직 없음)_

---

## Queries
<!-- 비자명한 질문에 대한 종합 답변 (재도출 비용이 높은 것만) -->

- [[docmesh-config-contract-validation]] — 공개 API·환경변수·진단·보안·wheel을 계층별로 검증하는 계약 테스트 방법
- [[docmesh-config-adoption-optimization]] — upstream 적용 결과와 소비자 구현 소스를 줄이는 resolver·plan builder·설정 catalog 개선안
- [[future-development-roadmap]] — 현재 위키와 구현 상태를 기준으로 한 우선순위별 향후 개발/개선 제안
- [[sqlite-adoption-plan]] — 이 SDK에 SQLite를 추가할 때의 설정·팩토리·헬스체크·테스트 설계안
