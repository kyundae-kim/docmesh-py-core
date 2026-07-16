from __future__ import annotations
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
import inspect
from pathlib import Path
from typing import Any, Generic, Protocol, TypeVar, runtime_checkable

from langfuse import Langfuse
from minio import Minio
from nats import connect as nats_connect
from ollama import Client as OllamaClient
from pymilvus import MilvusClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, URL, make_url

from .config import ConfigError, ConfigIssue, KeycloakConfig, LangfuseConfig, MilvusConfig, MinioConfig, NatsConfig, OllamaConfig, PostgresConfig, ServiceConfigs, SqliteConfig, load_available_service_configs, validate_service_requirements
from .function_logging import log_function_boundary
from .health import HealthCheckResult, async_check_all_services, check_all_services
from .keycloak import KeycloakAuthService
from .security import mask_sensitive_value

HealthCheck = Callable[[], Any]
ClientT = TypeVar('ClientT')


@runtime_checkable
class ServiceClientProtocol(Protocol):
    def check(self) -> object | Awaitable[object]: ...
    def close(self) -> object | Awaitable[object]: ...


@runtime_checkable
class ServiceContainerProtocol(Protocol):
    @property
    def configs(self) -> ServiceConfigs: ...

    @property
    def selected_services(self) -> frozenset[str]: ...

    def get_client(self, service: str) -> Any: ...
    def check(self, **kwargs: Any) -> Any: ...
    def close(self) -> Any: ...


@dataclass(frozen=True)
class MinioRuntimeDefaults:
    bucket: str | None
    request_timeout_seconds: int
    max_retries: int


@dataclass(frozen=True)
class MilvusRuntimeDefaults:
    collection: str | None
    connect_timeout_seconds: int
    max_retries: int
    secure: bool


@dataclass(frozen=True)
class OllamaRuntimeDefaults:
    generation_model: str | None
    embedding_model: str | None
    max_retries: int


class ServiceClientError(RuntimeError):

    @log_function_boundary()
    def __init__(self, *, service: str, operation: str, error_type: str, error: str):
        super().__init__(f'{service} {operation} failed ({error_type}): {error}')
        self.service = service
        self.operation = operation
        self.error_type = error_type
        self.error = error


class ServiceClientWrapperError(ServiceClientError):
    pass


@dataclass(frozen=True)
class ServiceCloseFailure:
    client: Any
    error: Exception


class ServiceCloseError(RuntimeError):
    def __init__(self, failures: tuple[ServiceCloseFailure, ...]):
        super().__init__(f'Failed to close {len(failures)} service client(s)')
        self.failures = failures


@dataclass
class ServiceClientWrapper(Generic[ClientT]):
    client: ClientT
    healthcheck: HealthCheck
    service_name: str = 'unknown'
    close_fn: Callable[[], Any] | None = None
    runtime_defaults: object | None = None

    @log_function_boundary()
    def unwrap(self) -> ClientT:
        return self.client

    @log_function_boundary()
    def ping(self) -> Any:
        try:
            return self.healthcheck()
        except Exception as exc:
            raise ServiceClientWrapperError(
                service=self.service_name,
                operation='healthcheck',
                error_type=_error_type(exc),
                error=mask_sensitive_value(str(exc)) or 'unknown error',
            ) from exc

    @log_function_boundary()
    def check(self) -> Any:
        return self.ping()

    @log_function_boundary()
    def close(self) -> Any:
        if self.close_fn is not None:
            return self.close_fn()
        close_method = getattr(self.client, 'close', None)
        if callable(close_method):
            return close_method()
        return None

    @log_function_boundary()
    def __getattr__(self, name: str) -> Any:
        return getattr(self.client, name)


