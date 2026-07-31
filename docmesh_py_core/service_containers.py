from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass, field
import inspect
from typing import Any, TypeVar

from .config import ConfigError, EnvironmentDiagnosis, ServiceConfigs
from .errors import (
    RuntimeHealthDescriptorError, ServiceClientTypeError,
    ServiceNotInitializedError, ServiceNotSelectedError, ShutdownError,
)
from .function_logging import log_function_boundary
from .health import (
    HealthCheckError, HealthCheckResult, async_check_all_services, check_all_services,
)
from .lifecycle import LifecycleObserver, _emit_lifecycle
from .runtime_plan import HealthcheckPolicy, Service, StartupFailureMode
from .service_clients import HealthCheck, ServiceClientWrapper, ServiceHandle


ClientT = TypeVar("ClientT")
ServiceKeyT = TypeVar("ServiceKeyT", str, Service)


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


@dataclass(frozen=True)
class RuntimeHealthDescriptor:
    """Immutable runtime health metadata tied to one initialized service."""

    service: Service
    check: HealthCheck
    required: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "service", Service.parse(self.service))
        if not callable(self.check):
            raise RuntimeHealthDescriptorError(
                "Runtime health descriptor check must be callable",
                service=self.service.value,
                reason_code="invalid_health_descriptor_check",
                remediation="Provide a callable healthcheck callback",
            )


@dataclass
class ServiceBundle:
    """Synchronous container owning selected wrapped service clients."""

    configs: ServiceConfigs
    clients: dict[str, ServiceHandle]
    selected_services: frozenset[str]
    required_services: frozenset[str] = frozenset()
    diagnosis: EnvironmentDiagnosis | None = None
    startup_healthcheck_result: HealthCheckResult | None = None
    observer: LifecycleObserver | None = field(default=None, repr=False)
    _closed: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        self.selected_services = frozenset(
            Service.parse(service).value for service in self.selected_services
        )
        self.required_services = frozenset(
            Service.parse(service).value for service in self.required_services
        )

    @property
    @log_function_boundary()
    def checks(self) -> dict[str, HealthCheck]:
        return {service: client.check for service, client in self.clients.items()}

    @log_function_boundary()
    def get_client(self, service: Service | str) -> ServiceHandle:
        normalized = service.value if isinstance(service, Service) else service.lower()
        if normalized not in self.clients:
            raise ConfigError(f'Service client is not available: {normalized}')
        return self.clients[normalized]

    @log_function_boundary()
    def get(self, service: Service | str) -> ServiceHandle | None:
        normalized = Service.parse(service).value
        if normalized not in self.selected_services:
            return None
        return self.clients.get(normalized)

    @log_function_boundary()
    def require(self, service: Service | str) -> ServiceHandle:
        normalized = Service.parse(service).value
        return _require_service_handle(
            self.clients, self.selected_services, normalized, normalized,
        )

    @log_function_boundary()
    def require_client(
        self,
        service: Service | str,
        expected_type: type[ClientT],
    ) -> ClientT:
        normalized = Service.parse(service)
        return _require_concrete_client(
            self.require(normalized), normalized, expected_type,
        )

    @log_function_boundary()
    def check(self, *, parallel: bool = False) -> HealthCheckResult:
        return check_all_services(self.checks, required_services=set(self.required_services), parallel=parallel)

    @log_function_boundary()
    def close(self) -> None:
        if self._closed:
            return
        _emit_lifecycle(self.observer, "shutdown", "started")
        try:
            close_service_clients(self.clients.values())
        except Exception as exc:
            _emit_lifecycle(self.observer, "shutdown", "failed", error=str(exc))
            raise
        finally:
            self._closed = True
        _emit_lifecycle(self.observer, "shutdown", "succeeded")

    def __enter__(self) -> 'ServiceBundle':
        return self

    def __exit__(self, _exc_type, _exc, _traceback) -> None:
        self.close()


