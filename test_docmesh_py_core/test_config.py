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


def test_common_config_defaults():
    config = build_common_config({})

    assert isinstance(config, CommonConfig)
    assert config.env == "development"
    assert config.healthcheck_enabled is True


def test_common_config_supports_explicit_security_mode_and_production_aliases():
    aliases = _runtime_load_service_configs(
        {"DOCMESH_ENV": "production-eu", "DOCMESH_PRODUCTION_ALIASES": "prod,production,production-eu"},
        services=set(),
    )
    development = _runtime_load_service_configs(
        {"DOCMESH_ENV": "production", "DOCMESH_SECURITY_MODE": "development"}, services=set(),
    )
    production = _runtime_load_service_configs(
        {"DOCMESH_ENV": "custom", "DOCMESH_SECURITY_MODE": "production"}, services=set(),
    )

    assert aliases.common.is_production is True
    assert development.common.is_production is False
    assert production.common.is_production is True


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


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("true", True),
        ("1", True),
        ("yes", True),
        ("on", True),
        ("false", False),
        ("0", False),
        ("no", False),
        ("off", False),
    ],
)
def test_common_config_accepts_documented_boolean_environment_spellings(raw: str, expected: bool):
    settings = _runtime_load_service_configs(
        {"DOCMESH_HEALTHCHECK_ENABLED": raw},
        services=set(),
    )

    assert settings.common.healthcheck_enabled is expected


def test_diagnose_services_reports_complete_partial_and_selected_services_without_secrets():
    diagnosis = diagnose_services(
        {
            "SQLITE_PATH": ":memory:",
            "POSTGRES_HOST": "db.example.com",
            "POSTGRES_PASSWORD": "super-secret",
        },
        plan=RuntimePlan(
            services=(Service.POSTGRES, Service.SQLITE),
            one_of=((Service.POSTGRES, Service.SQLITE),),
        ),
    )

    assert diagnosis.ok is False
    assert diagnosis.selected_services == frozenset({"sqlite"})
    assert diagnosis.services["sqlite"].state == "complete"
    assert diagnosis.services["postgres"].state == "partial"
    assert {issue.env_key for issue in diagnosis.services["postgres"].issues} >= {
        "POSTGRES_DB",
        "POSTGRES_USER",
    }
    assert "super-secret" not in str(diagnosis.to_dict())


def test_diagnose_services_strict_mode_reports_ambiguous_alternative_selection():
    diagnosis = diagnose_services(
        {
            "POSTGRES_HOST": "db.example.com",
            "POSTGRES_DB": "app",
            "POSTGRES_USER": "user",
            "POSTGRES_PASSWORD": "password",
            "SQLITE_PATH": ":memory:",
        },
        plan=RuntimePlan(
            services=(Service.POSTGRES, Service.SQLITE),
            one_of=((Service.POSTGRES, Service.SQLITE),),
        ),
        selection_mode="strict",
    )

    assert diagnosis.selected_services == frozenset({"postgres", "sqlite"})
    assert any(issue.error_type == "ambiguous_service_alternative" for issue in diagnosis.issues)


def test_diagnosis_api_is_exported_from_the_package_root():
    assert package_root.diagnose_services is diagnose_services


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


def test_validate_service_requirements_accepts_required_and_one_of_services():
    settings = load_available_service_configs(
        {
            "SQLITE_PATH": ":memory:",
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "access",
            "MINIO_SECRET_KEY": "secret",
        },
        services={"postgres", "sqlite", "minio"},
    )

    selected = validate_service_requirements(
        settings,
        required={"minio"},
        one_of=({"postgres", "sqlite"},),
    )

    assert selected == frozenset({"sqlite", "minio"})


def test_validate_service_requirements_reports_missing_alternative_group():
    settings = load_available_service_configs(
        {
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "access",
            "MINIO_SECRET_KEY": "secret",
        },
        services={"postgres", "sqlite", "minio"},
    )

    with pytest.raises(ConfigError) as exc_info:
        validate_service_requirements(
            settings,
            required={"minio"},
            one_of=({"postgres", "sqlite"},),
        )

    assert exc_info.value.issues[0].error_type == "missing_service_alternative"
    assert "postgres" in exc_info.value.issues[0].reason
    assert "sqlite" in exc_info.value.issues[0].reason


