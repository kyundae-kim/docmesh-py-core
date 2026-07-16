from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from langfuse import Langfuse
from minio import Minio
from nats import connect as nats_connect
from ollama import Client as OllamaClient
from pymilvus import MilvusClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, URL, make_url

from .function_logging import log_function_boundary
from .keycloak import KeycloakAuthService
from .service_clients import (
    MilvusRuntimeDefaults, MinioRuntimeDefaults, NatsConnectionBuilder,
    OllamaRuntimeDefaults, ServiceClientWrapper,
)
from .settings import (
    KeycloakConfig, LangfuseConfig, MilvusConfig, MinioConfig, NatsConfig,
    OllamaConfig, PostgresConfig, SqliteConfig,
)


@log_function_boundary()
def create_keycloak_client(config: KeycloakConfig, *, client_factory: Callable[[KeycloakConfig], Any] | None=None) -> ServiceClientWrapper:
    """Create a wrapped Keycloak auth client without performing startup checks."""
    client = (client_factory or KeycloakAuthService)(config)
    return ServiceClientWrapper(client=client, service_name='keycloak', healthcheck=client.fetch_access_token)


@log_function_boundary()
def create_postgres_client(config: PostgresConfig, *, engine_options: Mapping[str, Any] | None=None, client_factory: Callable[..., Engine] | None=None) -> ServiceClientWrapper[Engine]:
    """Create a wrapped SQLAlchemy PostgreSQL engine owned by the caller."""
    engine_builder = client_factory or create_engine
    options = _merge_engine_options(
        {
            'pool_size': config.pool_size,
            'max_overflow': config.max_overflow,
            'connect_args': {'connect_timeout': config.connect_timeout_seconds, 'sslmode': config.sslmode},
        },
        engine_options,
    )
    client = engine_builder(_postgres_url(config), **options)
    return ServiceClientWrapper(client=client, service_name='postgres', healthcheck=lambda: _check_postgres(client), close_fn=client.dispose)


@log_function_boundary()
def create_sqlite_client(config: SqliteConfig, *, engine_options: Mapping[str, Any] | None=None, client_factory: Callable[..., Engine] | None=None, configure_engine: Callable[[Engine, SqliteConfig], None] | None=None) -> ServiceClientWrapper[Engine]:
    """Create a wrapped SQLite engine and install configured pragmas."""
    engine_builder = client_factory or create_engine
    options = _merge_engine_options(
        {'connect_args': {'timeout': config.busy_timeout_ms / 1000, 'check_same_thread': False}},
        engine_options,
    )
    client = engine_builder(_sqlite_url(config), **options)
    (configure_engine or _configure_sqlite_engine)(client, config)
    return ServiceClientWrapper(client=client, service_name='sqlite', healthcheck=lambda: _check_postgres(client), close_fn=client.dispose)


@log_function_boundary()
def create_minio_client(config: MinioConfig, *, client_factory: Callable[..., Minio] | None=None) -> ServiceClientWrapper[Minio]:
    """Create a wrapped MinIO client with a bucket-list health probe."""
    client = (client_factory or Minio)(
        config.endpoint,
        access_key=config.access_key,
        secret_key=config.secret_key,
        secure=config.secure,
        region=config.region,
        cert_check=config.secure,
    )
    return ServiceClientWrapper(
        client=client,
        service_name='minio',
        healthcheck=client.list_buckets,
        runtime_defaults=MinioRuntimeDefaults(
            bucket=config.bucket,
            request_timeout_seconds=config.request_timeout_seconds,
            max_retries=config.max_retries,
        ),
    )


@log_function_boundary()
def create_milvus_client(config: MilvusConfig, *, client_factory: Callable[..., MilvusClient] | None=None) -> ServiceClientWrapper[MilvusClient]:
    """Create a wrapped Milvus client with a collection-list health probe."""
    client = (client_factory or MilvusClient)(
        uri=config.uri,
        token=config.token or '',
        db_name=config.db_name,
        timeout=config.request_timeout_seconds,
    )
    return ServiceClientWrapper(
        client=client,
        service_name='milvus',
        healthcheck=client.list_collections,
        runtime_defaults=MilvusRuntimeDefaults(
            collection=config.collection,
            connect_timeout_seconds=config.connect_timeout_seconds,
            max_retries=config.max_retries,
            secure=config.secure,
        ),
    )


