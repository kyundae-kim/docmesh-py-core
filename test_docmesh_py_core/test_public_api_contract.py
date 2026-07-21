from __future__ import annotations

import importlib

import pytest

import docmesh_py_core
from docmesh_py_core.config import CommonConfig, ServiceConfigs
from docmesh_py_core.factories import (
    ServiceBundle,
    ServiceClientWrapper,
    ServiceRuntime,
)
from docmesh_py_core.runtime_plan import Service


pytestmark = [pytest.mark.unit]


EXPECTED_PUBLIC_API = {
    "AccessTokenResult",
    "AuthenticatedUser",
    "CommonConfig",
    "ConfigError",
    "ConfigIssue",
    "ConfigurationError",
    "DocMeshError",
    "EnvironmentDiagnosis",
    "EnvironmentRequirement",
    "HealthCheckError",
    "HealthCheckResult",
    "HealthcheckPolicy",
    "InvalidRuntimePlanError",
    "KeycloakAuthService",
    "KeycloakConfig",
    "KeycloakDiscoveryConfig",
    "KeycloakProvisioner",
    "KeycloakTokenAuthenticationError",
    "KeycloakTokenConfigurationError",
    "KeycloakTokenError",
    "KeycloakTokenTemporaryError",
    "LangfuseConfig",
    "MilvusConfig",
    "MilvusRuntimeDefaults",
    "MinioConfig",
    "MinioRuntimeDefaults",
    "NatsConfig",
    "NatsConnectionBuilder",
    "OllamaConfig",
    "OllamaRuntimeDefaults",
    "PostgresConfig",
    "ProvisioningResult",
    "RuntimePlan",
    "SERVICE_CATALOG",
    "Service",
    "ServiceBundle",
    "ServiceClientError",
    "ServiceClientProtocol",
    "ServiceClientWrapper",
    "ServiceClientWrapperError",
    "ServiceCloseError",
    "ServiceCloseFailure",
    "ServiceConfigs",
    "ServiceConfigurationDiagnosis",
    "ServiceContainerProtocol",
    "ServiceDescriptor",
    "ServiceHandle",
    "ServiceHealthStatus",
    "ServiceLookupError",
    "ServiceNotInitializedError",
    "ServiceNotSelectedError",
    "ServiceRuntime",
    "ServiceSelection",
    "ServiceUnavailableError",
    "ShutdownError",
    "SqliteConfig",
    "StartupCheckError",
    "TokenValidationError",
    "UnknownServiceError",
    "assemble_service_runtime",
    "assemble_services",
    "async_check_all_services",
    "async_close_service_clients",
    "build_service_log_event",
    "check_all_services",
    "close_service_clients",
    "configure_logging",
    "create_keycloak_client",
    "create_langfuse_client",
    "create_milvus_client",
    "create_minio_client",
    "create_nats_client",
    "create_ollama_client",
    "create_postgres_client",
    "create_sqlite_client",
    "diagnose_services",
    "load_available_service_configs",
    "load_service_configs",
    "mask_sensitive_value",
    "require_minio_bucket",
    "retry_call",
    "validate_runtime_security",
    "validate_service_requirements",
}


@pytest.mark.parametrize(
    ("facade_name", "canonical_name", "symbols"),
    (
        (
            "docmesh_py_core.config",
            "docmesh_py_core.config_loading",
            ("ServiceConfigs", "load_available_service_configs", "load_service_configs"),
        ),
        (
            "docmesh_py_core.config",
            "docmesh_py_core.config_diagnostics",
            ("diagnose_services", "require_minio_bucket", "validate_service_requirements"),
        ),
        (
            "docmesh_py_core.config",
            "docmesh_py_core.config_errors",
            ("ConfigError", "ConfigIssue"),
        ),
        (
            "docmesh_py_core.factories",
            "docmesh_py_core.service_clients",
            (
                "NatsConnectionBuilder",
                "ServiceClientProtocol",
                "ServiceClientWrapper",
                "ServiceClientWrapperError",
            ),
        ),
        (
            "docmesh_py_core.factories",
            "docmesh_py_core.service_containers",
            ("ServiceBundle", "ServiceCloseError", "ServiceRuntime", "close_service_clients"),
        ),
        (
            "docmesh_py_core.factories",
            "docmesh_py_core.service_assembly",
            ("assemble_service_runtime", "assemble_services"),
        ),
    ),
)
def test_compatibility_modules_reexport_canonical_objects(
    facade_name: str,
    canonical_name: str,
    symbols: tuple[str, ...],
):
    facade = importlib.import_module(facade_name)
    canonical = importlib.import_module(canonical_name)

    assert all(getattr(facade, symbol) is getattr(canonical, symbol) for symbol in symbols)


def test_sync_and_async_containers_preserve_public_service_key_types():
    configs = ServiceConfigs(common=CommonConfig())
    wrapped = ServiceClientWrapper(
        client=object(),
        healthcheck=lambda: True,
        service_name="sqlite",
    )

    bundle = ServiceBundle(
        configs=configs,
        clients={"sqlite": wrapped},
        selected_services=frozenset({"sqlite"}),
    )
    runtime = ServiceRuntime(
        configs=configs,
        clients={Service.SQLITE: wrapped},
        selected_services=frozenset({Service.SQLITE}),
    )

    assert bundle.selected_services == frozenset({"sqlite"})
    assert set(bundle.clients) == {"sqlite"}
    assert runtime.selected_services == frozenset({Service.SQLITE})
    assert set(runtime.clients) == {Service.SQLITE}