@dataclass
class ServiceRuntime:
    """Typed asynchronous container owning configured service clients."""

    configs: ServiceConfigs
    clients: dict[Service, ServiceHandle]
    selected_services: frozenset[Service]
    required_services: frozenset[Service] = frozenset()
    health_descriptors: tuple[RuntimeHealthDescriptor, ...] | None = None
    diagnosis: EnvironmentDiagnosis | None = None
    startup_healthcheck_result: HealthCheckResult | None = None
    observer: LifecycleObserver | None = field(default=None, repr=False)
    _closed: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        self.clients = {
            Service.parse(service): client for service, client in self.clients.items()
        }
        self.selected_services = frozenset(
            Service.parse(service) for service in self.selected_services
        )
        self.required_services = frozenset(
            Service.parse(service) for service in self.required_services
        )
        descriptors = self.health_descriptors
        if descriptors is None:
            descriptors = tuple(
                RuntimeHealthDescriptor(
                    service=service,
                    check=client.check,
                    required=service in self.required_services,
                )
                for service, client in self.clients.items()
                if callable(getattr(client, 'check', None))
            )
        self.health_descriptors = tuple(descriptors)
        self._validate_health_descriptors()

    def _validate_health_descriptors(self) -> None:
        descriptors = self.health_descriptors or ()
        services = [descriptor.service for descriptor in descriptors]
        if len(set(services)) != len(services):
            self._raise_descriptor_error(
                "Runtime health descriptors contain a duplicate service",
                reason_code="duplicate_health_descriptor",
            )
        for descriptor in descriptors:
            client = self.clients.get(descriptor.service)
            if descriptor.service not in self.selected_services or client is None:
                self._raise_descriptor_error(
                    f"Health descriptor references an uninitialized service: {descriptor.service.value}",
                    service=descriptor.service,
                    reason_code="health_descriptor_service_not_initialized",
                )
            handle_name = getattr(client, "service_name", None)
            if handle_name != descriptor.service.value:
                self._raise_descriptor_error(
                    f"Health descriptor service does not match lifecycle handle: {descriptor.service.value}",
                    service=descriptor.service,
                    reason_code="health_descriptor_service_mismatch",
                )
            expected_required = descriptor.service in self.required_services
            if descriptor.required is not expected_required:
                self._raise_descriptor_error(
                    f"Health descriptor required flag does not match runtime plan: {descriptor.service.value}",
                    service=descriptor.service,
                    reason_code="health_descriptor_required_mismatch",
                )
        described = set(services)
        missing_clients = set(self.clients).difference(described)
        if missing_clients:
            service = next(iter(missing_clients))
            self._raise_descriptor_error(
                f"Initialized service is missing a health descriptor: {service.value}",
                service=service,
                reason_code="missing_health_descriptor",
            )
        missing_required = self.required_services.difference(described)
        if missing_required:
            service = next(iter(missing_required))
            self._raise_descriptor_error(
                f"Required service is not healthcheck capable: {service.value}",
                service=service,
                reason_code="required_service_not_healthcheck_capable",
            )

    @staticmethod
    def _raise_descriptor_error(
        message: str,
        *,
        reason_code: str,
        service: Service | None = None,
    ) -> None:
        raise RuntimeHealthDescriptorError(
            message,
            service=service.value if service is not None else None,
            reason_code=reason_code,
            remediation="Align runtime clients, selected services, and health descriptors",
        )

    @property
    @log_function_boundary()
    def checks(self) -> dict[Service, HealthCheck]:
        return {
            descriptor.service: descriptor.check
            for descriptor in (self.health_descriptors or ())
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
        return _require_service_handle(
            self.clients, self.selected_services, normalized, normalized.value,
        )

    @log_function_boundary()
    def require_client(
        self,
        service: Service | str,
        expected_type: type[ClientT],
    ) -> ClientT:
        normalized = Service.parse(service)
        return _require_concrete_client(
            self.require(normalized), normalized, expected_type,
        )

    @log_function_boundary()
    async def check(self, *, parallel: bool = False, timeout_seconds: float | None = None, overall_timeout_seconds: float | None = None) -> HealthCheckResult:
        return await async_check_all_services(
            {service.value: check for service, check in self.checks.items()},
            required_services={
                descriptor.service.value
                for descriptor in (self.health_descriptors or ())
                if descriptor.required
            },
            parallel=parallel,
            timeout_seconds=timeout_seconds,
            overall_timeout_seconds=overall_timeout_seconds,
        )

    @log_function_boundary()
    async def check_with_policy(
        self,
        policy: HealthcheckPolicy,
    ) -> HealthCheckResult:
        """Apply a health policy without closing or otherwise mutating ownership."""
        if not isinstance(policy, HealthcheckPolicy):
            raise TypeError("policy must be a HealthcheckPolicy")
        _emit_lifecycle(self.observer, "healthcheck", "started")
        for attempt in range(policy.attempts):
            try:
                result = await self.check(
                    parallel=policy.parallel,
                    timeout_seconds=policy.timeout_seconds,
                    overall_timeout_seconds=policy.overall_timeout_seconds,
                )
                _emit_lifecycle(
                    self.observer, "healthcheck", "succeeded", retry_count=attempt,
                )
                return result
            except HealthCheckError as exc:
                if attempt + 1 < policy.attempts:
                    _emit_lifecycle(
                        self.observer, "healthcheck", "retrying",
                        retry_count=attempt + 1, error=str(exc),
                    )
                    if policy.retry_delay_seconds:
                        await asyncio.sleep(policy.retry_delay_seconds)
                    continue
                _emit_lifecycle(
                    self.observer, "healthcheck", "failed",
                    retry_count=attempt, error=str(exc),
                )
                if policy.failure_mode == StartupFailureMode.REPORT:
                    if exc.result is None:
                        raise
                    return exc.result
                raise
        raise AssertionError("HealthcheckPolicy.attempts must be at least one")

    @log_function_boundary()
    async def close(self) -> None:
        if self._closed:
            return
        _emit_lifecycle(self.observer, "shutdown", "started")
        try:
            await async_close_service_clients(self.clients.values())
        except Exception as exc:
            _emit_lifecycle(self.observer, "shutdown", "failed", error=str(exc))
            raise
        finally:
            self._closed = True
        _emit_lifecycle(self.observer, "shutdown", "succeeded")

    async def __aenter__(self) -> 'ServiceRuntime':
        return self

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


def _require_service_handle(
    clients: dict[ServiceKeyT, ServiceHandle],
    selected_services: frozenset[ServiceKeyT],
    service: ServiceKeyT,
    service_name: str,
) -> ServiceHandle:
    if service not in selected_services:
        raise ServiceNotSelectedError(
            f'Service is not selected: {service_name}',
            service=service_name,
            reason_code='service_not_selected',
            remediation='Include the service in RuntimePlan.services',
        )
    client = clients.get(service)
    if client is None:
        raise ServiceNotInitializedError(
            f'Service did not produce a runtime client: {service_name}',
            service=service_name,
            reason_code='service_not_initialized',
            remediation='Check service configuration, enabled state, and factory output',
        )
    return client


def _require_concrete_client(
    handle: ServiceHandle,
    service: Service,
    expected_type: type[ClientT],
) -> ClientT:
    concrete = handle.unwrap() if isinstance(handle, ServiceClientWrapper) else handle
    if not isinstance(concrete, expected_type):
        raise ServiceClientTypeError(
            (
                f"Service client type mismatch for {service.value}: expected "
                f"{expected_type.__name__}, got {type(concrete).__name__}"
            ),
            service=service.value,
            reason_code="service_client_type_mismatch",
            remediation="Request the configured concrete client type",
        )
    return concrete
