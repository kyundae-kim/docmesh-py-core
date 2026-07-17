from __future__ import annotations


class DocMeshError(Exception):
    """Base class for stable, structured DocMesh failures."""

    def __init__(
        self,
        message: str,
        *,
        service: str | None = None,
        reason_code: str = "docmesh_error",
        remediation: str | None = None,
    ) -> None:
        super().__init__(message)
        self.service = service
        self.reason_code = reason_code
        self.remediation = remediation


class ConfigurationError(DocMeshError, ValueError):
    """Base error for invalid configuration or declarative runtime policy."""


class InvalidRuntimePlanError(ConfigurationError):
    """Raised before assembly when a runtime plan is empty or contradictory."""


class UnknownServiceError(ConfigurationError):
    """Raised when a service key is not part of the built-in catalog."""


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
