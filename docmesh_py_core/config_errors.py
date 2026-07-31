"""Compatibility re-exports for canonical ``docmesh-config`` errors."""

from docmesh_config import (
    ConfigError,
    ConfigIssue,
    EnvironmentDiagnosis,
    ServiceConfigurationDiagnosis,
)


__all__ = [name for name in globals() if not name.startswith("_")]
