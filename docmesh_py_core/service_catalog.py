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
    """Safe metadata describing one required environment variable."""

    key: str
    secret: bool = False
    required_when: str | None = None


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
        return self.environment


SERVICE_CATALOG = MappingProxyType({
    Service.KEYCLOAK: ServiceDescriptor(Service.KEYCLOAK, SERVICE_CONFIG_TYPES[Service.KEYCLOAK], create_keycloak_client, True, 0, (
        EnvironmentRequirement('KEYCLOAK_URL'), EnvironmentRequirement('KEYCLOAK_REALM'),
        EnvironmentRequirement('KEYCLOAK_CLIENT_ID'),
        EnvironmentRequirement('KEYCLOAK_CLIENT_SECRET', secret=True, required_when='KEYCLOAK_CLIENT_PUBLIC=false'),
    )),
    Service.POSTGRES: ServiceDescriptor(Service.POSTGRES, SERVICE_CONFIG_TYPES[Service.POSTGRES], create_postgres_client, True, 1, (
        EnvironmentRequirement('POSTGRES_HOST', required_when='POSTGRES_DSN is not used'),
        EnvironmentRequirement('POSTGRES_DB', required_when='POSTGRES_DSN is not used'),
        EnvironmentRequirement('POSTGRES_USER', required_when='POSTGRES_DSN is not used'),
        EnvironmentRequirement('POSTGRES_PASSWORD', secret=True, required_when='POSTGRES_DSN is not used'),
        EnvironmentRequirement('POSTGRES_DSN', secret=True, required_when='deprecated compatibility path only'),
    )),
    Service.SQLITE: ServiceDescriptor(Service.SQLITE, SERVICE_CONFIG_TYPES[Service.SQLITE], create_sqlite_client, True, 2, (
        EnvironmentRequirement('SQLITE_PATH'),
    )),
    Service.MINIO: ServiceDescriptor(Service.MINIO, SERVICE_CONFIG_TYPES[Service.MINIO], create_minio_client, True, 3, (
        EnvironmentRequirement('MINIO_ENDPOINT'), EnvironmentRequirement('MINIO_ACCESS_KEY', secret=True),
        EnvironmentRequirement('MINIO_SECRET_KEY', secret=True),
    )),
    Service.MILVUS: ServiceDescriptor(Service.MILVUS, SERVICE_CONFIG_TYPES[Service.MILVUS], create_milvus_client, True, 4, (
        EnvironmentRequirement('MILVUS_URI'),
    )),
    Service.OLLAMA: ServiceDescriptor(Service.OLLAMA, SERVICE_CONFIG_TYPES[Service.OLLAMA], create_ollama_client, True, 5, (
        EnvironmentRequirement('OLLAMA_HOST'),
    )),
    Service.LANGFUSE: ServiceDescriptor(Service.LANGFUSE, SERVICE_CONFIG_TYPES[Service.LANGFUSE], create_langfuse_client, True, 6, (
        EnvironmentRequirement('LANGFUSE_HOST', required_when='LANGFUSE_ENABLED=true'),
        EnvironmentRequirement('LANGFUSE_PUBLIC_KEY', secret=True, required_when='LANGFUSE_ENABLED=true'),
        EnvironmentRequirement('LANGFUSE_SECRET_KEY', secret=True, required_when='LANGFUSE_ENABLED=true'),
    )),
    Service.NATS: ServiceDescriptor(Service.NATS, SERVICE_CONFIG_TYPES[Service.NATS], create_nats_client, False, 7, (
        EnvironmentRequirement('NATS_SERVERS'),
    )),
})