@dataclass
class ServiceBundle:
    configs: ServiceConfigs
    clients: dict[str, ServiceClientWrapper[Any]]
    selected_services: frozenset[str]
    required_services: frozenset[str] = frozenset()
    _closed: bool = field(default=False, init=False, repr=False)

    @property
    @log_function_boundary()
    def checks(self) -> dict[str, HealthCheck]:
        return {service: client.check for service, client in self.clients.items()}

    @log_function_boundary()
    def get_client(self, service: str) -> ServiceClientWrapper[Any]:
        normalized = service.lower()
        if normalized not in self.clients:
            raise ConfigError(f'Service client is not available: {normalized}')
        return self.clients[normalized]

    @log_function_boundary()
    def check(self, *, parallel: bool = False) -> HealthCheckResult:
        return check_all_services(self.checks, required_services=set(self.required_services), parallel=parallel)

    @log_function_boundary()
    def close(self) -> None:
        if self._closed:
            return
        try:
            close_service_clients(self.clients.values())
        finally:
            self._closed = True

    @log_function_boundary()
    def __enter__(self) -> 'ServiceBundle':
        return self

    @log_function_boundary()
    def __exit__(self, _exc_type, _exc, _traceback) -> None:
        self.close()


@dataclass
class ServiceRuntime:
    configs: ServiceConfigs
    clients: dict[str, Any]
    selected_services: frozenset[str]
    required_services: frozenset[str] = frozenset()
    _closed: bool = field(default=False, init=False, repr=False)

    @property
    @log_function_boundary()
    def checks(self) -> dict[str, HealthCheck]:
        return {
            service: client.check
            for service, client in self.clients.items()
            if callable(getattr(client, 'check', None))
        }

    @log_function_boundary()
    def get_client(self, service: str) -> Any:
        normalized = service.lower()
        if normalized not in self.clients:
            raise ConfigError(f'Service client is not available: {normalized}')
        return self.clients[normalized]

    @log_function_boundary()
    def require(self, service: str) -> Any:
        return self.get_client(service)

    @log_function_boundary()
    async def check(self, *, parallel: bool = False, timeout_seconds: float | None = None, overall_timeout_seconds: float | None = None) -> HealthCheckResult:
        return await async_check_all_services(
            self.checks,
            required_services=set(self.required_services),
            parallel=parallel,
            timeout_seconds=timeout_seconds,
            overall_timeout_seconds=overall_timeout_seconds,
        )

    @log_function_boundary()
    async def close(self) -> None:
        if self._closed:
            return
        try:
            await async_close_service_clients(self.clients.values())
        finally:
            self._closed = True

    @log_function_boundary()
    async def __aenter__(self) -> 'ServiceRuntime':
        return self

    @log_function_boundary()
    async def __aexit__(self, _exc_type, _exc, _traceback) -> None:
        await self.close()


@dataclass(frozen=True)
class NatsConnectionBuilder:
    servers: list[str]
    name: str
    connect_timeout_seconds: int
    max_reconnect_attempts: int
    user: str | None = None
    password: str | None = None
    token: str | None = None
    creds_file: str | None = None
    _connect_fn: Callable[..., Awaitable[Any]] = field(default=nats_connect, repr=False, compare=False)

    @property
    @log_function_boundary()
    def connect_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            'servers': self.servers,
            'name': self.name,
            'connect_timeout': self.connect_timeout_seconds,
            'max_reconnect_attempts': self.max_reconnect_attempts,
        }
        if self.user is not None:
            kwargs['user'] = self.user
        if self.password is not None:
            kwargs['password'] = self.password
        if self.token is not None:
            kwargs['token'] = self.token
        if self.creds_file is not None:
            kwargs['user_credentials'] = self.creds_file
        return kwargs

    @log_function_boundary()
    async def connect(self) -> Any:
        result = self._connect_fn(**self.connect_kwargs)
        if inspect.isawaitable(result):
            return await result
        return result

    @log_function_boundary()
    async def ping(self) -> Any:
        client = await self.connect()
        try:
            flush_method = getattr(client, 'flush', None)
            if callable(flush_method):
                await flush_method()
            return client
        finally:
            await _close_async_client(client)

    @log_function_boundary()
    async def check(self) -> Any:
        return await self.ping()


    @log_function_boundary()
    async def close(self) -> None:
        return None