def test_require_minio_bucket_returns_configured_bucket():
    settings = _runtime_load_service_configs(
        {
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "access",
            "MINIO_SECRET_KEY": "secret",
            "MINIO_BUCKET": "documents",
        },
        services={"minio"},
    )

    assert require_minio_bucket(settings.minio) == "documents"


def test_require_minio_bucket_raises_structured_config_error_when_missing():
    settings = _runtime_load_service_configs(
        {
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "access",
            "MINIO_SECRET_KEY": "secret",
        },
        services={"minio"},
    )

    with pytest.raises(ConfigError) as exc_info:
        require_minio_bucket(settings.minio)

    assert exc_info.value.issues[0].service == "minio"
    assert exc_info.value.issues[0].env_key == "MINIO_BUCKET"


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


def test_postgres_config_raises_when_required_env_is_missing():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs({}, services={"postgres"})

    assert "POSTGRES_HOST" in str(exc_info.value)


def test_direct_postgres_config_warns_when_loading_deprecated_dsn():
    with pytest.warns(DeprecationWarning, match="POSTGRES_DSN is deprecated; use POSTGRES_HOST"):
        config = build_postgres_config({"POSTGRES_DSN": "postgresql://legacy:***@db.example.com:5432/app"})

    assert config.dsn == "postgresql://legacy:***@db.example.com:5432/app"
    assert config.port == 5432


def test_postgres_config_allows_deprecated_dsn_with_blank_individual_fields():
    with pytest.warns(DeprecationWarning):
        config = build_postgres_config(
            {
                "POSTGRES_DSN": "postgresql://legacy:password@db.example.com:5432/app",
                "POSTGRES_HOST": "",
                "POSTGRES_DB": "",
                "POSTGRES_USER": "",
                "POSTGRES_PASSWORD": "",
            }
        )

    assert config.host is None


@pytest.mark.parametrize(
    ("env_key", "value"),
    [
        ("POSTGRES_HOST", "db.example.com"),
        ("POSTGRES_PORT", "5433"),
        ("POSTGRES_DB", "other"),
        ("POSTGRES_USER", "other-user"),
        ("POSTGRES_PASSWORD", "other-password"),
    ],
)
def test_postgres_config_rejects_dsn_combined_with_individual_connection_fields(env_key: str, value: str):
    with pytest.raises(ValidationError, match="POSTGRES_DSN cannot be combined with individual PostgreSQL connection fields"):
        build_postgres_config(
            {
                "POSTGRES_DSN": "postgresql://conflict:password@db.example.com:5432/app",
                env_key: value,
            }
        )


def test_sqlite_config_raises_when_required_env_is_missing():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs({}, services={"sqlite"})

    assert "SQLITE_PATH" in str(exc_info.value)


def test_direct_keycloak_config_raises_validation_error_when_missing_required_env():
    with pytest.raises(ValidationError) as exc_info:
        build_keycloak_config({})

    assert "url" in str(exc_info.value)


def test_direct_keycloak_discovery_config_reads_process_environment_without_client_credentials():
    config = build_keycloak_discovery_config(
        {
            "KEYCLOAK_URL": "https://kc.example.com",
            "KEYCLOAK_REALM": "docmesh",
        }
    )

    assert config.url == "https://kc.example.com"
    assert config.realm == "docmesh"


def test_keycloak_config_extends_keycloak_discovery_config():
    assert issubclass(KeycloakConfig, KeycloakDiscoveryConfig)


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


def test_direct_basesettings_construction_reads_process_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KEYCLOAK_URL", "https://ambient.example.com")
    monkeypatch.setenv("KEYCLOAK_REALM", "ambient")
    monkeypatch.setenv("KEYCLOAK_CLIENT_ID", "ambient-client")
    monkeypatch.setenv("KEYCLOAK_CLIENT_SECRET", "ambient-secret")

    config = KeycloakConfig()

    assert config.url == "https://ambient.example.com"
    assert config.realm == "ambient"
    assert config.client_id == "ambient-client"


