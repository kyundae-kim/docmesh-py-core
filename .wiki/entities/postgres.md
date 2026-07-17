---
title: PostgreSQL
created: 2026-06-10
updated: 2026-07-17
type: entity
tags: [service-connection]
sources: [raw/articles/prd.md, raw/project-docs/config.md]
confidence: high
---

# PostgreSQL

관계형 데이터베이스. SQLAlchemy Engine으로 연결 관리.
`ServiceClientWrapper`로 감싸 `ping()`이 `SELECT 1`을 실행한다.

## 연결 방식

새 설정은 `POSTGRES_HOST` + `POSTGRES_DB` + `POSTGRES_USER` + `POSTGRES_PASSWORD`를 사용한다.
`POSTGRES_DSN`은 하위 호환용 deprecated 설정이며 사용 시 경고가 발생한다. DSN과 개별 연결 필드를 혼용하면 설정 오류가 발생한다.

## 주요 설정

| 변수 | 기본값 | 설명 |
|------|--------|------|
| `POSTGRES_PORT` | `5432` | 포트 |
| `POSTGRES_SSLMODE` | `prefer` | SSL 모드 |
| `POSTGRES_POOL_SIZE` | `5` | 커넥션 풀 크기 |
| `POSTGRES_MAX_OVERFLOW` | `10` | 최대 초과 연결 수 |
| `POSTGRES_CONNECT_TIMEOUT_SECONDS` | `10` | 연결 타임아웃 |

## 관련 개념

- [[service-factory-registry]] — SQLAlchemy Engine 생성
- [[settings-system]] — `PostgresConfig`