@log_function_boundary()
def create_keycloak_client(config: KeycloakConfig, *, client_factory: Callable[[KeycloakConfig], Any] | None=None) -> ServiceClientWrapper:
    client = (client_factory or KeycloakAuthService)(config)
    return ServiceClientWrapper(client=client, service_name='keycloak', healthcheck=client.fetch_access_token)


@log_function_boundary()
def create_postgres_client(config: PostgresConfig, *, engine_options: Mapping[str, Any] | None=None, client_factory: Callable[..., Engine] | None=None) -> ServiceClientWrapper[Engine]:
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
async def assemble_service_runtime(
    env: Mapping[str, str],
    *,
    services: set[str] | None = None,
    required: set[str] | None = None,
    one_of: tuple[set[str], ...] = (),
    engine_options: Mapping[str, Mapping[str, Any]] | None = None,
    factory_overrides: Mapping[str, Callable[[Any], Any]] | None = None,
    check_on_startup: bool = False,
    parallel_healthchecks: bool = False,
    healthcheck_timeout_seconds: float | None = None,
    overall_healthcheck_timeout_seconds: float | None = None,
) -> ServiceRuntime:
    configs = load_available_service_configs(env, services=services)
    selected_services = validate_service_requirements(configs, required=required, one_of=one_of)
    options = engine_options or {}
    overrides = factory_overrides or {}
    clients: dict[str, Any] = {}
    service_order = ('keycloak', 'postgres', 'sqlite', 'minio', 'milvus', 'ollama', 'langfuse', 'nats')
    try:
        for service in service_order:
            if service not in selected_services:
                continue
            config = getattr(configs, service)
            if service in overrides:
                client = overrides[service](config)
            elif service == 'postgres':
                client = create_postgres_client(config, engine_options=options.get('postgres'))
            elif service == 'sqlite':
                client = create_sqlite_client(config, engine_options=options.get('sqlite'))
            elif service == 'keycloak':
                client = create_keycloak_client(config)
            elif service == 'minio':
                client = create_minio_client(config)
            elif service == 'milvus':
                client = create_milvus_client(config)
            elif service == 'ollama':
                client = create_ollama_client(config)
            elif service == 'langfuse':
                client = create_langfuse_client(config)
            else:
                client = create_nats_client(config)
            if client is not None:
                clients[service] = client
    except Exception as exc:
        try:
            await async_close_service_clients(clients.values())
        except ServiceCloseError as close_exc:
            exc.add_note(str(close_exc))
        raise
    runtime = ServiceRuntime(
        configs=configs,
        clients=clients,
        selected_services=selected_services,
        required_services=frozenset(service.lower() for service in (required or set())),
    )
    if check_on_startup:
        try:
            await runtime.check(
                parallel=parallel_healthchecks,
                timeout_seconds=healthcheck_timeout_seconds,
                overall_timeout_seconds=overall_healthcheck_timeout_seconds,
            )
        except BaseException:
            await runtime.close()
            raise
    return runtime


