from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
import inspect
from typing import Any

from .config import ConfigError, ServiceConfigs
from .errors import (
    ServiceNotInitializedError, ServiceNotSelectedError, ShutdownError,
)
from .function_logging import log_function_boundary
from .health import HealthCheckResult, async_check_all_services, check_all_services
from .runtime_plan import Service
from .service_clients import HealthCheck, ServiceClientWrapper, ServiceHandle


@dataclass(frozen=True)
class ServiceCloseFailure:
    """One client and exception captured during best-effort shutdown."""

    client: Any
    error: Exception


class ServiceCloseError(ShutdownError, RuntimeError):
    """Aggregate error raised after all client closes have been attempted."""

    def __init__(self, failures: tuple[ServiceCloseFailure, ...]):
        super().__init__(
            f'Failed to close {len(failures)} service client(s)',
            reason_code='shutdown_failed',
            remediation='Inspect each failure and verify client shutdown support',
        )
        self.failures = failures


@dataclass
class ServiceBundle:
    """Synchronous container owning selected wrapped service clients."""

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
    def get_client(self, service: Service | str) -> ServiceClientWrapper[Any]:
        normalized = service.value if isinstance(service, Service) else service.lower()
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
    """Typed asynchronous container owning configured service clients."""

    configs: ServiceConfigs
    clients: dict[Service, ServiceHandle]
    selected_services: frozenset[Service]
    required_services: frozenset[Service] = frozenset()
    startup_healthcheck_result: HealthCheckResult | None = None
    _closed: bool = field(default=False, init=False, repr=False)

    @property
    @log_function_boundary()
    def checks(self) -> dict[Service, HealthCheck]:
        return {
            service: client.check
            for service, client in self.clients.items()
            if callable(getattr(client, 'check', None))
        }

    @log_function_boundary()
    def get_client(self, service: Service | str) -> Any:
        normalized = Service.parse(service)
        if normalized not in self.clients:
            raise ConfigError(f'Service client is not available: {normalized}')
        return self.clients[normalized]

    @log_function_boundary()
    def get(self, service: Service | str) -> ServiceHandle | None:
        """Return a selected service client, or ``None`` if it was not initialized."""
        normalized = Service.parse(service)
        if normalized not in self.selected_services:
            return None
        return self.clients.get(normalized)

    @log_function_boundary()
    def require(self, service: Service | str) -> ServiceHandle:
        """Return a client or raise a structured selection/initialization error."""
        normalized = Service.parse(service)
        if normalized not in self.selected_services:
            raise ServiceNotSelectedError(
                f'Service is not selected: {normalized.value}',
                service=normalized.value,
                reason_code='service_not_selected',
                remediation='Include the service in RuntimePlan.services',
            )
        client = self.clients.get(normalized)
        if client is None:
            raise ServiceNotInitializedError(
                f'Service did not produce a runtime client: {normalized.value}',
                service=normalized.value,
                reason_code='service_not_initialized',
                remediation='Check service configuration, enabled state, and factory output',
            )
        return client

    @log_function_boundary()
    async def check(self, *, parallel: bool = False, timeout_seconds: float | None = None, overall_timeout_seconds: float | None = None) -> HealthCheckResult:
        return await async_check_all_services(
            {service.value: check for service, check in self.checks.items()},
            required_services={service.value for service in self.required_services},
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


@log_function_boundary()
def close_service_clients(clients: Iterable[Any]) -> None:
    """Close every synchronous client and aggregate all shutdown failures."""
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
    """Close sync or async clients sequentially and aggregate all failures."""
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
