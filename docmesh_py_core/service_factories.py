from __future__ import annotations

from pathlib import Path
from typing import Any

from langfuse import Langfuse
from minio import Minio
from nats import connect as nats_connect
from ollama import Client as OllamaClient
from pymilvus import MilvusClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, URL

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


_DEFAULT_NATS_CONNECTION_NAME = "docmesh-py-core"


@log_function_boundary()
def create_keycloak_client(config: KeycloakConfig) -> ServiceClientWrapper:
    """Create a wrapped Keycloak auth client without performing startup checks."""
    client = KeycloakAuthService(config, allowed_algorithms=("RS256",))
    return ServiceClientWrapper(client=client, service_name='keycloak', healthcheck=client.fetch_access_token)


@log_function_boundary()
def create_postgres_client(config: PostgresConfig) -> ServiceClientWrapper[Engine]:
    """Create a wrapped SQLAlchemy PostgreSQL engine owned by the caller."""
    connect_args = {
        'connect_timeout': config.connect_timeout_seconds,
        'sslmode': config.sslmode,
    }
    if config.application_name is not None:
        connect_args['application_name'] = config.application_name
    options = {
        'pool_size': config.pool_size,
        'max_overflow': config.max_overflow,
        'pool_pre_ping': config.pool_pre_ping,
        'pool_recycle': config.pool_recycle_seconds,
        'echo': config.echo,
        'connect_args': connect_args,
    }
    client = create_engine(_postgres_url(config), **options)
    return ServiceClientWrapper(client=client, service_name='postgres', healthcheck=lambda: _check_postgres(client), close_fn=client.dispose)


@log_function_boundary()
def create_sqlite_client(config: SqliteConfig) -> ServiceClientWrapper[Engine]:
    """Create a wrapped SQLite engine and install configured pragmas."""
    options = {
        'echo': config.echo,
        'connect_args': {
            'timeout': config.busy_timeout_ms / 1000,
            'check_same_thread': config.check_same_thread,
        },
    }
    client = create_engine(_sqlite_url(config), **options)
    _configure_sqlite_engine(client, config)
    return ServiceClientWrapper(client=client, service_name='sqlite', healthcheck=lambda: _check_postgres(client), close_fn=client.dispose)


@log_function_boundary()
def create_minio_client(config: MinioConfig) -> ServiceClientWrapper[Minio]:
    """Create a wrapped MinIO client with a bucket-list health probe."""
    client = Minio(
        config.endpoint,
        access_key=config.access_key,
        secret_key=config.secret_key,
        secure=config.secure,
        region=config.region,
        cert_check=config.cert_check,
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
def create_milvus_client(config: MilvusConfig) -> ServiceClientWrapper[MilvusClient]:
    """Create a wrapped Milvus client with a collection-list health probe."""
    client = MilvusClient(
        uri=config.endpoint,
        token=config.token or '',
        db_name=config.db_name,
        timeout=config.request_timeout_seconds,
        secure=config.secure,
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
def create_ollama_client(config: OllamaConfig) -> ServiceClientWrapper[OllamaClient]:
    """Create a wrapped Ollama client with a process-list health probe."""
    client = OllamaClient(
        host=config.host,
        timeout=config.request_timeout_seconds,
        verify=config.verify_ssl,
        follow_redirects=config.follow_redirects,
    )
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
def create_langfuse_client(config: LangfuseConfig) -> ServiceClientWrapper | None:
    """Create a wrapped Langfuse client, or ``None`` when disabled."""
    if not config.enabled:
        return None
    client = Langfuse(
        host=config.host,
        public_key=config.public_key,
        secret_key=config.secret_key,
        timeout=config.request_timeout_seconds,
        environment=config.environment,
        release=config.release,
        debug=config.debug,
        tracing_enabled=config.tracing_enabled,
        flush_at=config.flush_at,
        flush_interval=config.flush_interval_seconds,
        sample_rate=config.sample_rate,
    )
    return ServiceClientWrapper(client=client, service_name='langfuse', healthcheck=client.auth_check, close_fn=client.flush)


@log_function_boundary()
def create_nats_client(config: NatsConfig) -> NatsConnectionBuilder:
    """Create a lazy NATS builder without opening a persistent connection."""
    return NatsConnectionBuilder(
        servers=list(config.servers),
        name=config.name if "name" in config.model_fields_set else _DEFAULT_NATS_CONNECTION_NAME,
        connect_timeout_seconds=config.connect_timeout_seconds,
        max_reconnect_attempts=config.max_reconnect_attempts,
        reconnect_time_wait_seconds=config.reconnect_time_wait_seconds,
        ping_interval_seconds=config.ping_interval_seconds,
        max_outstanding_pings=config.max_outstanding_pings,
        no_echo=config.no_echo,
        user=config.user,
        password=config.password,
        token=config.token,
        creds_file=config.creds_file,
        _connect_fn=nats_connect,
    )


def _postgres_url(config: PostgresConfig) -> str | URL:
    return URL.create(
        'postgresql+psycopg',
        username=config.user,
        password=config.password,
        host=config.host,
        port=config.port,
        database=config.db,
    )


def _sqlite_url(config: SqliteConfig) -> str:
    if config.path == ':memory:':
        return 'sqlite:///:memory:'
    path = Path(config.path)
    database_path = path if path.is_absolute() else path
    if config.readonly:
        return f'sqlite:///file:{database_path.as_posix()}?mode=ro&uri=true'
    return f'sqlite:///{database_path.as_posix()}'


def _configure_sqlite_engine(client: Any, config: SqliteConfig) -> None:

    @event.listens_for(client, 'connect')
    def _apply_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(f'PRAGMA busy_timeout = {config.busy_timeout_ms}')
            if config.enable_wal:
                cursor.execute('PRAGMA journal_mode=WAL')
        finally:
            cursor.close()


def _check_postgres(client: Any) -> Any:
    with client.connect() as connection:
        return connection.exec_driver_sql('SELECT 1')
