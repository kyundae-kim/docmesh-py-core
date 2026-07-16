from __future__ import annotations
import asyncio
from collections.abc import Awaitable, Callable, Mapping, Set
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
import inspect
import time
from .security import mask_sensitive_value
from .function_logging import log_function_boundary
from .errors import StartupCheckError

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

class HealthCheckError(StartupCheckError, RuntimeError):

    @log_function_boundary()
    def __init__(self, status: ServiceHealthStatus, *, result: HealthCheckResult | None = None):
        self.result = result
        self.failures = tuple(
            item for item in (result.services if result is not None else [status])
            if item.required and not item.ok
        )
        failed_services = ', '.join(item.service for item in self.failures)
        super().__init__(
            f'Required service health check failed for {failed_services}: {status.error}',
            service=status.service,
            reason_code='required_healthcheck_failed',
            remediation=f'Check the {status.service} service before retrying startup',
        )
        self.status = status
        self.service = status.service
        self.error = status.error or 'unknown error'
CheckFn = Callable[[], object]
AsyncCheckFn = Callable[[], object | Awaitable[object]]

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
    completed: list[tuple[ServiceHealthStatus, Exception | None]] = []
    if not parallel:
        for service_name, check in service_checks.items():
            completed.append(_run_service_check(
                service_name, check, required=service_name in required_services, timer=timer,
            ))
    elif service_checks:
        futures: list[Future[tuple[ServiceHealthStatus, Exception | None]]] = []
        with ThreadPoolExecutor(max_workers=len(service_checks)) as executor:
            for service_name, check in service_checks.items():
                futures.append(executor.submit(
                    _run_service_check, service_name, check,
                    required=service_name in required_services, timer=timer,
                ))
        completed = [future.result() for future in futures]
    statuses = [status for status, _ in completed]
    result = HealthCheckResult(ok=all(status.ok for status in statuses), services=statuses)
    failed_required = [status for status in statuses if status.required and not status.ok]
    if failed_required:
        first_status = failed_required[0]
        first_cause = next((exc for status, exc in completed if status is first_status), None)
        if first_cause is not None:
            raise HealthCheckError(first_status, result=result) from first_cause
        raise HealthCheckError(first_status, result=result)
    return result


@log_function_boundary()
async def async_check_all_services(
    service_checks: Mapping[str, AsyncCheckFn],
    *,
    required_services: Set[str] | None = None,
    timer: Callable[[], float] = time.perf_counter,
    parallel: bool = False,
    timeout_seconds: float | None = None,
    overall_timeout_seconds: float | None = None,
) -> HealthCheckResult:
    required = required_services or set()

    async def run_all() -> HealthCheckResult:
        if parallel:
            completed = await asyncio.gather(*(
                _run_async_service_check(
                    name, check, required=name in required,
                    timer=timer, timeout_seconds=timeout_seconds,
                )
                for name, check in service_checks.items()
            ))
        else:
            completed = []
            for name, check in service_checks.items():
                completed.append(await _run_async_service_check(
                    name, check, required=name in required,
                    timer=timer, timeout_seconds=timeout_seconds,
                ))
        statuses = [status for status, _ in completed]
        result = HealthCheckResult(ok=all(status.ok for status in statuses), services=statuses)
        failed_required = [status for status in statuses if status.required and not status.ok]
        if failed_required:
            first_status = failed_required[0]
            first_cause = next((exc for status, exc in completed if status is first_status), None)
            if first_cause is not None:
                raise HealthCheckError(first_status, result=result) from first_cause
            raise HealthCheckError(first_status, result=result)
        return result

    if overall_timeout_seconds is None:
        return await run_all()
    return await asyncio.wait_for(run_all(), timeout=overall_timeout_seconds)


@log_function_boundary()
async def _run_async_service_check(
    service_name: str,
    check: AsyncCheckFn,
    *,
    required: bool,
    timer: Callable[[], float],
    timeout_seconds: float | None,
) -> tuple[ServiceHealthStatus, Exception | None]:
    start = timer()

    async def invoke() -> None:
        if inspect.iscoroutinefunction(check):
            await check()
            return
        result = await asyncio.to_thread(check)
        if inspect.isawaitable(result):
            await result

    try:
        if timeout_seconds is None:
            await invoke()
        else:
            await asyncio.wait_for(invoke(), timeout=timeout_seconds)
    except Exception as exc:
        latency_ms = int(round((timer() - start) * 1000))
        return ServiceHealthStatus(
            service=service_name, ok=False, latency_ms=latency_ms, required=required,
            error=mask_sensitive_value(str(exc)), error_type=_error_type(exc),
        ), exc
    latency_ms = int(round((timer() - start) * 1000))
    return ServiceHealthStatus(
        service=service_name, ok=True, latency_ms=latency_ms, required=required,
    ), None


@log_function_boundary()
def _error_type(exc: Exception) -> str:
    name = exc.__class__.__name__
    characters: list[str] = []
    for index, char in enumerate(name):
        if char.isupper() and index > 0:
            characters.append('_')
        characters.append(char.lower())
    return ''.join(characters) or 'error'
