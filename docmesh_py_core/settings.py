"""Compatibility re-exports for the canonical ``docmesh-config`` models."""

from typing import TypeVar as _TypeVar

from docmesh_config import (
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


SettingsT = _TypeVar("SettingsT", bound=DocmeshBaseSettings)


__all__ = [name for name in globals() if not name.startswith("_")]
