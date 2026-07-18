from __future__ import annotations

from contextlib import contextmanager
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, Mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
from pydantic import ValidationError

from docmesh_py_core.config import (
    CommonConfig,
    KeycloakConfig,
    KeycloakDiscoveryConfig,
    LangfuseConfig,
    MilvusConfig,
    MinioConfig,
    NatsConfig,
    OllamaConfig,
    PostgresConfig,
    SqliteConfig,
    load_service_configs as _runtime_load_service_configs,
)
from docmesh_py_core.config_diagnostics import diagnose_services as _runtime_diagnose_services
from docmesh_py_core.config_loading import (
    load_available_service_configs as _runtime_load_available_service_configs,
)
from docmesh_py_core.service_assembly import (
    assemble_service_runtime as _runtime_assemble_service_runtime,
    assemble_services as _runtime_assemble_services,
)
from pydantic_settings import SettingsConfigDict

INTEGRATION_ENV_NAME = "integration"
DOCMESH_ENV_PREFIXES = (
    "DOCMESH_",
    "KEYCLOAK_",
    "POSTGRES_",
    "SQLITE_",
    "MINIO_",
    "MILVUS_",
    "OLLAMA_",
    "LANGFUSE_",
    "NATS_",
)
REQUIRED_SERVICE_ENV_KEYS = {
    "postgres": (("POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"),),
    "sqlite": (("SQLITE_PATH",),),
    "minio": (("MINIO_ENDPOINT", "MINIO_ACCESS_KEY", "MINIO_SECRET_KEY"),),
    "milvus": (("MILVUS_URI",),),
    "ollama": (("OLLAMA_HOST",),),
    "langfuse": (("LANGFUSE_ENABLED", "LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"),),
    "nats": (("NATS_SERVERS",),),
}


def parse_env_file(path: Path) -> dict[str, str]:
    parsed: dict[str, str] = {}
    if not path.exists():
        return parsed

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if value and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        parsed[key] = value
    return parsed


def _stringify_env_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return ",".join(str(item) for item in value)
    return str(value)


def integration_common_config() -> CommonConfig:
    env = base_integration_env()
    env.update(parse_env_file(ROOT / 'env' / 'integration.env'))
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env)
        return CommonIntegrationConfig()


class CommonIntegrationConfig(CommonConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='DOCMESH_', env_file='env/integration.env')


class KeycloakIntegrationDiscoveryConfig(KeycloakDiscoveryConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='KEYCLOAK_', env_file='env/integration.env')


class KeycloakIntegrationConfig(KeycloakConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='KEYCLOAK_', env_file='env/integration.env')


class PostgresIntegrationConfig(PostgresConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='POSTGRES_', env_file='env/integration.env')


class SqliteIntegrationConfig(SqliteConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='SQLITE_', env_file='env/integration.env')


class MinioIntegrationConfig(MinioConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='MINIO_', env_file='env/integration.env')


class MilvusIntegrationConfig(MilvusConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='MILVUS_', env_file='env/integration.env')


class OllamaIntegrationConfig(OllamaConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='OLLAMA_', env_file='env/integration.env')


class LangfuseIntegrationConfig(LangfuseConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='LANGFUSE_', env_file='env/integration.env')


class NatsIntegrationConfig(NatsConfig):
    model_config = SettingsConfigDict(case_sensitive=False, env_prefix='NATS_', env_file='env/integration.env')


INTEGRATION_SERVICE_CONFIG_CLASSES = {
    'keycloak': KeycloakIntegrationConfig,
    'postgres': PostgresIntegrationConfig,
    'sqlite': SqliteIntegrationConfig,
    'minio': MinioIntegrationConfig,
    'milvus': MilvusIntegrationConfig,
    'ollama': OllamaIntegrationConfig,
    'langfuse': LangfuseIntegrationConfig,
    'nats': NatsIntegrationConfig,
}


def base_integration_env() -> dict[str, str]:
    return {
        "DOCMESH_ENV": INTEGRATION_ENV_NAME,
        "DOCMESH_HEALTHCHECK_ENABLED": "true",
        "KEYCLOAK_URL": "https://kc.invalid",
        "KEYCLOAK_REALM": "docmesh",
        "KEYCLOAK_CLIENT_ID": "docmesh-client",
        "KEYCLOAK_CLIENT_SECRET": "placeholder-secret",
        "KEYCLOAK_VERIFY_SSL": "true",
        "POSTGRES_HOST": "localhost",
        "POSTGRES_PORT": "5432",
        "POSTGRES_DB": "docmesh",
        "POSTGRES_USER": "docmesh",
        "POSTGRES_PASSWORD": "placeholder-password",
        "POSTGRES_SSLMODE": "prefer",
        "SQLITE_PATH": ":memory:",
        "MINIO_ENDPOINT": "localhost:9000",
        "MINIO_ACCESS_KEY": "placeholder-access-key",
        "MINIO_SECRET_KEY": "placeholder-secret-key",
        "MINIO_SECURE": "false",
        "MILVUS_URI": "http://localhost:19530",
        "OLLAMA_HOST": "http://localhost:11434",
        "LANGFUSE_ENABLED": "false",
        "NATS_SERVERS": "nats://localhost:4222",
    }


