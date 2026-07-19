from __future__ import annotations

import pytest

from docmesh_py_core import config
from docmesh_py_core.config_diagnostics import (
    diagnose_services,
    require_minio_bucket,
    validate_service_requirements,
)
from docmesh_py_core.config_errors import ConfigError, ConfigIssue
from docmesh_py_core.runtime_plan import RuntimePlan, Service
from test_docmesh_py_core.conftest import diagnose_test_services


pytestmark = [pytest.mark.unit]


def test_config_facade_reexports_diagnosis_and_error_api():
    assert config.ConfigError is ConfigError
    assert config.ConfigIssue is ConfigIssue
    assert config.diagnose_services is diagnose_services
    assert config.require_minio_bucket is require_minio_bucket
    assert config.validate_service_requirements is validate_service_requirements


def test_diagnosis_module_uses_runtime_plan_for_service_selection():
    diagnosis = diagnose_test_services(
        {"SQLITE_PATH": ":memory:"},
        plan=RuntimePlan(services=(Service.SQLITE.required(),)),
    )

    assert diagnosis.ok is True
    assert diagnosis.selected_services == frozenset({"sqlite"})
