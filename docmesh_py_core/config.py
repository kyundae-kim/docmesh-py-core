"""Compatibility facade for configuration models, loading, and diagnosis APIs."""

from .config_diagnostics import (
    diagnose_services,
    require_minio_bucket,
    validate_service_requirements,
)
from .config_errors import (
    ConfigError,
    ConfigIssue,
    EnvironmentDiagnosis,
    ServiceConfigurationDiagnosis,
)
from .config_loading import (
    ServiceConfigs,
    load_available_service_configs,
    load_service_configs,
    validate_runtime_security,
)
from .settings import (
    CommonConfig,
    DocmeshBaseSettings,
    KeycloakConfig,
    KeycloakDiscoveryConfig,
    LangfuseConfig,
    MilvusConfig,
    MinioConfig,
    NatsConfig,
    OllamaConfig,
    PostgresConfig,
    SERVICE_CONFIG_TYPES,
    SUPPORTED_SERVICES,
    SqliteConfig,
)


__all__ = [
    "CommonConfig",
    "ConfigError",
    "ConfigIssue",
    "DocmeshBaseSettings",
    "EnvironmentDiagnosis",
    "KeycloakConfig",
    "KeycloakDiscoveryConfig",
    "LangfuseConfig",
    "MilvusConfig",
    "MinioConfig",
    "NatsConfig",
    "OllamaConfig",
    "PostgresConfig",
    "SERVICE_CONFIG_TYPES",
    "SUPPORTED_SERVICES",
    "ServiceConfigs",
    "ServiceConfigurationDiagnosis",
    "SqliteConfig",
    "diagnose_services",
    "load_available_service_configs",
    "load_service_configs",
    "require_minio_bucket",
    "validate_runtime_security",
    "validate_service_requirements",
]