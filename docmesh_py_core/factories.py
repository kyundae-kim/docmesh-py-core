"""Compatibility facade for service clients, factories, catalog, and assembly."""

from .service_assembly import assemble_service_runtime, assemble_services
from .service_catalog import (
    SERVICE_CATALOG,
    EnvironmentRequirement,
    ServiceDescriptor,
)
from .service_clients import (
    MilvusRuntimeDefaults,
    MinioRuntimeDefaults,
    NatsConnectionBuilder,
    OllamaRuntimeDefaults,
    ServiceClientError,
    ServiceClientProtocol,
    ServiceClientWrapper,
    ServiceClientWrapperError,
    ServiceContainerProtocol,
    ServiceHandle,
)
from .service_containers import (
    ServiceBundle,
    ServiceCloseError,
    ServiceCloseFailure,
    ServiceRuntime,
    async_close_service_clients,
    close_service_clients,
)
from .service_factories import (
    create_keycloak_client,
    create_langfuse_client,
    create_milvus_client,
    create_minio_client,
    create_nats_client,
    create_ollama_client,
    create_postgres_client,
    create_sqlite_client,
)


__all__ = [
    "SERVICE_CATALOG",
    "EnvironmentRequirement",
    "MilvusRuntimeDefaults",
    "MinioRuntimeDefaults",
    "NatsConnectionBuilder",
    "OllamaRuntimeDefaults",
    "ServiceBundle",
    "ServiceClientError",
    "ServiceClientProtocol",
    "ServiceClientWrapper",
    "ServiceClientWrapperError",
    "ServiceCloseError",
    "ServiceCloseFailure",
    "ServiceContainerProtocol",
    "ServiceDescriptor",
    "ServiceHandle",
    "ServiceRuntime",
    "assemble_service_runtime",
    "assemble_services",
    "async_close_service_clients",
    "close_service_clients",
    "create_keycloak_client",
    "create_langfuse_client",
    "create_milvus_client",
    "create_minio_client",
    "create_nats_client",
    "create_ollama_client",
    "create_postgres_client",
    "create_sqlite_client",
]