from __future__ import annotations

from docmesh_config import (
    ConfigurationError,
    DocmeshConfigError,
    InvalidRuntimePlanError,
    UnknownServiceError,
)


class DocMeshError(DocmeshConfigError):
    """Base error for failures owned by ``docmesh-py-core``."""


class ServiceLookupError(DocMeshError, LookupError):
    """Base error for runtime service lookup failures."""


class ServiceNotSelectedError(ServiceLookupError):
    """Raised when a runtime lookup targets a service outside its plan."""


class ServiceNotInitializedError(ServiceLookupError):
    """Raised when a selected service did not produce a runtime client."""


class ServiceClientTypeError(ServiceLookupError, TypeError):
    """Raised when a runtime client does not match the requested concrete type."""


class RuntimeHealthDescriptorError(ConfigurationError):
    """Raised when runtime health metadata is inconsistent with owned clients."""


class ServiceAssemblyError(DocMeshError, RuntimeError):
    """Base error for failures while assembling an owned service container."""


class ServiceClientCreationError(ServiceAssemblyError):
    """Raised when a selected service factory cannot create its client."""


class ServiceUnavailableError(DocMeshError):
    """Raised when an initialized service cannot perform an operation."""


class StartupCheckError(ServiceUnavailableError):
    """Base error for required service failures during startup checks."""


class ShutdownError(DocMeshError):
    """Base error for one or more client shutdown failures."""