@log_function_boundary()
def create_ollama_client(config: OllamaConfig, *, client_factory: Callable[..., OllamaClient] | None=None) -> ServiceClientWrapper[OllamaClient]:
    """Create a wrapped Ollama client with a process-list health probe."""
    client = (client_factory or OllamaClient)(host=config.host, timeout=config.request_timeout_seconds)
    return ServiceClientWrapper(
        client=client,
        service_name='ollama',
        healthcheck=client.ps,
        runtime_defaults=OllamaRuntimeDefaults(
            generation_model=config.generation_model,
            embedding_model=config.embedding_model,
            max_retries=config.max_retries,
        ),
    )


@log_function_boundary()
def create_langfuse_client(config: LangfuseConfig, *, client_factory: Callable[..., Any] | None=None) -> ServiceClientWrapper | None:
    """Create a wrapped Langfuse client, or ``None`` when disabled."""
    if not config.enabled:
        return None
    client = (client_factory or Langfuse)(
        host=config.host,
        public_key=config.public_key,
        secret_key=config.secret_key,
        timeout=config.request_timeout_seconds,
        environment=config.environment,
        release=config.release,
        tracing_enabled=True,
    )
    return ServiceClientWrapper(client=client, service_name='langfuse', healthcheck=client.auth_check, close_fn=client.flush)


@log_function_boundary()
def create_nats_client(config: NatsConfig, *, connect_factory: Callable[..., Any] | None=None) -> NatsConnectionBuilder:
    """Create a lazy NATS builder without opening a persistent connection."""
    connector = connect_factory or nats_connect
    return NatsConnectionBuilder(
        servers=list(config.servers),
        name=config.name,
        connect_timeout_seconds=config.connect_timeout_seconds,
        max_reconnect_attempts=config.max_reconnect_attempts,
        user=config.user,
        password=config.password,
        token=config.token,
        creds_file=config.creds_file,
        _connect_fn=connector,
    )


@log_function_boundary()
def _merge_engine_options(defaults: Mapping[str, Any], overrides: Mapping[str, Any] | None) -> dict[str, Any]:
    merged = dict(defaults)
    if not overrides:
        return merged
    override_values = dict(overrides)
    if 'connect_args' in override_values:
        merged_connect_args = dict(merged.get('connect_args', {}))
        merged_connect_args.update(dict(override_values.pop('connect_args')))
        merged['connect_args'] = merged_connect_args
    merged.update(override_values)
    return merged


@log_function_boundary()
def _postgres_url(config: PostgresConfig) -> str | URL:
    if config.dsn:
        return make_url(config.dsn)
    return URL.create(
        'postgresql+psycopg',
        username=config.user or '',
        password=config.password or '',
        host=config.host or 'localhost',
        port=config.port,
        database=config.db or '',
    )


@log_function_boundary()
def _sqlite_url(config: SqliteConfig) -> str:
    if config.path == ':memory:':
        return 'sqlite:///:memory:'
    path = Path(config.path)
    database_path = path if path.is_absolute() else path
    if config.readonly:
        return f'sqlite:///file:{database_path.as_posix()}?mode=ro&uri=true'
    return f'sqlite:///{database_path.as_posix()}'


@log_function_boundary()
def _configure_sqlite_engine(client: Any, config: SqliteConfig) -> None:

    @event.listens_for(client, 'connect')
    @log_function_boundary()
    def _apply_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(f'PRAGMA busy_timeout = {config.busy_timeout_ms}')
            if config.enable_wal:
                cursor.execute('PRAGMA journal_mode=WAL')
        finally:
            cursor.close()


@log_function_boundary()
def _check_postgres(client: Any) -> Any:
    with client.connect() as connection:
        return connection.exec_driver_sql('SELECT 1')
