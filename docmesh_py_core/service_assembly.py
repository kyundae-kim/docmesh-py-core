from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Any, TypeVar


from .config import (
    ConfigError, ConfigIssue, load_available_service_configs, validate_service_requirements,
)
from .function_logging import log_function_boundary
from .health import HealthCheckError
from .runtime_plan import HealthcheckPolicy, RuntimePlan, Service, StartupFailureMode
from .service_catalog import SERVICE_CATALOG, ServiceDescriptor
from .service_clients import HealthCheck, ServiceClientWrapper
from .service_containers import (
    ServiceBundle, ServiceCloseError, ServiceRuntime, async_close_service_clients,
    close_service_clients,
)
from .service_factories import create_postgres_client, create_sqlite_client


ValueT = TypeVar("ValueT")


def _normalize_service_mapping(
    values: Mapping[Service | str, ValueT] | None,
) -> dict[Service, ValueT]:
    """Normalize service-keyed extension hooks at the public API boundary."""
    return {
        Service.parse(service): value
        for service, value in (values or {}).items()
    }


def _create_service_client(
    service: Service,
    descriptor: ServiceDescriptor[Any],
    config: Any,
    *,
    engine_options: Mapping[str, Mapping[str, Any]],
    factory_overrides: Mapping[Service, Callable[[Any], Any]],
) -> Any:
    """Create one selected client through the shared assembly path."""
    if service in factory_overrides:
        return factory_overrides[service](config)
    if service == Service.POSTGRES:
        return create_postgres_client(
            config,
            engine_options=engine_options.get(Service.POSTGRES.value),
        )
    if service == Service.SQLITE:
        return create_sqlite_client(
            config,
            engine_options=engine_options.get(Service.SQLITE.value),
        )
    return descriptor.factory(config)


@log_function_boundary()
async def assemble_service_runtime(
    *,
    plan: RuntimePlan,
    engine_options: Mapping[str, Mapping[str, Any]] | None = None,
    factory_overrides: Mapping[Service | str, Callable[[Any], Any]] | None = None,
) -> ServiceRuntime:
    """Assemble selected clients according to a typed runtime plan."""
    service_names = {service.value for service in plan.selected_services}
    required_names = {service.value for service in plan.required_services}
    alternative_names = tuple(
        {service.value for service in group}
        for group in plan.alternative_groups
    )
    configs = load_available_service_configs(services=service_names)
    selected_names = validate_service_requirements(
        configs,
        required=required_names,
        one_of=alternative_names,
    )
    selected_services = frozenset(Service.parse(service) for service in selected_names)
    options = engine_options or {}
    overrides = _normalize_service_mapping(factory_overrides)
    clients: dict[Service, Any] = {}
    try:
        for service, descriptor in SERVICE_CATALOG.items():
            if service not in selected_services:
                continue
            config = getattr(configs, service.value)
            client = _create_service_client(
                service,
                descriptor,
                config,
                engine_options=options,
                factory_overrides=overrides,
            )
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
        required_services=plan.required_services,
    )
    if plan.healthcheck.on_startup:
        try:
            await _run_startup_healthcheck(runtime, plan.healthcheck)
        except BaseException:
            await runtime.close()
            raise
    return runtime


async def _run_startup_healthcheck(
    runtime: ServiceRuntime,
    policy: HealthcheckPolicy,
) -> None:
    """Apply retry and exhausted-failure behavior to startup healthchecks."""
    for attempt in range(policy.attempts):
        try:
            runtime.startup_healthcheck_result = await runtime.check(
                parallel=policy.parallel,
                timeout_seconds=policy.timeout_seconds,
                overall_timeout_seconds=policy.overall_timeout_seconds,
            )
            return
        except HealthCheckError as exc:
            runtime.startup_healthcheck_result = exc.result
            if attempt + 1 < policy.attempts:
                if policy.retry_delay_seconds:
                    await asyncio.sleep(policy.retry_delay_seconds)
                continue
            if policy.failure_mode == StartupFailureMode.REPORT:
                return
            raise


@log_function_boundary()
def assemble_services(
    *,
    services: set[str] | None = None,
    required: set[str] | None = None,
    one_of: tuple[set[str], ...] = (),
    engine_options: Mapping[str, Mapping[str, Any]] | None = None,
    factory_overrides: Mapping[Service | str, Callable[[Any], ServiceClientWrapper[Any] | None]] | None = None,
    healthcheck_overrides: Mapping[Service | str, HealthCheck] | None = None,
    lifecycle_hook: Callable[[str, ServiceClientWrapper[Any]], None] | None = None,
    check_on_startup: bool = False,
    parallel_healthchecks: bool = False,
) -> ServiceBundle:
    """Assemble synchronous services and own their health and shutdown lifecycle."""
    configs = load_available_service_configs(services=services)
    selected_names = validate_service_requirements(configs, required=required, one_of=one_of)
    selected_services = frozenset(Service.parse(service) for service in selected_names)
    unsupported = [
        descriptor for service, descriptor in SERVICE_CATALOG.items()
        if service in selected_services and not descriptor.supports_sync_runtime
    ]
    if unsupported:
        descriptor = unsupported[0]
        issue = ConfigIssue(
            service=descriptor.service.value,
            env_key=None,
            reason=f'{descriptor.service.value} uses an async lifecycle and cannot be assembled in the synchronous ServiceBundle',
            error_type='unsupported_sync_assembly',
            remediation='Use assemble_service_runtime() for async lifecycle services',
        )
        raise ConfigError(issue.reason, issues=(issue,))
    options = engine_options or {}
    overrides = _normalize_service_mapping(factory_overrides)
    healthchecks = _normalize_service_mapping(healthcheck_overrides)
    clients: dict[str, ServiceClientWrapper[Any]] = {}
    try:
        for service, descriptor in SERVICE_CATALOG.items():
            service_name = service.value
            if service not in selected_services:
                continue
            config = getattr(configs, service_name)
            client: ServiceClientWrapper[Any] | None = _create_service_client(
                service,
                descriptor,
                config,
                engine_options=options,
                factory_overrides=overrides,
            )
            if client is not None:
                if service in healthchecks:
                    client.healthcheck = healthchecks[service]
                clients[service_name] = client
                if lifecycle_hook is not None:
                    lifecycle_hook(service_name, client)
    except Exception as exc:
        try:
            close_service_clients(clients.values())
        except ServiceCloseError as close_exc:
            exc.add_note(str(close_exc))
        raise
    bundle = ServiceBundle(
        configs=configs,
        clients=clients,
        selected_services=frozenset(service.value for service in selected_services),
        required_services=frozenset(
            Service.parse(service).value for service in (required or set())
        ),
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
