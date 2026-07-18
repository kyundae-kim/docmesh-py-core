from __future__ import annotations

import ast
from pathlib import Path
import re
import tomllib

import pytest

import docmesh_py_core

from test_docmesh_py_core import conftest as test_conftest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


pytestmark = [pytest.mark.unit]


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


def test_test_guide_example_structure_has_dedicated_security_and_provisioning_files():
    security_test = PROJECT_ROOT / "test_docmesh_py_core" / "test_security.py"
    provisioning_test = PROJECT_ROOT / "test_docmesh_py_core" / "test_keycloak_provisioning.py"

    assert security_test.exists()
    assert provisioning_test.exists()


def test_keycloak_related_tests_are_split_by_concern():
    keycloak_test = (PROJECT_ROOT / "test_docmesh_py_core" / "test_keycloak.py").read_text(encoding="utf-8")
    security_test = (PROJECT_ROOT / "test_docmesh_py_core" / "test_security.py").read_text(encoding="utf-8")
    provisioning_test = (PROJECT_ROOT / "test_docmesh_py_core" / "test_keycloak_provisioning.py").read_text(encoding="utf-8")

    assert "KeycloakProvisioner" not in keycloak_test
    assert "mask" in security_test.lower()
    assert "KeycloakProvisioner" in provisioning_test


def test_unit_test_conftest_centralizes_environment_isolation():
    conftest = (PROJECT_ROOT / "test_docmesh_py_core" / "conftest.py").read_text(encoding="utf-8")

    assert "DOCMESH_ENV_PREFIXES" in conftest
    assert "clear_docmesh_environment_for_unit_tests" in conftest
    assert "request.node.get_closest_marker(\"integration\")" in conftest
    assert "monkeypatch.delenv(env_key, raising=False)" in conftest


def test_integration_helper_has_environment_identity_check():
    integration_tests = (PROJECT_ROOT / "test_docmesh_py_core" / "test_integration_services.py").read_text(encoding="utf-8")
    conftest = (PROJECT_ROOT / "test_docmesh_py_core" / "conftest.py").read_text(encoding="utf-8")

    assert 'pytestmark = [pytest.mark.integration]' in integration_tests
    assert 'INTEGRATION_ENV_NAME = "integration"' in conftest
    assert 'current_env != INTEGRATION_ENV_NAME' in conftest
    assert 'pytest.skip("Set DOCMESH_ENV=integration to run real-service integration tests")' in conftest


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

    class FakeKeycloak:
        model_fields = {
            "url": None,
            "realm": None,
            "client_id": None,
            "client_secret": None,
            "token_grant_type": None,
            "token_username": None,
            "token_password": None,
        }
        url = "http://keycloak:8080"
        realm = "docmesh"
        client_id = "py-core"
        client_secret = "secret"
        token_grant_type = "password"
        token_username = "tester"
        token_password = "pw"

        @classmethod
        def env_key(cls, field_name: str) -> str:
            return f"KEYCLOAK_{field_name.upper()}"

    class FakePostgres:
        model_fields = {"dsn": None, "host": None, "db": None, "user": None, "password": None}
        dsn = None
        host = "postgres"
        db = "postgres"
        user = "postgres"
        password = "postgres"

        @classmethod
        def env_key(cls, field_name: str) -> str:
            return f"POSTGRES_{field_name.upper()}"

    class FakeLangfuse:
        model_fields = {"enabled": None, "host": None, "public_key": None, "secret_key": None}
        enabled = False
        host = "http://langfuse"
        public_key = "pk"
        secret_key = "sk"

        @classmethod
        def env_key(cls, field_name: str) -> str:
            return f"LANGFUSE_{field_name.upper()}"

    class FakeNats:
        model_fields = {"servers": None}
        servers = ["nats://nats:4222"]

        @classmethod
        def env_key(cls, field_name: str) -> str:
            return f"NATS_{field_name.upper()}"

    class FakeIntegrationSettings:
        docmesh_env = "integration"
        common = FakeCommon()
        keycloak = FakeKeycloak()
        postgres = FakePostgres()
        langfuse = FakeLangfuse()
        nats = FakeNats()
        minio = None
        milvus = None
        ollama = None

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


def test_srs_requires_service_connection_settings_to_come_from_environment_only():
    srs = (PROJECT_ROOT / "docs" / "srs.md").read_text(encoding="utf-8")

    assert "모든 서비스 연결 설정은 프로세스 환경변수에서 직접 읽어야 한다" in srs
    assert "호출자가 제공한 환경값 mapping 또는 개별 인자로 연결 설정을 주입하면 안 된다" in srs
