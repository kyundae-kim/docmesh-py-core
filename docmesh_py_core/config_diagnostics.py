"""Compatibility re-exports for canonical ``docmesh-config`` diagnostics."""

from docmesh_config import (
    diagnose_services,
    require_minio_bucket,
    validate_service_requirements,
)


__all__ = [name for name in globals() if not name.startswith("_")]