def integration_service_env(service_name: str) -> dict[str, str]:
    env = base_integration_env()
    try:
        service_settings = INTEGRATION_SERVICE_CONFIG_CLASSES[service_name]()
    except ValidationError:
        pytest.skip(f"Integration service settings for {service_name} are not configured")

    service_settings_cls = type(service_settings)
    for field_name in service_settings_cls.model_fields:
        value = getattr(service_settings, field_name)
        if value is None:
            continue
        env_key = service_settings_cls.env_key(field_name)
        env[env_key] = _stringify_env_value(value)
    return env


def apply_docmesh_env(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> None:
    for env_key in tuple(os.environ):
        if env_key.startswith(DOCMESH_ENV_PREFIXES):
            monkeypatch.delenv(env_key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, _stringify_env_value(value))


def build_settings(settings_cls, env: dict[str, str] | None = None):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return settings_cls()


def load_test_service_configs(
    env: dict[str, str] | None = None,
    *,
    services: set[str] | None = None,
):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return _runtime_load_service_configs(services=services)


def load_test_available_service_configs(
    env: dict[str, str] | None = None,
    *,
    services: set[str] | None = None,
):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return _runtime_load_available_service_configs(services=services)


def diagnose_test_services(env: dict[str, str], **kwargs):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env)
        return _runtime_diagnose_services(**kwargs)


def assemble_test_services(env: dict[str, str], **kwargs):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env)
        return _runtime_assemble_services(**kwargs)


async def assemble_test_service_runtime(env: dict[str, str], **kwargs):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env)
        return await _runtime_assemble_service_runtime(**kwargs)


def complete_service_env() -> dict[str, str]:
    return {
        "KEYCLOAK_URL": "https://kc.example.com",
        "KEYCLOAK_REALM": "docmesh",
        "KEYCLOAK_CLIENT_ID": "backend",
        "KEYCLOAK_CLIENT_SECRET": "client-secret",
        "POSTGRES_HOST": "db.example.com",
        "POSTGRES_DB": "app",
        "POSTGRES_USER": "docmesh",
        "POSTGRES_PASSWORD": "secret",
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


def service_env(
    *services: str,
    overrides: dict[str, str] | None = None,
    remove: set[str] | tuple[str, ...] = (),
) -> dict[str, str]:
    """Return a fresh minimal environment mapping for selected services."""
    prefixes = tuple(f"{service.upper()}_" for service in services)
    env = {
        key: value
        for key, value in complete_service_env().items()
        if key.startswith(prefixes)
    }
    env.update(overrides or {})
    for key in remove:
        env.pop(key, None)
    return env


def keycloak_env(
    *,
    overrides: dict[str, str] | None = None,
    remove: set[str] | tuple[str, ...] = (),
) -> dict[str, str]:
    """Return a fresh Keycloak-only environment mapping."""
    return service_env("keycloak", overrides=overrides, remove=remove)


def token_response(
    access_token: str = "access-token-value",
    *,
    status_code: int = 200,
    **body_overrides: object,
) -> dict[str, object]:
    """Return a successful token endpoint response with optional body overrides."""
    body = {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": 300,
    }
    body.update(body_overrides)
    return {"status_code": status_code, "json": body}


@contextmanager
def docmesh_env_context(env: dict[str, str]):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env)
        yield env
def require_integration_environment() -> None:
    current_env = str(integration_common_config().env).strip().lower()
    if current_env != INTEGRATION_ENV_NAME:
        pytest.skip("Set DOCMESH_ENV=integration to run real-service integration tests")


def integration_service_is_configured(service_name: str) -> bool:
    try:
        service_settings = INTEGRATION_SERVICE_CONFIG_CLASSES[service_name]()
    except ValidationError:
        return False
    if service_name == "langfuse" and not service_settings.enabled:
        return False
    env = integration_service_env(service_name)
    requirement_groups = REQUIRED_SERVICE_ENV_KEYS[service_name]
    return any(all(env.get(key) for key in group) for group in requirement_groups)


def keycloak_integration_discovery_is_configured() -> bool:
    try:
        keycloak = KeycloakIntegrationDiscoveryConfig()
    except ValidationError:
        return False
    return bool(keycloak.url and keycloak.realm)


def keycloak_integration_token_is_configured() -> bool:
    try:
        keycloak = KeycloakIntegrationConfig()
    except ValidationError:
        return False
    if not keycloak_integration_discovery_is_configured() or not keycloak.client_id:
        return False
    grant_type = keycloak.token_grant_type
    if grant_type == "password":
        return bool(keycloak.token_username and keycloak.token_password)
    return bool(keycloak.client_secret)


@pytest.fixture
def mock_sqlite_engine(monkeypatch: pytest.MonkeyPatch):
    """Provide a network-free SQLAlchemy engine boundary for assembly tests."""
    from docmesh_py_core import service_factories

    connection = Mock()
    connection_context = MagicMock()
    connection_context.__enter__.return_value = connection
    engine = Mock()
    engine.connect.return_value = connection_context
    constructor = Mock(return_value=engine)
    configure = Mock()
    monkeypatch.setattr(service_factories, "create_engine", constructor)
    monkeypatch.setattr(service_factories, "_configure_sqlite_engine", configure)
    engine.test_connection = connection
    engine.test_constructor = constructor
    engine.test_configure = configure
    return engine


@pytest.fixture(autouse=True)
def clear_docmesh_environment_for_unit_tests(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("integration"):
        return
    for env_key in tuple(os.environ):
        if env_key.startswith(DOCMESH_ENV_PREFIXES):
            monkeypatch.delenv(env_key, raising=False)
