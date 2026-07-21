from __future__ import annotations

import pytest

from docmesh_py_core.runtime_plan import RuntimePlan, Service
from test_docmesh_py_core.conftest import diagnose_test_services


pytestmark = [pytest.mark.unit]


def test_diagnosis_module_uses_runtime_plan_for_service_selection():
    diagnosis = diagnose_test_services(
        {"SQLITE_PATH": ":memory:"},
        plan=RuntimePlan(services=(Service.SQLITE.required(),)),
    )

    assert diagnosis.ok is True
    assert diagnosis.selected_services == frozenset({"sqlite"})
