from __future__ import annotations

import pytest

from docmesh_py_core import config
from docmesh_py_core.settings import (
    CommonConfig,
    KeycloakConfig,
    LangfuseConfig,
    MilvusConfig,
    MinioConfig,
    NatsConfig,
    OllamaConfig,
    PostgresConfig,
    SERVICE_CONFIG_TYPES,
    SqliteConfig,
)
from docmesh_py_core.runtime_plan import Service


pytestmark = [pytest.mark.unit]


@pytest.mark.parametrize(
    ("service", "config_type"),
    [
        (Service.KEYCLOAK, KeycloakConfig),
        (Service.POSTGRES, PostgresConfig),
        (Service.SQLITE, SqliteConfig),
        (Service.MINIO, MinioConfig),
        (Service.MILVUS, MilvusConfig),
        (Service.OLLAMA, OllamaConfig),
        (Service.LANGFUSE, LangfuseConfig),
        (Service.NATS, NatsConfig),
    ],
)
def test_settings_module_owns_service_config_types(service, config_type):
    assert SERVICE_CONFIG_TYPES[service] is config_type
    assert getattr(config, config_type.__name__) is config_type


def test_settings_models_load_directly_from_process_environment(monkeypatch):
    monkeypatch.setenv("DOCMESH_ENV", "test")
    monkeypatch.setenv("SQLITE_PATH", ":memory:")

    assert CommonConfig().env == "test"
    assert SqliteConfig().path == ":memory:"
