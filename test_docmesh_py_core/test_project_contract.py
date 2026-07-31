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


def test_integration_helpers_use_integration_settings_object(monkeypatch: pytest.MonkeyPatch):
    class FakeCommon:
        env = "integration"
        healthcheck_enabled = True

    FakeKeycloak = _fake_settings(
        "KEYCLOAK", url="http://keycloak:8080", realm="docmesh",
        client_id="py-core", client_secret="secret", token_grant_type="password",
        token_username="tester", token_password="pw",
    )
    FakePostgres = _fake_settings(
        "POSTGRES", host="postgres", db="postgres", user="postgres", password="postgres",
    )
    FakeLangfuse = _fake_settings(
        "LANGFUSE", enabled=False, host="http://langfuse", public_key="pk", secret_key="sk",
    )
    FakeNats = _fake_settings("NATS", servers=["nats://nats:4222"])

    monkeypatch.setattr(test_conftest, "parse_env_file", lambda _: {})
    monkeypatch.setattr(test_conftest, "CommonIntegrationConfig", FakeCommon)
    monkeypatch.setattr(test_conftest, "KeycloakIntegrationDiscoveryConfig", FakeKeycloak)
    monkeypatch.setattr(test_conftest, "KeycloakIntegrationConfig", FakeKeycloak)
    monkeypatch.setitem(test_conftest.INTEGRATION_SERVICE_CONFIG_CLASSES, "keycloak", FakeKeycloak)
    monkeypatch.setitem(test_conftest.INTEGRATION_SERVICE_CONFIG_CLASSES, "postgres", FakePostgres)
    monkeypatch.setitem(test_conftest.INTEGRATION_SERVICE_CONFIG_CLASSES, "langfuse", FakeLangfuse)
    monkeypatch.setitem(test_conftest.INTEGRATION_SERVICE_CONFIG_CLASSES, "nats", FakeNats)

    test_conftest.require_integration_environment()
    assert test_conftest.keycloak_integration_discovery_is_configured() is True
    assert test_conftest.keycloak_integration_token_is_configured() is True
    assert test_conftest.integration_service_is_configured("postgres") is True
    assert test_conftest.integration_service_is_configured("nats") is True
    assert test_conftest.integration_service_is_configured("langfuse") is False
    assert test_conftest.integration_service_env("keycloak")["KEYCLOAK_URL"] == "http://keycloak:8080"
    assert test_conftest.integration_service_env("nats")["NATS_SERVERS"] == "nats://nats:4222"


def test_package_declares_mandatory_service_dependencies_and_public_result_types():
    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    service_packages = ("langfuse", "minio", "nats-py", "ollama", "psycopg", "pymilvus", "sqlalchemy")
    assert "optional-dependencies" not in project
    assert all(name in " ".join(project["dependencies"]) for name in service_packages)
    from docmesh_py_core import ProvisioningResult
    assert ProvisioningResult.__name__ == "ProvisioningResult"
