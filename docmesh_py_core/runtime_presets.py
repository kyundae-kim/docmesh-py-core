from __future__ import annotations

from collections.abc import Iterable

from .runtime_plan import (
    HealthcheckPolicy,
    RuntimePlan,
    Service,
    ServiceSelection,
    StartupFailureMode,
)


def minimal_runtime_plan() -> RuntimePlan:
    """Return the smallest local runtime preset backed by required SQLite."""
    return RuntimePlan(services=(Service.SQLITE.required(),))


def production_runtime_plan(services: Iterable[Service | str]) -> RuntimePlan:
    """Require declared production services with strict retried startup checks."""
    selections = tuple(Service.parse(service).required() for service in services)
    return RuntimePlan(
        services=selections,
        healthcheck=HealthcheckPolicy(
            on_startup=True,
            parallel=True,
            timeout_seconds=10,
            overall_timeout_seconds=30,
            failure_mode=StartupFailureMode.FAIL,
            attempts=3,
            retry_delay_seconds=1,
        ),
    )


def authenticated_runtime_plan(
    services: Iterable[ServiceSelection | Service | str] = (),
    *,
    healthcheck: HealthcheckPolicy | None = None,
) -> RuntimePlan:
    """Add required Keycloak to an application-specific service selection."""
    selections: list[ServiceSelection | Service] = [Service.KEYCLOAK.required()]
    for item in services:
        service = item.service if isinstance(item, ServiceSelection) else Service.parse(item)
        if service is Service.KEYCLOAK:
            continue
        selections.append(item if isinstance(item, ServiceSelection) else service)
    return RuntimePlan(
        services=tuple(selections),
        healthcheck=healthcheck or HealthcheckPolicy(),
    )
