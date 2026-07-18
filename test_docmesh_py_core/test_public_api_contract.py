from __future__ import annotations

import importlib

import pytest

import docmesh_py_core
from docmesh_py_core.config import CommonConfig, ConfigError, ServiceConfigs, SqliteConfig
from docmesh_py_core.factories import (
    ServiceBundle,
    ServiceClientWrapper,
    ServiceRuntime,
)
from docmesh_py_core.runtime_plan import Service
from test_docmesh_py_core.conftest import build_settings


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


def test_compatibility_modules_remain_importable():
    config_module = importlib.import_module("docmesh_py_core.config")
    factories_module = importlib.import_module("docmesh_py_core.factories")

    assert config_module.CommonConfig is docmesh_py_core.CommonConfig
    assert factories_module.ServiceRuntime is docmesh_py_core.ServiceRuntime


def test_package_root_public_api_is_stable():
    assert set(docmesh_py_core.__all__) == EXPECTED_PUBLIC_API
    assert all(hasattr(docmesh_py_core, name) for name in EXPECTED_PUBLIC_API)


def test_service_configs_require_methods_preserve_typed_results_and_errors():
    sqlite = build_settings(SqliteConfig, {"SQLITE_PATH": ":memory:"})
    configs = ServiceConfigs(common=CommonConfig(), sqlite=sqlite)

    assert configs.require_sqlite() is sqlite

    with pytest.raises(ConfigError) as exc_info:
        configs.require_postgres()

    assert exc_info.value.issues[0].service == "postgres"
    assert exc_info.value.issues[0].error_type == "service_not_loaded"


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
