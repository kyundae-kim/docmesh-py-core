from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
import inspect
from typing import Any, Awaitable as TypingAwaitable, Generic, Protocol, TypeVar, cast, runtime_checkable

from nats import connect as nats_connect

from .config import ServiceConfigs
from .error_utils import exception_reason_code
from .errors import ServiceUnavailableError
from .function_logging import log_function_boundary
from .runtime_plan import Service
from .security import mask_sensitive_value


HealthCheck = Callable[[], Any]
ClientT = TypeVar("ClientT")


@runtime_checkable
class ServiceClientProtocol(Protocol):
    """Runtime-checkable health and shutdown contract for service clients."""

    def check(self) -> object | Awaitable[object]: ...
    def close(self) -> object | Awaitable[object]: ...


@runtime_checkable
class ServiceHandle(ServiceClientProtocol, Protocol):
    """Common named lifecycle handle returned by built-in service factories."""

    service_name: str


@runtime_checkable
class ServiceContainerProtocol(Protocol):
    """Minimal consumer contract shared by sync and async containers."""

    @property
    def configs(self) -> ServiceConfigs: ...

    @property
    def selected_services(self) -> frozenset[str]: ...

    def get_client(self, service: Service | str) -> Any: ...
    def require_client(
        self,
        service: Service | str,
        expected_type: type[ClientT],
    ) -> ClientT: ...
    def check(self, **kwargs: Any) -> Any: ...
    def close(self) -> Any: ...


@dataclass(frozen=True)
class MinioRuntimeDefaults:
    """MinIO options preserved for operations outside the SDK constructor."""

    bucket: str | None
    request_timeout_seconds: int
    max_retries: int


@dataclass(frozen=True)
class MilvusRuntimeDefaults:
    """Milvus options preserved for downstream collection operations."""

    collection: str | None
    connect_timeout_seconds: int
    max_retries: int
    secure: bool


@dataclass(frozen=True)
class OllamaRuntimeDefaults:
    """Ollama model and retry defaults preserved beside the client."""

    generation_model: str | None
    embedding_model: str | None
    max_retries: int


class ServiceClientError(ServiceUnavailableError, RuntimeError):
    """Structured, secret-safe failure raised by a service client operation."""

    def __init__(self, *, service: str, operation: str, error_type: str, error: str):
        super().__init__(
            f'{service} {operation} failed ({error_type}): {error}',
            service=service,
            reason_code=error_type,
            remediation=f'Check the {service} service and retry the {operation}',
        )
        self.operation = operation
        self.error_type = error_type
        self.error = error


class ServiceClientWrapperError(ServiceClientError):
    """Health-check failure normalized by ``ServiceClientWrapper``."""


@dataclass
class ServiceClientWrapper(Generic[ClientT]):
    """Generic adapter exposing a concrete client through common lifecycle APIs."""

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
                error_type=exception_reason_code(exc),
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

    def __getattr__(self, name: str) -> Any:
        return getattr(self.client, name)


@dataclass(frozen=True)
class NatsConnectionBuilder:
    """Lazy NATS connection builder with temporary health-check connections."""

    servers: list[str]
    name: str
    connect_timeout_seconds: int
    max_reconnect_attempts: int
    reconnect_time_wait_seconds: float = 2.0
    ping_interval_seconds: int = 120
    max_outstanding_pings: int = 2
    no_echo: bool = False
    service_name: str = field(default='nats', init=False)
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
            'reconnect_time_wait': self.reconnect_time_wait_seconds,
            'ping_interval': self.ping_interval_seconds,
            'max_outstanding_pings': self.max_outstanding_pings,
            'no_echo': self.no_echo,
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
                await cast(TypingAwaitable[Any], flush_method())
            return client
        finally:
            await _close_async_client(client)

    @log_function_boundary()
    async def check(self) -> Any:
        return await self.ping()


    @log_function_boundary()
    async def close(self) -> None:
        return None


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
