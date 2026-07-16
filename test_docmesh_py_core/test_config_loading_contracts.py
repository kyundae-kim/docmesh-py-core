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


def test_load_service_configs_logs_resolved_security_mode(caplog: pytest.LogCaptureFixture):
    with caplog.at_level("INFO", logger="docmesh_py_core.config"):
        _runtime_load_service_configs(
            {"DOCMESH_ENV": "production-eu", "DOCMESH_SECURITY_MODE": "production"},
            services=set(),
        )
    record = next(record for record in caplog.records if record.getMessage() == "runtime_security_mode")
    assert record.docmesh_env == "production-eu"
    assert record.security_mode == "production"


def test_load_service_configs_reads_only_the_supplied_mapping(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SQLITE_PATH", "/ambient/should-not-be-used.db")

    settings = _runtime_load_service_configs(
        {"SQLITE_PATH": ":memory:"},
        services={"sqlite"},
    )

    assert settings.sqlite is not None
    assert settings.sqlite.path == ":memory:"


def test_load_service_configs_mapping_does_not_mutate_process_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SQLITE_PATH", "/ambient/original.db")

    _runtime_load_service_configs({"SQLITE_PATH": ":memory:"}, services={"sqlite"})

    import os

    assert os.environ["SQLITE_PATH"] == "/ambient/original.db"


def test_load_available_service_configs_returns_none_for_absent_services():
    settings = load_available_service_configs(
        {
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "access",
            "MINIO_SECRET_KEY": "secret",
        },
        services={"postgres", "sqlite", "minio"},
    )

    assert settings.postgres is None
    assert settings.sqlite is None
    assert settings.minio is not None


def test_load_available_service_configs_rejects_partial_service_configuration():
    with pytest.raises(ConfigError) as exc_info:
        load_available_service_configs(
            {"POSTGRES_HOST": "db.example.com"},
            services={"postgres"},
        )

    assert exc_info.value.issues
    assert all(isinstance(issue, ConfigIssue) for issue in exc_info.value.issues)
    assert exc_info.value.issues[0].service == "postgres"
    assert {issue.env_key for issue in exc_info.value.issues} >= {
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
    }
    assert exc_info.value.service == "postgres"
    assert set(exc_info.value.env_keys) >= {"POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"}
    assert exc_info.value.errors == exc_info.value.issues


def test_mapping_loader_uses_mapping_common_config_for_langfuse_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DOCMESH_ENV", "ambient")

    settings = _runtime_load_service_configs(
        {
            "DOCMESH_ENV": "mapping",
            "LANGFUSE_HOST": "https://langfuse.example.com",
            "LANGFUSE_PUBLIC_KEY": "public",
            "LANGFUSE_SECRET_KEY": "secret",
        },
        services={"langfuse"},
    )

    assert settings.langfuse is not None
    assert settings.langfuse.environment == "mapping"


def test_service_configs_require_accessors_return_non_optional_configs():
    settings = _runtime_load_service_configs(
        {"SQLITE_PATH": ":memory:", "NATS_SERVERS": "nats://n1:4222"},
        services={"sqlite", "nats"},
    )
    assert settings.require_sqlite() is settings.sqlite
    assert settings.require_nats() is settings.nats
    assert inspect.signature(ServiceConfigs.require_sqlite).return_annotation == "SqliteConfig"


def test_service_configs_require_accessor_raises_structured_error_when_not_loaded():
    settings = _runtime_load_service_configs({"SQLITE_PATH": ":memory:"}, services={"sqlite"})
    with pytest.raises(ConfigError) as exc_info:
        settings.require_postgres()
    assert exc_info.value.issues[0].service == "postgres"
    assert exc_info.value.issues[0].error_type == "service_not_loaded"


def test_package_root_does_not_export_removed_config_helpers():
    assert "KeycloakDiscoveryConfig" in package_root.__all__
    assert "load_common_config" not in package_root.__all__
    assert "load_settings" not in package_root.__all__
    assert "require_keycloak_config" not in package_root.__all__
    assert "require_langfuse_config" not in package_root.__all__
    assert "require_minio_config" not in package_root.__all__
    assert "require_milvus_config" not in package_root.__all__
    assert "require_ollama_config" not in package_root.__all__
    assert "require_nats_config" not in package_root.__all__


def test_service_configs_is_thin_bundle_and_builds_from_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DOCMESH_ENV", raising=False)

    env_values = {
        "KEYCLOAK_URL": "https://kc.example.com",
        "KEYCLOAK_REALM": "docmesh",
        "KEYCLOAK_CLIENT_ID": "backend",
        "KEYCLOAK_CLIENT_SECRET": "client-secret",
        "POSTGRES_HOST": "db.example.com",
        "POSTGRES_DB": "app",
        "POSTGRES_USER": "user",
        "POSTGRES_PASSWORD": "password",
        "SQLITE_PATH": ":memory:",
        "MINIO_ENDPOINT": "minio.example.com:9000",
        "MINIO_ACCESS_KEY": "minio-access",
        "MINIO_SECRET_KEY": "minio-secret",
        "MILVUS_URI": "http://milvus.example.com:19530",
        "OLLAMA_HOST": "http://ollama.example.com:11434",
        "LANGFUSE_HOST": "https://langfuse.example.com",
        "LANGFUSE_PUBLIC_KEY": "public-key",
        "LANGFUSE_SECRET_KEY": "secret-key",
        "NATS_SERVERS": "nats://n1:4222, nats://n2:4222",
    }
    for key, value in env_values.items():
        monkeypatch.setenv(key, value)

    settings = load_service_configs(env_values)

    assert isinstance(settings, ServiceConfigs)
    assert settings.keycloak.url == "https://kc.example.com"
    postgres = settings.require_postgres()
    assert postgres.host == "db.example.com"
    assert postgres.db == "app"
    assert postgres.user == "user"
    assert postgres.password == "password"
    assert settings.nats.servers == ["nats://n1:4222", "nats://n2:4222"]
    assert settings.langfuse.environment == "development"
