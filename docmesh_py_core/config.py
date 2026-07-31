"""Compatibility facade for the canonical ``docmesh-config`` API."""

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


__all__ = [name for name in globals() if not name.startswith("_")]
