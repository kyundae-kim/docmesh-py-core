from __future__ import annotations

import pytest

from docmesh_py_core import RuntimePlan, Service
from test_docmesh_py_core.conftest import diagnose_test_services


pytestmark = [pytest.mark.unit]


def test_diagnosis_reports_secret_safe_defaults_applied_to_complete_service():
    diagnosis = diagnose_test_services(
        {"SQLITE_PATH": ":memory:"},
        plan=RuntimePlan(services=(Service.SQLITE.required(),)),
    )

    sqlite = diagnosis.services["sqlite"]
    assert sqlite.applied_defaults == {
        "SQLITE_BUSY_TIMEOUT_MS": 5000,
        "SQLITE_CHECK_SAME_THREAD": False,
        "SQLITE_ECHO": False,
        "SQLITE_ENABLE_WAL": False,
        "SQLITE_READONLY": False,
    }
    assert sqlite.to_dict()["applied_defaults"] == sqlite.applied_defaults


def test_diagnosis_reports_production_transport_security_violations_before_assembly():
    diagnosis = diagnose_test_services(
        {
            "DOCMESH_ENV": "production",
            "MINIO_ENDPOINT": "minio.internal:9000",
            "MINIO_ACCESS_KEY": "access",
            "MINIO_SECRET_KEY": "secret",
            "MINIO_SECURE": "false",
        },
        plan=RuntimePlan(services=(Service.MINIO.required(),)),
    )

    assert diagnosis.ok is False
    issue = next(issue for issue in diagnosis.issues if issue.error_type == "production_transport_security")
    assert issue.service == "minio"
    assert issue.env_key == "MINIO_SECURE"
    assert issue.remediation == "Set MINIO_SECURE=true in production"
    assert "secret" not in str(diagnosis.to_dict())