def test_direct_config_construction_reads_process_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KEYCLOAK_URL", "https://ambient.example.com")
    monkeypatch.setenv("KEYCLOAK_REALM", "ambient")
    monkeypatch.setenv("KEYCLOAK_CLIENT_ID", "ambient-client")
    monkeypatch.setenv("KEYCLOAK_CLIENT_SECRET", "ambient-secret")

    config = KeycloakConfig()

    assert config.url == "https://ambient.example.com"
    assert config.realm == "ambient"
    assert config.client_id == "ambient-client"


def test_langfuse_config_inherits_docmesh_env_when_environment_is_unset():
    config = build_langfuse_config(
        {
            "DOCMESH_ENV": "integration",
            "LANGFUSE_HOST": "https://langfuse.example.com",
            "LANGFUSE_PUBLIC_KEY": "public-key",
            "LANGFUSE_SECRET_KEY": "secret-key",
        }
    )
    assert config.environment == "integration"


def test_langfuse_config_raises_when_required_env_is_missing():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs({}, services={"langfuse"})

    assert "LANGFUSE_HOST" in str(exc_info.value)


def test_langfuse_config_defaults_environment_to_development():
    config = build_langfuse_config({"LANGFUSE_ENABLED": "false"})

    assert config.environment == "development"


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


def test_validate_runtime_security_rejects_disabled_ssl_in_production():
    common = CommonConfig(env="production")
    keycloak = KeycloakConfig(
        _env_prefix="__DOCMESH_DISABLED__",
        url="https://kc.example.com",
        realm="docmesh",
        client_id="backend",
        client_secret="secret",
        verify_ssl=False,
    )

    with pytest.raises(ConfigError) as exc_info:
        validate_runtime_security(common, keycloak=keycloak)

    assert "SSL verification" in str(exc_info.value)


