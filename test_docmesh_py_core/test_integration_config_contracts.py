from __future__ import annotations


import inspect


import docmesh_py_core as package_root


import pytest


from pydantic import ValidationError


from pydantic_settings import BaseSettings


pytestmark = [pytest.mark.unit]


from docmesh_py_core.config import (
    CommonConfig,
    ConfigError,
    ConfigIssue,
    KeycloakDiscoveryConfig,
    KeycloakConfig,
    LangfuseConfig,
    MinioConfig,
    MilvusConfig,
    NatsConfig,
    OllamaConfig,
    PostgresConfig,
    ServiceConfigs,
    SqliteConfig,
    diagnose_services,
    load_available_service_configs,
    load_service_configs as _runtime_load_service_configs,
    require_minio_bucket,
    validate_service_requirements,
    validate_runtime_security,
)


from docmesh_py_core.runtime_plan import RuntimePlan, Service


from docmesh_py_core.security import mask_sensitive_value


from test_docmesh_py_core.conftest import apply_docmesh_env, keycloak_integration_token_is_configured


def build_common_config(env: dict[str, str] | None = None) -> CommonConfig:
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return CommonConfig()


def build_postgres_config(env: dict[str, str] | None = None):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return PostgresConfig()


def build_keycloak_config(env: dict[str, str] | None = None):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return KeycloakConfig()


def build_keycloak_discovery_config(env: dict[str, str] | None = None):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return KeycloakDiscoveryConfig()


def build_langfuse_config(env: dict[str, str] | None = None):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return LangfuseConfig()


def load_service_configs(env: dict[str, str] | None = None, *, services: set[str] | None = None):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return _runtime_load_service_configs(services=services)


def test_keycloak_token_configuration_helper_uses_integration_keycloak_config():
    helper_source = inspect.getsource(keycloak_integration_token_is_configured)

    assert "KeycloakIntegrationConfig" in helper_source
    assert "integration_env().keycloak" not in helper_source


def test_keycloak_integration_services_use_integration_specific_config_models():
    source = (package_root.__path__[0] + "/../test_docmesh_py_core/test_integration_services.py")
    content = open(source, encoding="utf-8").read()

    assert "KeycloakIntegrationDiscoveryConfig()" in content
    assert "KeycloakIntegrationConfig()" in content
    assert "keycloak = KeycloakConfig()" not in content


def test_non_keycloak_integration_config_classes_exist_in_conftest():
    source = (package_root.__path__[0] + "/../test_docmesh_py_core/conftest.py")
    content = open(source, encoding="utf-8").read()

    assert "class CommonIntegrationConfig(" in content
    for class_name in (
        "PostgresIntegrationConfig",
        "SqliteIntegrationConfig",
        "MinioIntegrationConfig",
        "MilvusIntegrationConfig",
        "OllamaIntegrationConfig",
        "LangfuseIntegrationConfig",
        "NatsIntegrationConfig",
    ):
        assert f"class {class_name}(" in content


def test_non_keycloak_integration_services_use_integration_specific_config_models():
    source = (package_root.__path__[0] + "/../test_docmesh_py_core/test_integration_services.py")
    content = open(source, encoding="utf-8").read()

    for class_name in (
        "PostgresIntegrationConfig",
        "SqliteIntegrationConfig",
        "MinioIntegrationConfig",
        "MilvusIntegrationConfig",
        "OllamaIntegrationConfig",
        "LangfuseIntegrationConfig",
        "NatsIntegrationConfig",
    ):
        assert f"{class_name}()" in content

    assert 'load_service_configs(services={"postgres"})' not in content
    assert 'load_service_configs(services={"minio"})' not in content
    assert 'load_service_configs(services={"milvus"})' not in content
    assert 'load_service_configs(services={"ollama"})' not in content
    assert 'load_service_configs(services={"langfuse"})' not in content
    assert 'load_service_configs(services={"nats"})' not in content


def test_integration_conftest_no_longer_uses_aggregate_service_loader_for_common_gating():
    source = (package_root.__path__[0] + "/../test_docmesh_py_core/conftest.py")
    content = open(source, encoding="utf-8").read()

    assert "ServiceConfigs" not in content
    assert "load_service_configs" not in content
    assert "def integration_env(" not in content
    assert "def activate_service_env(" not in content
    assert "def activated_service_env(" not in content
    assert "def service_env(" not in content
    assert "def service_is_configured(" not in content
    assert "def keycloak_discovery_is_configured(" not in content
    assert "def keycloak_token_is_configured(" not in content
    assert "def integration_common_config(" in content
    assert "def integration_service_env(" in content
    assert "def integration_service_is_configured(" in content
    assert "def keycloak_integration_discovery_is_configured(" in content
    assert "def keycloak_integration_token_is_configured(" in content
