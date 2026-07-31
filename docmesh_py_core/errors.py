from __future__ import annotations

from docmesh_config import (
    ConfigurationError,
    DocmeshConfigError,
    InvalidRuntimePlanError,
    UnknownServiceError,
)

DocMeshError = DocmeshConfigError


class ServiceLookupError(DocMeshError, LookupError):
    """Base error for runtime service lookup failures."""


class ServiceNotSelectedError(ServiceLookupError):
    """Raised when a runtime lookup targets a service outside its plan."""


class ServiceNotInitializedError(ServiceLookupError):
    """Raised when a selected service did not produce a runtime client."""


class ServiceUnavailableError(DocMeshError):
    """Raised when an initialized service cannot perform an operation."""


class StartupCheckError(ServiceUnavailableError):
    """Base error for required service failures during startup checks."""


class ShutdownError(DocMeshError):
    """Base error for one or more client shutdown failures."""