def test_load_settings_parses_required_services_and_defaults():
    settings = load_service_configs(
        {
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
    )

    assert settings.common.env == "development"
    assert settings.common.healthcheck_enabled is True
    assert isinstance(settings.keycloak, KeycloakConfig)
    assert settings.keycloak.verify_ssl is True
    assert isinstance(settings.postgres, PostgresConfig)
    assert settings.postgres.port == 5432
    assert settings.postgres.connect_timeout_seconds == 10
    assert settings.minio.secure is True
    assert settings.milvus.db_name == "default"
    assert settings.ollama.request_timeout_seconds == 120
    assert isinstance(settings.langfuse, LangfuseConfig)
    assert settings.langfuse.environment == "development"
    assert isinstance(settings.nats, NatsConfig)
    assert settings.nats.servers == ["nats://n1:4222", "nats://n2:4222"]


def test_load_settings_rejects_blank_required_values():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs(
            {
                "KEYCLOAK_URL": "   ",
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
                "NATS_SERVERS": "nats://n1:4222",
            }
        )

    assert "KEYCLOAK_URL" in str(exc_info.value)


def test_load_settings_rejects_invalid_booleans_and_ranges():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs(
            {
                "KEYCLOAK_URL": "https://kc.example.com",
                "KEYCLOAK_REALM": "docmesh",
                "KEYCLOAK_CLIENT_ID": "backend",
                "KEYCLOAK_CLIENT_SECRET": "client-secret",
                "KEYCLOAK_VERIFY_SSL": "sometimes",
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
                "NATS_SERVERS": "nats://n1:4222",
            }
        )

    assert "KEYCLOAK_VERIFY_SSL" in str(exc_info.value)

    with pytest.raises(ConfigError) as range_exc_info:
        load_service_configs(
            {
                "KEYCLOAK_URL": "https://kc.example.com",
                "KEYCLOAK_REALM": "docmesh",
                "KEYCLOAK_CLIENT_ID": "backend",
                "KEYCLOAK_CLIENT_SECRET": "client-secret",
                "POSTGRES_HOST": "db.example.com",
                "POSTGRES_DB": "app",
                "POSTGRES_USER": "user",
                "POSTGRES_PASSWORD": "password",
                "SQLITE_PATH": ":memory:",
                "POSTGRES_POOL_SIZE": "0",
                "MINIO_ENDPOINT": "minio.example.com:9000",
                "MINIO_ACCESS_KEY": "minio-access",
                "MINIO_SECRET_KEY": "minio-secret",
                "MILVUS_URI": "http://milvus.example.com:19530",
                "OLLAMA_HOST": "http://ollama.example.com:11434",
                "LANGFUSE_HOST": "https://langfuse.example.com",
                "LANGFUSE_PUBLIC_KEY": "public-key",
                "LANGFUSE_SECRET_KEY": "secret-key",
                "NATS_SERVERS": "nats://n1:4222",
            }
        )

    assert "POSTGRES_POOL_SIZE" in str(range_exc_info.value)


def test_keycloak_confidential_client_requires_client_secret():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs(
            {
                "KEYCLOAK_URL": "https://kc.example.com",
                "KEYCLOAK_REALM": "docmesh",
                "KEYCLOAK_CLIENT_ID": "backend",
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
                "NATS_SERVERS": "nats://n1:4222",
            }
        )

    assert "KEYCLOAK_CLIENT_SECRET" in str(exc_info.value)


def test_keycloak_public_client_allows_missing_client_secret():
    settings = load_service_configs(
        {
            "KEYCLOAK_URL": "https://kc.example.com",
            "KEYCLOAK_REALM": "docmesh",
            "KEYCLOAK_CLIENT_ID": "backend",
            "KEYCLOAK_CLIENT_PUBLIC": "true",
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
            "NATS_SERVERS": "nats://n1:4222",
        }
    )

    assert settings.keycloak.client_public is True
    assert settings.keycloak.client_secret is None


def test_keycloak_defaults_to_password_grant_without_requiring_credentials_at_settings_load_time():
    settings = load_service_configs(
        {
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
            "LANGFUSE_ENABLED": "false",
            "NATS_SERVERS": "nats://n1:4222",
        }
    )

    assert settings.keycloak.token_grant_type == "password"
    assert settings.keycloak.token_username is None
    assert settings.keycloak.token_password is None


def test_keycloak_provisioning_requires_single_admin_auth_mode():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs(
            {
                "KEYCLOAK_URL": "https://kc.example.com",
                "KEYCLOAK_REALM": "docmesh",
                "KEYCLOAK_CLIENT_ID": "backend",
                "KEYCLOAK_CLIENT_SECRET": "client-secret",
                "KEYCLOAK_PROVISIONING_ENABLED": "true",
                "KEYCLOAK_ADMIN_CLIENT_SECRET": "secret",
                "KEYCLOAK_ADMIN_USERNAME": "admin",
                "KEYCLOAK_ADMIN_PASSWORD": "password",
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
                "NATS_SERVERS": "nats://n1:4222",
            }
        )

    assert "KEYCLOAK" in str(exc_info.value)
    assert "single admin auth mode" in str(exc_info.value)


def test_langfuse_disabled_makes_credentials_optional():
    settings = load_service_configs(
        {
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
            "LANGFUSE_ENABLED": "false",
            "NATS_SERVERS": "nats://n1:4222",
        }
    )

    assert settings.langfuse.enabled is False
    assert settings.langfuse.host is None
    assert settings.langfuse.secret_key is None


def test_load_settings_supports_sqlite_without_postgres_configuration():
    settings = load_service_configs(
        {
            "KEYCLOAK_URL": "https://kc.example.com",
            "KEYCLOAK_REALM": "docmesh",
            "KEYCLOAK_CLIENT_ID": "backend",
            "KEYCLOAK_CLIENT_SECRET": "client-secret",
            "SQLITE_PATH": ":memory:",
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "minio-access",
            "MINIO_SECRET_KEY": "minio-secret",
            "MILVUS_URI": "http://milvus.example.com:19530",
            "OLLAMA_HOST": "http://ollama.example.com:11434",
            "LANGFUSE_ENABLED": "false",
            "NATS_SERVERS": "nats://n1:4222",
        },
        services={"sqlite"},
    )

    assert settings.postgres is None
    assert isinstance(settings.sqlite, SqliteConfig)
    assert settings.sqlite.path == ":memory:"
    assert settings.sqlite.readonly is False
    assert settings.sqlite.enable_wal is False
    assert settings.sqlite.busy_timeout_ms == 5000


def test_load_settings_can_limit_validation_to_selected_services():
    settings = load_service_configs(
        {
            "DOCMESH_ENV": "integration",
            "NATS_SERVERS": "nats://n1:4222",
        },
        services={"nats"},
    )

    assert settings.common.env == "integration"
    assert settings.nats is not None
    assert settings.nats.servers == ["nats://n1:4222"]
    assert settings.keycloak is None
    assert settings.postgres is None
    assert settings.sqlite is None
    assert settings.minio is None
    assert settings.milvus is None
    assert settings.ollama is None
    assert settings.langfuse is None


def test_load_settings_skips_cross_service_defaults_for_unselected_services():
    settings = load_service_configs(
        {
            "DOCMESH_ENV": "production",
            "LANGFUSE_ENABLED": "false",
        },
        services={"langfuse"},
    )

    assert settings.common.env == "production"
    assert settings.langfuse is not None
    assert settings.langfuse.enabled is False
    assert settings.langfuse.environment == "production"
    assert settings.keycloak is None


def test_load_settings_parses_sqlite_boolean_and_range_fields():
    settings = load_service_configs(
        {
            "KEYCLOAK_URL": "https://kc.example.com",
            "KEYCLOAK_REALM": "docmesh",
            "KEYCLOAK_CLIENT_ID": "backend",
            "KEYCLOAK_CLIENT_SECRET": "client-secret",
            "SQLITE_PATH": "./var/app.db",
            "SQLITE_READONLY": "true",
            "SQLITE_ENABLE_WAL": "true",
            "SQLITE_BUSY_TIMEOUT_MS": "2500",
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "minio-access",
            "MINIO_SECRET_KEY": "minio-secret",
            "MILVUS_URI": "http://milvus.example.com:19530",
            "OLLAMA_HOST": "http://ollama.example.com:11434",
            "LANGFUSE_ENABLED": "false",
            "NATS_SERVERS": "nats://n1:4222",
        },
        services={"sqlite"},
    )

    assert settings.sqlite is not None
    assert settings.sqlite.readonly is True
    assert settings.sqlite.enable_wal is True
    assert settings.sqlite.busy_timeout_ms == 2500


def test_load_settings_rejects_invalid_sqlite_values():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs(
            {
                "KEYCLOAK_URL": "https://kc.example.com",
                "KEYCLOAK_REALM": "docmesh",
                "KEYCLOAK_CLIENT_ID": "backend",
                "KEYCLOAK_CLIENT_SECRET": "client-secret",
                "SQLITE_PATH": "./var/app.db",
                "SQLITE_READONLY": "sometimes",
                "MINIO_ENDPOINT": "minio.example.com:9000",
                "MINIO_ACCESS_KEY": "minio-access",
                "MINIO_SECRET_KEY": "minio-secret",
                "MILVUS_URI": "http://milvus.example.com:19530",
                "OLLAMA_HOST": "http://ollama.example.com:11434",
                "LANGFUSE_ENABLED": "false",
                "NATS_SERVERS": "nats://n1:4222",
            },
            services={"sqlite"},
        )

    assert "SQLITE_READONLY" in str(exc_info.value)

    with pytest.raises(ConfigError) as range_exc_info:
        load_service_configs(
            {
                "KEYCLOAK_URL": "https://kc.example.com",
                "KEYCLOAK_REALM": "docmesh",
                "KEYCLOAK_CLIENT_ID": "backend",
                "KEYCLOAK_CLIENT_SECRET": "client-secret",
                "SQLITE_PATH": "./var/app.db",
                "SQLITE_BUSY_TIMEOUT_MS": "-1",
                "MINIO_ENDPOINT": "minio.example.com:9000",
                "MINIO_ACCESS_KEY": "minio-access",
                "MINIO_SECRET_KEY": "minio-secret",
                "MILVUS_URI": "http://milvus.example.com:19530",
                "OLLAMA_HOST": "http://ollama.example.com:11434",
                "LANGFUSE_ENABLED": "false",
                "NATS_SERVERS": "nats://n1:4222",
            },
            services={"sqlite"},
        )

    assert "SQLITE_BUSY_TIMEOUT_MS" in str(range_exc_info.value)


def test_nats_allows_only_single_authentication_mode():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs(
            {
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
                "NATS_SERVERS": "nats://n1:4222",
                "NATS_USER": "user",
                "NATS_PASSWORD": "password",
                "NATS_TOKEN": "token",
            }
        )

    assert "NATS" in str(exc_info.value)
    assert "single authentication mode" in str(exc_info.value)


def test_ssl_verification_cannot_be_disabled_in_production():
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs(
            {
                "DOCMESH_ENV": "production",
                "KEYCLOAK_URL": "https://kc.example.com",
                "KEYCLOAK_REALM": "docmesh",
                "KEYCLOAK_CLIENT_ID": "backend",
                "KEYCLOAK_CLIENT_SECRET": "client-secret",
                "KEYCLOAK_VERIFY_SSL": "false",
                "POSTGRES_HOST": "db.example.com",
                "POSTGRES_DB": "app",
                "POSTGRES_USER": "user",
                "POSTGRES_PASSWORD": "password",
                "SQLITE_PATH": ":memory:",
                "MINIO_ENDPOINT": "minio.example.com:9000",
                "MINIO_ACCESS_KEY": "minio-access",
                "MINIO_SECRET_KEY": "minio-secret",
                "MINIO_SECURE": "false",
                "MILVUS_URI": "http://milvus.example.com:19530",
                "MILVUS_SECURE": "false",
                "OLLAMA_HOST": "http://ollama.example.com:11434",
                "LANGFUSE_HOST": "https://langfuse.example.com",
                "LANGFUSE_PUBLIC_KEY": "public-key",
                "LANGFUSE_SECRET_KEY": "secret-key",
                "NATS_SERVERS": "nats://n1:4222",
            }
        )

    assert "production" in str(exc_info.value)
    assert "SSL verification" in str(exc_info.value)


def test_config_classes_are_backed_by_pydantic_settings():
    assert issubclass(KeycloakConfig, BaseSettings)
    assert issubclass(PostgresConfig, BaseSettings)
    assert issubclass(SqliteConfig, BaseSettings)
    assert issubclass(LangfuseConfig, BaseSettings)
    assert issubclass(NatsConfig, BaseSettings)


def test_service_configs_use_settings_config_prefixes_instead_of_validation_aliases(monkeypatch: pytest.MonkeyPatch):
    assert KeycloakConfig.model_config.get("env_prefix") == "KEYCLOAK_"
    assert PostgresConfig.model_config.get("env_prefix") == "POSTGRES_"
    assert SqliteConfig.model_config.get("env_prefix") == "SQLITE_"
    assert LangfuseConfig.model_config.get("env_prefix") == "LANGFUSE_"
    assert NatsConfig.model_config.get("env_prefix") == "NATS_"
    assert KeycloakConfig.model_fields["url"].validation_alias is None
    assert KeycloakConfig.model_fields["realm"].validation_alias is None
    assert KeycloakConfig.model_fields["client_id"].validation_alias is None

    monkeypatch.setenv("KEYCLOAK_URL", "https://kc.example.com")
    monkeypatch.setenv("KEYCLOAK_REALM", "docmesh")
    monkeypatch.setenv("KEYCLOAK_CLIENT_ID", "backend")
    monkeypatch.setenv("KEYCLOAK_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("KEYCLOAK_CLIENT_REDIRECT_URIS", "https://app.example.com/callback, https://admin.example.com/callback")

    config = KeycloakConfig()

    assert config.url == "https://kc.example.com"
    assert config.realm == "docmesh"
    assert config.client_id == "backend"
    assert config.client_redirect_uris == [
        "https://app.example.com/callback",
        "https://admin.example.com/callback",
    ]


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


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgresql://user:secret@db.example.com:5432/app?password=hunter2&token=abcd", "postgresql://user:***@db.example.com:5432/app?password=%2A%2A%2A&token=%2A%2A%2A"),
        ("plain-secret-value", "***"),
        ("https://api.example.com?apikey=abcdef", "https://api.example.com?apikey=%2A%2A%2A"),
    ],
)
def test_mask_sensitive_value_hides_secrets(raw: str, expected: str):
    assert mask_sensitive_value(raw) == expected
