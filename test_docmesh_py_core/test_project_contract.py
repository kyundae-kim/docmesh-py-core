from __future__ import annotations

from pathlib import Path
import tomllib

import pytest

from test_docmesh_py_core import conftest as test_conftest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


pytestmark = [pytest.mark.unit]


def _fake_settings(prefix: str, **fields):
    return type(
        "FakeSettings",
        (),
        {
            "model_fields": dict.fromkeys(fields),
            "env_key": classmethod(lambda _cls, name: f"{prefix}_{name.upper()}"),
            **fields,
        },
    )


def test_pytest_markers_are_registered_for_documented_test_slices():
    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    markers = set(pyproject["tool"]["pytest"]["ini_options"]["markers"])

    expected_markers = {
        "unit: mark test as unit test (no external network dependencies)",
        "integration: mark test as integration test (requires external services)",
        "security: mark test as security-focused regression coverage",
        "keycloak: mark test as Keycloak-specific coverage",
        "health: mark test as service health-check coverage",
    }

    assert expected_markers.issubset(markers)


def test_integration_common_config_returns_common_integration_settings_object(monkeypatch: pytest.MonkeyPatch):
    class FakeCommonIntegrationConfig:
        env = "integration"
        healthcheck_enabled = True

    monkeypatch.setattr(test_conftest, "CommonIntegrationConfig", FakeCommonIntegrationConfig)
    monkeypatch.setattr(test_conftest, "parse_env_file", lambda _: {})

    env = test_conftest.integration_common_config()

    assert isinstance(env, FakeCommonIntegrationConfig)


def test_package_declares_mandatory_service_dependencies_and_public_result_types():
    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    service_packages = ("langfuse", "minio", "nats-py", "ollama", "psycopg", "pymilvus", "sqlalchemy")
    assert "optional-dependencies" not in project
    assert all(name in " ".join(project["dependencies"]) for name in service_packages)
    from docmesh_py_core import ProvisioningResult
    assert ProvisioningResult.__name__ == "ProvisioningResult"
