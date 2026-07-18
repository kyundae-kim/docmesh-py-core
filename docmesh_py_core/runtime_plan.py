from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .errors import InvalidRuntimePlanError, UnknownServiceError


class Service(StrEnum):
    """Canonical typed keys for services supported by DocMesh Py Core."""

    KEYCLOAK = "keycloak"
    POSTGRES = "postgres"
    SQLITE = "sqlite"
    MINIO = "minio"
    MILVUS = "milvus"
    OLLAMA = "ollama"
    LANGFUSE = "langfuse"
    NATS = "nats"

    def required(self) -> ServiceSelection:
        """Select this service and mark it as required for readiness."""
        return ServiceSelection(service=self, required=True)

    def optional(self) -> ServiceSelection:
        """Select this service without making readiness mandatory."""
        return ServiceSelection(service=self, required=False)

    @classmethod
    def parse(cls, value: Service | str) -> Service:
        """Normalize an enum or case-insensitive string into a service key."""
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).lower())
        except ValueError as exc:
            raise UnknownServiceError(
                f"Unsupported service requested: {value}",
                service=str(value).lower(),
                reason_code="unknown_service",
                remediation="Use a service listed by Service",
            ) from exc


@dataclass(frozen=True)
class ServiceSelection:
    """One service selection and its required-readiness policy."""

    service: Service
    required: bool = False


class StartupFailureMode(StrEnum):
    """Action taken after startup healthcheck attempts are exhausted."""

    FAIL = "fail"
    REPORT = "report"


@dataclass(frozen=True)
class HealthcheckPolicy:
    """Startup and timeout policy applied by asynchronous runtime assembly."""

    on_startup: bool = False
    parallel: bool = False
    timeout_seconds: float | None = None
    overall_timeout_seconds: float | None = None
    failure_mode: StartupFailureMode = StartupFailureMode.FAIL
    attempts: int = 1
    retry_delay_seconds: float = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, 'failure_mode', StartupFailureMode(self.failure_mode))
        for name, value in (
            ("timeout_seconds", self.timeout_seconds),
            ("overall_timeout_seconds", self.overall_timeout_seconds),
        ):
            if value is not None and value <= 0:
                raise InvalidRuntimePlanError(
                    f"{name} must be greater than zero",
                    reason_code="invalid_healthcheck_timeout",
                    remediation=f"Set {name} to a positive number or None",
                )
        if self.attempts < 1:
            raise InvalidRuntimePlanError(
                "attempts must be at least one",
                reason_code="invalid_healthcheck_attempts",
                remediation="Set attempts to one or more",
            )
        if self.retry_delay_seconds < 0:
            raise InvalidRuntimePlanError(
                "retry_delay_seconds cannot be negative",
                reason_code="invalid_healthcheck_retry_delay",
                remediation="Set retry_delay_seconds to zero or more",
            )


@dataclass(frozen=True)
class RuntimePlan:
    """Immutable declaration of service selection, alternatives, and health policy."""

    services: tuple[ServiceSelection | Service, ...]
    one_of: tuple[tuple[Service, ...], ...] = ()
    healthcheck: HealthcheckPolicy = HealthcheckPolicy()

    def __post_init__(self) -> None:
        if not self.services:
            raise InvalidRuntimePlanError(
                "Runtime plan must select at least one service",
                reason_code="empty_service_selection",
                remediation="Add at least one Service selection",
            )
        normalized = tuple(
            item if isinstance(item, ServiceSelection) else ServiceSelection(Service.parse(item))
            for item in self.services
        )
        keys = tuple(item.service for item in normalized)
        if len(set(keys)) != len(keys):
            raise InvalidRuntimePlanError(
                "Runtime plan contains a duplicate service selection",
                reason_code="duplicate_service_selection",
                remediation="Declare each service exactly once",
            )
        groups: list[tuple[Service, ...]] = []
        selected = frozenset(keys)
        for raw_group in self.one_of:
            if not raw_group:
                raise InvalidRuntimePlanError(
                    "Service alternative group cannot be empty",
                    reason_code="empty_service_alternative",
                    remediation="Add at least one selected service to the group",
                )
            group = tuple(Service.parse(service) for service in raw_group)
            missing = frozenset(group).difference(selected)
            if missing:
                names = ", ".join(sorted(service.value for service in missing))
                raise InvalidRuntimePlanError(
                    f"Alternative services are not selected: {names}",
                    reason_code="alternative_service_not_selected",
                    remediation="Add every alternative to RuntimePlan.services",
                )
            groups.append(group)
        object.__setattr__(self, "services", normalized)
        object.__setattr__(self, "one_of", tuple(groups))

    @property
    def selected_services(self) -> frozenset[Service]:
        """Return every service selected for configuration and assembly."""
        return frozenset(item.service for item in self.services if isinstance(item, ServiceSelection))

    @property
    def required_services(self) -> frozenset[Service]:
        """Return selected services whose readiness is mandatory."""
        return frozenset(
            item.service
            for item in self.services
            if isinstance(item, ServiceSelection) and item.required
        )

    @property
    def alternative_groups(self) -> tuple[frozenset[Service], ...]:
        """Return normalized one-of policy groups for introspection."""
        return tuple(frozenset(group) for group in self.one_of)
