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


def test_close_service_clients_closes_only_clients_that_support_close():
    closable = Mock()
    closable.close = Mock()
    non_closable = object()

    close_service_clients([closable, non_closable, None])

    closable.close.assert_called_once_with()


def test_close_service_clients_aggregates_failures_after_attempting_every_client_close():
    broken = Mock()
    broken.close.side_effect = RuntimeError("first close failed")
    closable = Mock()

    with pytest.raises(ServiceCloseError) as exc_info:
        close_service_clients([broken, closable])

    closable.close.assert_called_once_with()
    assert len(exc_info.value.failures) == 1
    assert exc_info.value.failures[0].client is broken


def test_service_bundle_does_not_retry_cleanup_after_aggregated_close_failure():
    broken_client = Mock()
    broken_client.close.side_effect = RuntimeError("close failed")
    bundle = ServiceBundle(
        configs=_sqlite_settings(),
        clients={
            "sqlite": ServiceClientWrapper(
                client=broken_client,
                service_name="sqlite",
                healthcheck=Mock(),
            )
        },
        selected_services=frozenset({"sqlite"}),
    )

    with pytest.raises(ServiceCloseError):
        bundle.close()

    bundle.close()
    broken_client.close.assert_called_once_with()


def test_service_container_protocol_exposes_minimal_consumer_runtime_contract():
    wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    bundle = ServiceBundle(
        configs=_sqlite_settings(),
        clients={"sqlite": wrapper},
        selected_services=frozenset({"sqlite"}),
    )
    runtime = ServiceRuntime(
        configs=_sqlite_settings(),
        clients={"sqlite": wrapper},
        selected_services=frozenset({"sqlite"}),
    )

    assert isinstance(bundle, ServiceContainerProtocol)
    assert isinstance(runtime, ServiceContainerProtocol)
    assert bundle.get_client("SQLITE") is wrapper
    assert runtime.get_client("sqlite") is wrapper
    with pytest.raises(ConfigError):
        bundle.get_client("postgres")


def test_service_bundle_context_manager_closes_clients():
    wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())

    with assemble_services(
        {"SQLITE_PATH": ":memory:"},
        services={"sqlite"},
        required={"sqlite"},
        factory_overrides={Service.SQLITE: Mock(return_value=wrapper)},
    ) as bundle:
        assert bundle.clients["sqlite"] is wrapper

    wrapper.client.close.assert_called_once_with()


@pytest.mark.asyncio
async def test_async_close_service_clients_awaits_async_close_and_aggregates_errors():
    sync_client = Mock()
    async_client = Mock()
    async_client.close = AsyncMock(side_effect=RuntimeError("async close failed"))
    broken_client = Mock()
    broken_client.close.side_effect = ValueError("sync close failed")

    with pytest.raises(ServiceCloseError) as exc_info:
        await async_close_service_clients([broken_client, async_client, sync_client])

    sync_client.close.assert_called_once_with()
    async_client.close.assert_awaited_once_with()
    assert len(exc_info.value.failures) == 2
