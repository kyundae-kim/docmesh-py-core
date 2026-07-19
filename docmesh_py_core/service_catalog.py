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


SERVICE_CATALOG = MappingProxyType({
    Service.KEYCLOAK: ServiceDescriptor(
        Service.KEYCLOAK, SERVICE_CONFIG_TYPES[Service.KEYCLOAK], create_keycloak_client, True, 0,
        _environment_requirements(
            SERVICE_CONFIG_TYPES[Service.KEYCLOAK],
            required_when={'client_secret': 'KEYCLOAK_CLIENT_PUBLIC=false'},
            production_constraints={'verify_ssl': 'must be true in production'},
        ),
    ),
    Service.POSTGRES: ServiceDescriptor(
        Service.POSTGRES, SERVICE_CONFIG_TYPES[Service.POSTGRES], create_postgres_client, True, 1,
        _environment_requirements(SERVICE_CONFIG_TYPES[Service.POSTGRES]),
    ),
    Service.SQLITE: ServiceDescriptor(
        Service.SQLITE, SERVICE_CONFIG_TYPES[Service.SQLITE], create_sqlite_client, True, 2,
        _environment_requirements(SERVICE_CONFIG_TYPES[Service.SQLITE]),
    ),
    Service.MINIO: ServiceDescriptor(
        Service.MINIO, SERVICE_CONFIG_TYPES[Service.MINIO], create_minio_client, True, 3,
        _environment_requirements(
            SERVICE_CONFIG_TYPES[Service.MINIO],
            production_constraints={'secure': 'must be true in production'},
        ),
    ),
    Service.MILVUS: ServiceDescriptor(
        Service.MILVUS, SERVICE_CONFIG_TYPES[Service.MILVUS], create_milvus_client, True, 4,
        _environment_requirements(
            SERVICE_CONFIG_TYPES[Service.MILVUS],
            production_constraints={'secure': 'must be true in production'},
        ),
    ),
    Service.OLLAMA: ServiceDescriptor(
        Service.OLLAMA, SERVICE_CONFIG_TYPES[Service.OLLAMA], create_ollama_client, True, 5,
        _environment_requirements(SERVICE_CONFIG_TYPES[Service.OLLAMA]),
    ),
    Service.LANGFUSE: ServiceDescriptor(
        Service.LANGFUSE, SERVICE_CONFIG_TYPES[Service.LANGFUSE], create_langfuse_client, True, 6,
        _environment_requirements(
            SERVICE_CONFIG_TYPES[Service.LANGFUSE],
            required_when={
                'host': 'LANGFUSE_ENABLED=true',
                'public_key': 'LANGFUSE_ENABLED=true',
                'secret_key': 'LANGFUSE_ENABLED=true',
            },
        ),
    ),
    Service.NATS: ServiceDescriptor(
        Service.NATS, SERVICE_CONFIG_TYPES[Service.NATS], create_nats_client, False, 7,
        _environment_requirements(
            SERVICE_CONFIG_TYPES[Service.NATS],
            force_required=frozenset({'servers'}),
        ),
    ),
})
