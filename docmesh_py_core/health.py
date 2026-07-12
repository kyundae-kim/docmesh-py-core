from __future__ import annotations
from collections.abc import Callable, Mapping, Set
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
import time
from .security import mask_sensitive_value
from .function_logging import log_function_boundary

@dataclass(frozen=True)
class ServiceHealthStatus:
    service: str
    ok: bool
    latency_ms: int
    required: bool = False
    error: str | None = None
    error_type: str | None = None

    @log_function_boundary()
    def to_dict(self) -> dict[str, str | bool | int | None]:
        return {'service': self.service, 'ok': self.ok, 'latency_ms': self.latency_ms, 'required': self.required, 'error': self.error, 'error_type': self.error_type}

@dataclass(frozen=True)
class HealthCheckResult:
    ok: bool
    services: list[ServiceHealthStatus]

    @log_function_boundary()
    def to_dict(self) -> dict[str, object]:
        return {'ok': self.ok, 'services': [status.to_dict() for status in self.services]}

class HealthCheckError(RuntimeError):

    @log_function_boundary()
    def __init__(self, status: ServiceHealthStatus):
        super().__init__(f'Required service health check failed for {status.service}: {status.error}')
        self.status = status
        self.service = status.service
        self.error = status.error or 'unknown error'
CheckFn = Callable[[], object]

@log_function_boundary()
def _run_service_check(service_name: str, check: CheckFn, *, required: bool, timer: Callable[[], float]) -> tuple[ServiceHealthStatus, Exception | None]:
    start = timer()
    try:
        check()
    except Exception as exc:
        latency_ms = int(round((timer() - start) * 1000))
        error = mask_sensitive_value(str(exc))
        return (ServiceHealthStatus(service=service_name, ok=False, latency_ms=latency_ms, required=required, error=error, error_type=_error_type(exc)), exc)
    latency_ms = int(round((timer() - start) * 1000))
    return (ServiceHealthStatus(service=service_name, ok=True, latency_ms=latency_ms, required=required), None)

@log_function_boundary()
def check_all_services(service_checks: Mapping[str, CheckFn], *, required_services: Set[str] | None=None, timer: Callable[[], float]=time.perf_counter, parallel: bool=False) -> HealthCheckResult:
    required_services = required_services or set()
    if not parallel:
        statuses: list[ServiceHealthStatus] = []
        for service_name, check in service_checks.items():
            status, exc = _run_service_check(service_name, check, required=service_name in required_services, timer=timer)
            statuses.append(status)
            if exc is not None and service_name in required_services:
                raise HealthCheckError(status) from exc
        return HealthCheckResult(ok=all((status.ok for status in statuses)), services=statuses)
    if not service_checks:
        return HealthCheckResult(ok=True, services=[])
    futures: list[tuple[str, Future[tuple[ServiceHealthStatus, Exception | None]]]] = []
    with ThreadPoolExecutor(max_workers=len(service_checks)) as executor:
        for service_name, check in service_checks.items():
            futures.append((service_name, executor.submit(_run_service_check, service_name, check, required=service_name in required_services, timer=timer)))
    statuses: list[ServiceHealthStatus] = []
    failure_causes: dict[str, Exception] = {}
    for service_name, future in futures:
        status, exc = future.result()
        statuses.append(status)
        if exc is not None:
            failure_causes[service_name] = exc
    for status in statuses:
        if not status.ok and status.service in required_services:
            raise HealthCheckError(status) from failure_causes.get(status.service)
    return HealthCheckResult(ok=all((status.ok for status in statuses)), services=statuses)


@log_function_boundary()
def _error_type(exc: Exception) -> str:
    name = exc.__class__.__name__
    characters: list[str] = []
    for index, char in enumerate(name):
        if char.isupper() and index > 0:
            characters.append('_')
        characters.append(char.lower())
    return ''.join(characters) or 'error'
