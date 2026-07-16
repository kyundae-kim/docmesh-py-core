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


def test_assemble_services_supports_factory_and_healthcheck_overrides_with_lifecycle_hook():
    wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    factory = Mock(return_value=wrapper)
    healthcheck = Mock(return_value=None)
    lifecycle_hook = Mock()

    bundle = assemble_services(
        {"SQLITE_PATH": ":memory:"},
        services={"sqlite"},
        required={"sqlite"},
        factory_overrides={"sqlite": factory},
        healthcheck_overrides={"sqlite": healthcheck},
        lifecycle_hook=lifecycle_hook,
        check_on_startup=True,
    )

    factory.assert_called_once_with(bundle.configs.require_sqlite())
    healthcheck.assert_called_once_with()
    lifecycle_hook.assert_called_once_with("sqlite", wrapper)


def test_assemble_services_normalizes_case_insensitive_override_keys():
    wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    factory = Mock(return_value=wrapper)
    healthcheck = Mock(return_value=None)

    bundle = assemble_services(
        {"SQLITE_PATH": ":memory:"},
        services={"sqlite"},
        required={"sqlite"},
        factory_overrides={"SQLITE": factory},
        healthcheck_overrides={"SQLITE": healthcheck},
        check_on_startup=True,
    )

    factory.assert_called_once_with(bundle.configs.require_sqlite())
    healthcheck.assert_called_once_with()


@pytest.mark.asyncio
async def test_assemble_service_runtime_normalizes_case_insensitive_factory_override_keys():
    wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    factory = Mock(return_value=wrapper)

    runtime = await assemble_service_runtime(
        {"SQLITE_PATH": ":memory:"},
        plan=RuntimePlan(services=(Service.SQLITE,)),
        factory_overrides={"SQLITE": factory},
    )

    factory.assert_called_once_with(runtime.configs.require_sqlite())
    await runtime.close()


def test_assemble_services_builds_typed_lifecycle_bundle():
    sqlite_wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    minio_wrapper = ServiceClientWrapper(client=Mock(), service_name="minio", healthcheck=Mock())

    bundle = assemble_services(
        {
            "SQLITE_PATH": ":memory:",
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "access",
            "MINIO_SECRET_KEY": "secret",
        },
        services={"postgres", "sqlite", "minio"},
        required={"minio"},
        one_of=({"postgres", "sqlite"},),
        factory_overrides={
            Service.SQLITE: Mock(return_value=sqlite_wrapper),
            Service.MINIO: Mock(return_value=minio_wrapper),
        },
        check_on_startup=True,
    )

    assert isinstance(bundle, ServiceBundle)
    assert bundle.selected_services == frozenset({"sqlite", "minio"})
    assert bundle.clients == {"sqlite": sqlite_wrapper, "minio": minio_wrapper}
    sqlite_wrapper.healthcheck.assert_called_once_with()
    minio_wrapper.healthcheck.assert_called_once_with()

    bundle.close()

    sqlite_wrapper.client.close.assert_called_once_with()
    minio_wrapper.client.close.assert_called_once_with()


def test_service_bundle_and_assembly_are_public_package_exports():
    import docmesh_py_core as package_root

    assert package_root.ServiceBundle is ServiceBundle
    assert package_root.assemble_services is assemble_services
    assert package_root.ServiceRuntime is ServiceRuntime
    assert package_root.ServiceContainerProtocol is ServiceContainerProtocol
    assert package_root.ServiceCloseError is ServiceCloseError
    assert package_root.assemble_service_runtime is assemble_service_runtime
    assert package_root.async_close_service_clients is async_close_service_clients


@pytest.mark.asyncio
async def test_assemble_service_runtime_supports_nats_and_async_context_cleanup():
    sqlite_wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    nats_builder = Mock(spec=NatsConnectionBuilder)
    nats_builder.check = AsyncMock(return_value=None)
    nats_builder.close = AsyncMock(return_value=None)
    async with await assemble_service_runtime(
        {"SQLITE_PATH": ":memory:", "NATS_SERVERS": "nats://n1:4222"},
        plan=RuntimePlan(
            services=(Service.SQLITE.required(), Service.NATS.required()),
            healthcheck=HealthcheckPolicy(on_startup=True),
        ),
        factory_overrides={
            Service.SQLITE: Mock(return_value=sqlite_wrapper),
            Service.NATS: Mock(return_value=nats_builder),
        },
    ) as runtime:
        assert isinstance(runtime, ServiceRuntime)
        assert runtime.require("sqlite") is sqlite_wrapper
        assert runtime.require("nats") is nats_builder

    nats_builder.check.assert_awaited_once_with()
    nats_builder.close.assert_awaited_once_with()
    sqlite_wrapper.client.close.assert_called_once_with()


@pytest.mark.asyncio
async def test_assemble_service_runtime_rolls_back_when_factory_creation_fails():
    sqlite_wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())

    with pytest.raises(RuntimeError, match="creation failed"):
        await assemble_service_runtime(
            {"SQLITE_PATH": ":memory:", "NATS_SERVERS": "nats://n1:4222"},
            plan=RuntimePlan(services=(Service.SQLITE, Service.NATS)),
            factory_overrides={
                Service.SQLITE: Mock(return_value=sqlite_wrapper),
                Service.NATS: Mock(side_effect=RuntimeError("creation failed")),
            },
        )

    sqlite_wrapper.client.close.assert_called_once_with()
