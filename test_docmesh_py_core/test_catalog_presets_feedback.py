from __future__ import annotations

import pytest

import docmesh_py_core as package_root
from docmesh_py_core import (
    SERVICE_CATALOG,
    Service,
    StartupFailureMode,
    authenticated_runtime_plan,
    minimal_runtime_plan,
    production_runtime_plan,
)


pytestmark = [pytest.mark.unit]


def test_catalog_exposes_required_optional_default_and_production_metadata():
    sqlite = {
        item.key: item
        for item in SERVICE_CATALOG[Service.SQLITE].environment_variables()
    }
    minio = {
        item.key: item
        for item in SERVICE_CATALOG[Service.MINIO].environment_variables()
    }

    assert sqlite["SQLITE_PATH"].required is True
    assert sqlite["SQLITE_PATH"].default is None
    assert sqlite["SQLITE_BUSY_TIMEOUT_MS"].required is False
    assert sqlite["SQLITE_BUSY_TIMEOUT_MS"].default == 5000
    assert minio["MINIO_SECRET_KEY"].secret is True
    assert minio["MINIO_SECURE"].default is True
    assert minio["MINIO_SECURE"].production_constraint == "must be true in production"


def test_minimal_runtime_plan_is_copyable_local_sqlite_preset():
    plan = minimal_runtime_plan()

    assert plan.selected_services == frozenset({Service.SQLITE})
    assert plan.required_services == frozenset({Service.SQLITE})
    assert plan.healthcheck.on_startup is False


def test_production_runtime_plan_requires_declared_services_and_strict_startup_checks():
    plan = production_runtime_plan((Service.POSTGRES, "minio"))

    assert plan.selected_services == frozenset({Service.POSTGRES, Service.MINIO})
    assert plan.required_services == plan.selected_services
    assert plan.healthcheck.on_startup is True
    assert plan.healthcheck.parallel is True
    assert plan.healthcheck.failure_mode is StartupFailureMode.FAIL
    assert plan.healthcheck.attempts == 3


def test_authenticated_runtime_plan_adds_required_keycloak_without_changing_other_selection():
    plan = authenticated_runtime_plan((Service.POSTGRES.optional(),))

    assert plan.required_services == frozenset({Service.KEYCLOAK})
    assert plan.selected_services == frozenset({Service.KEYCLOAK, Service.POSTGRES})


def test_runtime_presets_are_exported_from_package_root():
    assert package_root.minimal_runtime_plan is minimal_runtime_plan
    assert package_root.production_runtime_plan is production_runtime_plan
    assert package_root.authenticated_runtime_plan is authenticated_runtime_plan
