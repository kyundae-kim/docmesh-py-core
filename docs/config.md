# 서비스 연결 및 SDK 확장 설정

`docmesh-py-core`의 서비스 설정은 프로세스 환경변수에서 직접 로드된다. 설정 객체나 factory에 mapping, 개별 연결 값 또는 임의 SDK kwargs를 전달할 수 없다.

## 사용 원칙

1. 애플리케이션이 사용할 서비스만 `load_service_configs(services={...})`로 선택한다.
2. 각 환경변수는 서비스별 `BaseSettings` 모델에서 typed 값으로 파싱·검증된다.
3. 검증이 끝난 설정만 `create_*_client(config)` factory가 SDK 생성자에 전달한다.
4. 지원하지 않는 SDK 옵션은 임의 kwargs로 우회하지 않고 설정 모델과 이 문서에 명시적으로 추가한다.
5. production에서는 TLS 전송 및 인증서 검증을 비활성화할 수 없다.

전체 환경변수 예시는 [`.env.example`](../.env.example)을 참고한다.

## PostgreSQL SQLAlchemy 옵션

| 환경변수 | 타입 | 기본값 | SDK 적용 위치 |
| --- | --- | --- | --- |
| `POSTGRES_POOL_SIZE` | int, 1 이상 | `5` | `create_engine(pool_size=...)` |
| `POSTGRES_MAX_OVERFLOW` | int, 0 이상 | `10` | `create_engine(max_overflow=...)` |
| `POSTGRES_POOL_PRE_PING` | bool | `false` | `create_engine(pool_pre_ping=...)` |
| `POSTGRES_POOL_RECYCLE_SECONDS` | int, -1 이상 | `-1` | `create_engine(pool_recycle=...)` |
| `POSTGRES_ECHO` | bool | `false` | `create_engine(echo=...)` |
| `POSTGRES_APPLICATION_NAME` | string | 미설정 | PostgreSQL `connect_args.application_name` |

`POSTGRES_CONNECT_TIMEOUT_SECONDS`와 `POSTGRES_SSLMODE`도 `connect_args`에 적용된다.

## SQLite SQLAlchemy 옵션

| 환경변수 | 타입 | 기본값 | SDK 적용 위치 |
| --- | --- | --- | --- |
| `SQLITE_CHECK_SAME_THREAD` | bool | `false` | `connect_args.check_same_thread` |
| `SQLITE_ECHO` | bool | `false` | `create_engine(echo=...)` |
| `SQLITE_BUSY_TIMEOUT_MS` | int, 0 이상 | `5000` | 연결 timeout 및 `PRAGMA busy_timeout` |

## MinIO 옵션

| 환경변수 | 타입 | 기본값 | SDK 적용 위치 |
| --- | --- | --- | --- |
| `MINIO_SECURE` | bool | `true` | `Minio(secure=...)` |
| `MINIO_CERT_CHECK` | bool | `true` | `Minio(cert_check=...)` |
| `MINIO_REGION` | string | 미설정 | `Minio(region=...)` |

production에서는 `MINIO_SECURE`와 `MINIO_CERT_CHECK`가 모두 `true`여야 한다.

## Milvus 옵션

| 환경변수 | 타입 | 기본값 | SDK 적용 위치 |
| --- | --- | --- | --- |
| `MILVUS_ENDPOINT` | string | 필수 | `MilvusClient(uri=...)` |
| `MILVUS_DB_NAME` | string | `default` | `MilvusClient(db_name=...)` |
| `MILVUS_REQUEST_TIMEOUT_SECONDS` | int, 1 이상 | `30` | `MilvusClient(timeout=...)` |
| `MILVUS_SECURE` | bool | `false` | `MilvusClient(secure=...)` |

production에서는 `MILVUS_SECURE=true`가 필요하다.

## Ollama HTTP 옵션

| 환경변수 | 타입 | 기본값 | SDK 적용 위치 |
| --- | --- | --- | --- |
| `OLLAMA_REQUEST_TIMEOUT_SECONDS` | int, 1 이상 | `120` | `Client(timeout=...)` |
| `OLLAMA_VERIFY_SSL` | bool | `true` | `Client(verify=...)` |
| `OLLAMA_FOLLOW_REDIRECTS` | bool | `true` | `Client(follow_redirects=...)` |

production에서는 `OLLAMA_VERIFY_SSL=true`가 필요하다.

## Langfuse 옵션

| 환경변수 | 타입 | 기본값 | SDK 적용 위치 |
| --- | --- | --- | --- |
| `LANGFUSE_DEBUG` | bool | `false` | `Langfuse(debug=...)` |
| `LANGFUSE_TRACING_ENABLED` | bool | `true` | `Langfuse(tracing_enabled=...)` |
| `LANGFUSE_FLUSH_AT` | int, 1 이상 | SDK 기본값 | `Langfuse(flush_at=...)` |
| `LANGFUSE_FLUSH_INTERVAL_SECONDS` | float, 0 초과 | SDK 기본값 | `Langfuse(flush_interval=...)` |
| `LANGFUSE_SAMPLE_RATE` | float, 0~1 | SDK 기본값 | `Langfuse(sample_rate=...)` |

## NATS 옵션

| 환경변수 | 타입 | 기본값 | SDK 적용 위치 |
| --- | --- | --- | --- |
| `NATS_CONNECT_TIMEOUT_SECONDS` | int, 1 이상 | `10` | `nats.connect(connect_timeout=...)` |
| `NATS_MAX_RECONNECT_ATTEMPTS` | int, 0 이상 | `10` | `nats.connect(max_reconnect_attempts=...)` |
| `NATS_RECONNECT_TIME_WAIT_SECONDS` | float, 0 초과 | `2.0` | `nats.connect(reconnect_time_wait=...)` |
| `NATS_PING_INTERVAL_SECONDS` | int, 1 이상 | `120` | `nats.connect(ping_interval=...)` |
| `NATS_MAX_OUTSTANDING_PINGS` | int, 1 이상 | `2` | `nats.connect(max_outstanding_pings=...)` |
| `NATS_NO_ECHO` | bool | `false` | `nats.connect(no_echo=...)` |

NATS factory는 연결을 즉시 열지 않고, 위 설정을 보존한 `NatsConnectionBuilder`를 반환한다.
