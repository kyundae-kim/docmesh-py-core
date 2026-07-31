"""Compatibility facade for service clients, factories, catalog, and assembly."""

from .service_assembly import (
    assemble_service_runtime,
    assemble_services,
    create_empty_service_runtime,
    service_lifespan,
)
from .service_catalog import (
    SERVICE_CATALOG,
    EnvironmentRequirement,
    ServiceDescriptor,
    generate_configuration_reference,
    generate_environment_template,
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
    RuntimeHealthDescriptor,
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


__all__ = [name for name in globals() if not name.startswith("_")]
