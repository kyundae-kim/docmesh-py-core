from __future__ import annotations


from typing import get_type_hints


from unittest.mock import AsyncMock, Mock


from minio import Minio


import pytest


from sqlalchemy.engine import URL, Engine


pytestmark = [pytest.mark.unit]


from docmesh_py_core.config import ConfigError, load_service_configs as _runtime_load_service_configs


from docmesh_py_core.factories import (
    NatsConnectionBuilder,
    MinioRuntimeDefaults,
    MilvusRuntimeDefaults,
    OllamaRuntimeDefaults,
    ServiceBundle,
    ServiceClientWrapper,
    ServiceClientWrapperError,
    ServiceClientProtocol,
    ServiceCloseError,
    ServiceContainerProtocol,
    ServiceRuntime,
    assemble_service_runtime,
    assemble_services,
    async_close_service_clients,
    close_service_clients,
    create_keycloak_client,
    create_langfuse_client,
    create_milvus_client,
    create_minio_client,
    create_nats_client,
    create_ollama_client,
    create_postgres_client,
    create_sqlite_client,
)


from docmesh_py_core.runtime_plan import HealthcheckPolicy, RuntimePlan, Service


from test_docmesh_py_core.conftest import apply_docmesh_env


def load_service_configs(env: dict[str, str] | None = None, *, services: set[str] | None = None):
    with pytest.MonkeyPatch.context() as monkeypatch:
        apply_docmesh_env(monkeypatch, env or {})
        return _runtime_load_service_configs(services=services)


def _sqlite_settings():
    return load_service_configs(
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


def _settings():
    return load_service_configs(
        {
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
    )


def test_service_client_wrapper_wraps_healthcheck_failures_in_standardized_error():
    broken_client = Mock(name="broken-minio-client")
    broken_client.list_buckets.side_effect = RuntimeError("password=super-secret")

    wrapped = ServiceClientWrapper(
        client=broken_client,
        service_name="minio",
        healthcheck=broken_client.list_buckets,
    )

    with pytest.raises(ServiceClientWrapperError) as exc_info:
        wrapped.check()

    assert exc_info.value.service == "minio"
    assert exc_info.value.operation == "healthcheck"
    assert exc_info.value.error_type == "runtime_error"
    assert "super-secret" not in str(exc_info.value)
    assert "***" in str(exc_info.value)


def test_database_and_minio_factories_expose_typed_wrappers():
    postgres_return = get_type_hints(create_postgres_client)["return"]
    sqlite_return = get_type_hints(create_sqlite_client)["return"]
    minio_return = get_type_hints(create_minio_client)["return"]

    assert postgres_return == ServiceClientWrapper[Engine]
    assert sqlite_return == ServiceClientWrapper[Engine]
    assert minio_return == ServiceClientWrapper[Minio]


def test_service_client_wrapper_unwraps_concrete_client_and_matches_protocol():
    client = Mock()
    wrapper = ServiceClientWrapper(client=client, service_name="test", healthcheck=Mock())
    assert wrapper.unwrap() is client
    assert isinstance(wrapper, ServiceClientProtocol)


def test_create_sqlite_client_creates_wrapper_and_healthcheck():
    fake_sqlite_client = Mock(name="sqlite-engine")
    connection = Mock()
    connection.exec_driver_sql.return_value = Mock()
    connection_context = Mock()
    connection_context.__enter__ = Mock(return_value=connection)
    connection_context.__exit__ = Mock(return_value=False)
    fake_sqlite_client.connect.return_value = connection_context
    fake_sqlite_client.dispose = Mock()

    sqlite_ctor = Mock(return_value=fake_sqlite_client)
    sqlite_client = create_sqlite_client(
        _sqlite_settings().sqlite,
        client_factory=sqlite_ctor,
        configure_engine=Mock(),
    )

    assert isinstance(sqlite_client, ServiceClientWrapper)
    assert sqlite_client.client is fake_sqlite_client
    sqlite_ctor.assert_called_once()
    sqlite_client.check()
    connection.exec_driver_sql.assert_called_once_with("SELECT 1")


@pytest.mark.asyncio
async def test_nats_connection_builder_check_uses_connect_and_flush():
    fake_connection = Mock()
    fake_connection.flush = AsyncMock()
    fake_connection.close = AsyncMock()

    builder = NatsConnectionBuilder(
        servers=["nats://n1:4222"],
        name="docmesh-py-core",
        connect_timeout_seconds=10,
        max_reconnect_attempts=5,
        _connect_fn=AsyncMock(return_value=fake_connection),
    )

    result = await builder.check()

    assert result is fake_connection
    fake_connection.flush.assert_awaited_once()
    fake_connection.close.assert_awaited_once()
