from __future__ import annotations

import inspect
import docmesh_py_core as package_root
import docmesh_py_core.config_diagnostics as config_diagnostics
import pytest

from docmesh_py_core.config import (
    CommonConfig,
    ConfigError,
    ConfigIssue,
    KeycloakConfig,
    diagnose_services as runtime_diagnose_services,
    require_minio_bucket,
    validate_service_requirements,
    validate_runtime_security,
)


from docmesh_py_core.runtime_plan import RuntimePlan, Service


from docmesh_py_core.security import mask_sensitive_value
from test_docmesh_py_core.conftest import (
    build_settings,
    diagnose_test_services as diagnose_services,
    load_test_available_service_configs as load_available_service_configs,
    load_test_service_configs as load_service_configs,
    load_test_service_configs as _runtime_load_service_configs,
)


pytestmark = [pytest.mark.unit]


def test_config_diagnostics_does_not_access_os_environ_directly():
    source = inspect.getsource(config_diagnostics)

    assert "import os" not in source
    assert "os.environ" not in source


def test_config_issue_serializes_its_public_fields():
    issue = ConfigIssue(
        service="postgres",
        env_key="POSTGRES_HOST",
        reason="missing",
        error_type="missing",
        remediation="Set POSTGRES_HOST",
    )

    assert issue.to_dict() == {
        "service": "postgres",
        "env_key": "POSTGRES_HOST",
        "reason": "missing",
        "error_type": "missing",
        "remediation": "Set POSTGRES_HOST",
    }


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
    assert package_root.diagnose_services is runtime_diagnose_services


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


def test_validate_runtime_security_rejects_disabled_ssl_in_production():
    common = build_settings(CommonConfig, {"DOCMESH_ENV": "production"})
    keycloak = build_settings(
        KeycloakConfig,
        {
            "KEYCLOAK_URL": "https://kc.example.com",
            "KEYCLOAK_REALM": "docmesh",
            "KEYCLOAK_CLIENT_ID": "backend",
            "KEYCLOAK_CLIENT_SECRET": "secret",
            "KEYCLOAK_VERIFY_SSL": "false",
        },
    )

    with pytest.raises(ConfigError) as exc_info:
        validate_runtime_security(common, keycloak=keycloak)

    assert "SSL verification" in str(exc_info.value)


@pytest.mark.parametrize(
    ("service", "env", "expected_env_key"),
    (
        (
            "minio",
            {
                "MINIO_ENDPOINT": "minio.example.com:9000",
                "MINIO_ACCESS_KEY": "access",
                "MINIO_SECRET_KEY": "secret",
                "MINIO_SECURE": "true",
                "MINIO_CERT_CHECK": "false",
            },
            "MINIO_CERT_CHECK",
        ),
        (
            "ollama",
            {
                "OLLAMA_HOST": "https://ollama.example.com",
                "OLLAMA_VERIFY_SSL": "false",
            },
            "OLLAMA_VERIFY_SSL",
        ),
    ),
)
def test_sdk_tls_extension_options_cannot_disable_verification_in_production(
    service: str,
    env: dict[str, str],
    expected_env_key: str,
):
    with pytest.raises(ConfigError) as exc_info:
        load_service_configs(
            {"DOCMESH_ENV": "production", **env},
            services={service},
        )

    assert exc_info.value.issues[0].env_key == expected_env_key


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