@log_function_boundary()
def assemble_services(
    env: Mapping[str, str],
    *,
    services: set[str] | None = None,
    required: set[str] | None = None,
    one_of: tuple[set[str], ...] = (),
    engine_options: Mapping[str, Mapping[str, Any]] | None = None,
    factory_overrides: Mapping[str, Callable[[Any], ServiceClientWrapper[Any] | None]] | None = None,
    healthcheck_overrides: Mapping[str, HealthCheck] | None = None,
    lifecycle_hook: Callable[[str, ServiceClientWrapper[Any]], None] | None = None,
    check_on_startup: bool = False,
    parallel_healthchecks: bool = False,
) -> ServiceBundle:
    configs = load_available_service_configs(env, services=services)
    selected_services = validate_service_requirements(configs, required=required, one_of=one_of)
    if 'nats' in selected_services:
        issue = ConfigIssue(
            service='nats',
            env_key=None,
            reason='NATS uses an async lifecycle and cannot be assembled in the synchronous ServiceBundle',
            error_type='unsupported_sync_assembly',
            remediation='Create NATS separately with create_nats_client()',
        )
        raise ConfigError(issue.reason, issues=(issue,))
    options = engine_options or {}
    overrides = factory_overrides or {}
    healthchecks = healthcheck_overrides or {}
    clients: dict[str, ServiceClientWrapper[Any]] = {}
    try:
        for service in sorted(selected_services):
            config = getattr(configs, service)
            client: ServiceClientWrapper[Any] | None
            if service in overrides:
                client = overrides[service](config)
            elif service == 'postgres':
                client = create_postgres_client(config, engine_options=options.get('postgres'))
            elif service == 'sqlite':
                client = create_sqlite_client(config, engine_options=options.get('sqlite'))
            elif service == 'keycloak':
                client = create_keycloak_client(config)
            elif service == 'minio':
                client = create_minio_client(config)
            elif service == 'milvus':
                client = create_milvus_client(config)
            elif service == 'ollama':
                client = create_ollama_client(config)
            elif service == 'langfuse':
                client = create_langfuse_client(config)
            else:
                continue
            if client is not None:
                if service in healthchecks:
                    client.healthcheck = healthchecks[service]
                clients[service] = client
                if lifecycle_hook is not None:
                    lifecycle_hook(service, client)
    except Exception as exc:
        try:
            close_service_clients(clients.values())
        except ServiceCloseError as close_exc:
            exc.add_note(str(close_exc))
        raise
    bundle = ServiceBundle(
        configs=configs,
        clients=clients,
        selected_services=selected_services,
        required_services=frozenset(service.lower() for service in (required or set())),
    )
    if check_on_startup:
        try:
            bundle.check(parallel=parallel_healthchecks)
        except Exception as exc:
            try:
                bundle.close()
            except ServiceCloseError as close_exc:
                exc.add_note(str(close_exc))
            raise
    return bundle


@log_function_boundary()
def close_service_clients(clients: Iterable[Any]) -> None:
    failures: list[ServiceCloseFailure] = []
    for client in clients:
        if client is None:
            continue
        close_method = getattr(client, 'close', None)
        if callable(close_method):
            try:
                close_method()
            except Exception as exc:
                failures.append(ServiceCloseFailure(client=client, error=exc))
    if failures:
        raise ServiceCloseError(tuple(failures))


@log_function_boundary()
async def async_close_service_clients(clients: Iterable[Any]) -> None:
    failures: list[ServiceCloseFailure] = []
    for client in clients:
        if client is None:
            continue
        close_method = getattr(client, 'close', None)
        if not callable(close_method):
            continue
        try:
            result = close_method()
            if inspect.isawaitable(result):
                await result
        except Exception as exc:
            failures.append(ServiceCloseFailure(client=client, error=exc))
    if failures:
        raise ServiceCloseError(tuple(failures))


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


@log_function_boundary()
async def _close_async_client(client: Any) -> None:
    drain_method = getattr(client, 'drain', None)
    if callable(drain_method):
        drain_result = drain_method()
        if inspect.isawaitable(drain_result):
            await drain_result
            return
    close_method = getattr(client, 'close', None)
    if callable(close_method):
        close_result = close_method()
        if inspect.isawaitable(close_result):
            await close_result


@log_function_boundary()
def _error_type(exc: Exception) -> str:
    name = exc.__class__.__name__
    characters: list[str] = []
    for index, char in enumerate(name):
        if char.isupper() and index > 0:
            characters.append('_')
        characters.append(char.lower())
    return ''.join(characters) or 'error'
