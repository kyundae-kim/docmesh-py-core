from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Generic, TypeVar
from collections.abc import Callable

from .runtime_plan import Service
from .service_factories import (
    create_keycloak_client, create_langfuse_client, create_milvus_client,
    create_minio_client, create_nats_client, create_ollama_client,
    create_postgres_client, create_sqlite_client,
)
from .settings import SERVICE_CONFIG_TYPES


ClientT = TypeVar("ClientT")


@dataclass(frozen=True)
class EnvironmentRequirement:
    """Secret-safe metadata describing one service environment variable."""

    key: str
    secret: bool = False
    required_when: str | None = None
    required: bool = True
    default: object | None = None
    production_constraint: str | None = None


@dataclass(frozen=True)
class ServiceDescriptor(Generic[ClientT]):
    """Immutable metadata joining a service key, config type, and client factory."""

    service: Service
    config_type: type[Any]
    factory: Callable[[Any], ClientT]
    supports_sync_runtime: bool
    order: int
    environment: tuple[EnvironmentRequirement, ...]

    def required_environment(self) -> tuple[EnvironmentRequirement, ...]:
        """Return required keys without reading or exposing environment values."""
        return tuple(item for item in self.environment if item.required or item.required_when)

    def environment_variables(self) -> tuple[EnvironmentRequirement, ...]:
        """Return required, optional, defaulted, and constrained variable metadata."""
        return self.environment


def _environment_requirements(
    config_type: type[Any],
    *,
    required_when: MappingProxyType[str, str] | dict[str, str] | None = None,
    production_constraints: MappingProxyType[str, str] | dict[str, str] | None = None,
    force_required: frozenset[str] = frozenset(),
) -> tuple[EnvironmentRequirement, ...]:
    """Derive catalog metadata from the canonical Pydantic settings model."""
    conditions = required_when or {}
    constraints = production_constraints or {}
    requirements: list[EnvironmentRequirement] = []
    for field_name, field_info in config_type.model_fields.items():
        required = field_info.is_required() or field_name in force_required
        default = None if required else field_info.get_default(call_default_factory=True)
        upper_name = field_name.upper()
        requirements.append(EnvironmentRequirement(
            key=config_type.env_key(field_name),
            secret=(not field_info.repr) or any(
                marker in upper_name
                for marker in ('PASSWORD', 'SECRET', 'TOKEN', 'ACCESS_KEY')
            ),
            required_when=conditions.get(field_name),
            required=required,
            default=default,
            production_constraint=constraints.get(field_name),
        ))
    return tuple(requirements)


_SERVICE_FACTORIES: dict[Service, Callable[[Any], Any]] = {
    Service.KEYCLOAK: create_keycloak_client,
    Service.POSTGRES: create_postgres_client,
    Service.SQLITE: create_sqlite_client,
    Service.MINIO: create_minio_client,
    Service.MILVUS: create_milvus_client,
    Service.OLLAMA: create_ollama_client,
    Service.LANGFUSE: create_langfuse_client,
    Service.NATS: create_nats_client,
}
_REQUIRED_WHEN = {
    Service.KEYCLOAK: {'client_secret': 'KEYCLOAK_CLIENT_PUBLIC=false'},
    Service.LANGFUSE: {
        'host': 'LANGFUSE_ENABLED=true',
        'public_key': 'LANGFUSE_ENABLED=true',
        'secret_key': 'LANGFUSE_ENABLED=true',
    },
}
_PRODUCTION_CONSTRAINTS = {
    Service.KEYCLOAK: {'verify_ssl': 'must be true in production'},
    Service.MINIO: {
        'secure': 'must be true in production',
        'cert_check': 'must be true in production',
    },
    Service.MILVUS: {'secure': 'must be true in production'},
    Service.OLLAMA: {'verify_ssl': 'must be true in production'},
}


SERVICE_CATALOG = MappingProxyType({
    service: ServiceDescriptor(
        service=service,
        config_type=config_type,
        factory=_SERVICE_FACTORIES[service],
        supports_sync_runtime=service is not Service.NATS,
        order=order,
        environment=_environment_requirements(
            config_type,
            required_when=_REQUIRED_WHEN.get(service),
            production_constraints=_PRODUCTION_CONSTRAINTS.get(service),
            force_required=(frozenset({'servers'}) if service is Service.NATS else frozenset()),
        ),
    )
    for order, (service, config_type) in enumerate(SERVICE_CONFIG_TYPES.items())
})


def generate_environment_template() -> str:
    """Render a deterministic environment template from ``SERVICE_CATALOG``."""
    lines: list[str] = []
    for descriptor in SERVICE_CATALOG.values():
        lines.append(f"# {descriptor.service.value}")
        for requirement in descriptor.environment_variables():
            lines.append(
                f"{requirement.key}={_visible_environment_default(requirement)}"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def generate_configuration_reference() -> str:
    """Render deterministic, secret-safe configuration reference Markdown."""
    lines = [
        "| Service | Environment variable | Required | Secret | Default | Constraint |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for descriptor in SERVICE_CATALOG.values():
        for requirement in descriptor.environment_variables():
            required = (
                requirement.required_when
                if requirement.required_when is not None
                else ("yes" if requirement.required else "no")
            )
            lines.append(
                "| "
                f"{descriptor.service.value} | `{requirement.key}` | {required} | "
                f"secret: {'yes' if requirement.secret else 'no'} | "
                f"{_visible_environment_default(requirement)} | "
                f"{requirement.production_constraint or ''} |"
            )
    return "\n".join(lines) + "\n"


def _visible_environment_default(requirement: EnvironmentRequirement) -> str:
    if requirement.secret or requirement.default is None:
        return ""
    return _format_environment_default(requirement.default)


def _format_environment_default(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return ",".join(str(item) for item in value)
    return str(value)
