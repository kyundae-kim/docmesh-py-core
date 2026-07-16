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


def test_close_service_clients_closes_only_clients_that_support_close():
    closable = Mock()
    closable.close = Mock()
    non_closable = object()

    close_service_clients([closable, non_closable, None])

    closable.close.assert_called_once_with()


def test_create_postgres_and_minio_clients_are_lazy_wrapped():
    fake_postgres_client = Mock(name="postgres-client")
    fake_minio_client = Mock(name="minio-client")
    postgres_ctor = Mock(return_value=fake_postgres_client)
    minio_ctor = Mock(return_value=fake_minio_client)

    settings = _settings()
    postgres_client = create_postgres_client(settings.postgres, client_factory=postgres_ctor)
    minio_client = create_minio_client(settings.minio, client_factory=minio_ctor)

    assert isinstance(postgres_client, ServiceClientWrapper)
    assert isinstance(minio_client, ServiceClientWrapper)
    assert postgres_client.client is fake_postgres_client
    assert minio_client.client is fake_minio_client
    postgres_ctor.assert_called_once()
    minio_ctor.assert_called_once_with(
        settings.minio.endpoint,
        access_key=settings.minio.access_key,
        secret_key=settings.minio.secret_key,
        secure=settings.minio.secure,
        region=settings.minio.region,
        cert_check=settings.minio.secure,
    )


def test_create_keycloak_nats_and_langfuse_clients_use_service_specific_constructors():
    fake_keycloak_client = Mock(name="keycloak-client")
    fake_langfuse_client = Mock(name="langfuse-client")
    keycloak_ctor = Mock(return_value=fake_keycloak_client)
    langfuse_ctor = Mock(return_value=fake_langfuse_client)

    settings = _settings()
    keycloak_client = create_keycloak_client(settings.keycloak, client_factory=keycloak_ctor)
    nats_client = create_nats_client(settings.nats)
    langfuse_client = create_langfuse_client(settings.langfuse, client_factory=langfuse_ctor)

    assert isinstance(keycloak_client, ServiceClientWrapper)
    assert isinstance(nats_client, NatsConnectionBuilder)
    assert isinstance(langfuse_client, ServiceClientWrapper)
    assert keycloak_client.client is fake_keycloak_client
    assert langfuse_client.client is fake_langfuse_client
    keycloak_ctor.assert_called_once_with(settings.keycloak)
    assert nats_client.servers == ["nats://n1:4222"]
    assert nats_client.name == "docmesh-py-core"


def test_create_langfuse_client_returns_none_when_disabled():
    settings = load_service_configs(
        {
            "KEYCLOAK_URL": "https://kc.example.com",
            "KEYCLOAK_REALM": "docmesh",
            "KEYCLOAK_CLIENT_ID": "backend",
            "KEYCLOAK_CLIENT_SECRET": "client-secret",
            "LANGFUSE_ENABLED": "false",
            "NATS_SERVERS": "nats://n1:4222",
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "minio-access",
            "MINIO_SECRET_KEY": "minio-secret",
            "MILVUS_URI": "http://milvus.example.com:19530",
            "OLLAMA_HOST": "http://ollama.example.com:11434",
        },
        services={"langfuse", "keycloak", "minio", "milvus", "ollama", "nats"},
    )

    assert create_langfuse_client(settings.langfuse) is None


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


def test_create_postgres_client_builds_expected_sqlalchemy_url():
    postgres_ctor = Mock(return_value=Mock(name="postgres-engine"))

    settings = _settings()
    create_postgres_client(settings.postgres, client_factory=postgres_ctor)

    postgres_url = postgres_ctor.call_args.args[0]
    assert isinstance(postgres_url, URL)
    assert postgres_url.render_as_string(hide_password=True) == "postgresql+psycopg://docmesh:***@db.example.com:5432/app"


def test_create_postgres_client_merges_engine_options_over_defaults():
    postgres_ctor = Mock(return_value=Mock(name="postgres-engine"))

    create_postgres_client(
        _settings().postgres,
        client_factory=postgres_ctor,
        engine_options={
            "pool_pre_ping": True,
            "pool_size": 9,
            "connect_args": {"application_name": "dms"},
        },
    )

    assert postgres_ctor.call_args.kwargs["pool_pre_ping"] is True
    assert postgres_ctor.call_args.kwargs["pool_size"] == 9
    assert postgres_ctor.call_args.kwargs["max_overflow"] == 10
    assert postgres_ctor.call_args.kwargs["connect_args"] == {
        "connect_timeout": 10,
        "sslmode": "prefer",
        "application_name": "dms",
    }


def test_create_sqlite_client_merges_engine_and_connect_options():
    sqlite_engine = Mock(name="sqlite-engine")
    sqlite_ctor = Mock(return_value=sqlite_engine)
    create_sqlite_client(
        _sqlite_settings().sqlite,
        client_factory=sqlite_ctor,
        configure_engine=Mock(),
        engine_options={
            "echo": True,
            "connect_args": {"check_same_thread": True},
        },
    )

    assert sqlite_ctor.call_args.kwargs == {
        "echo": True,
        "connect_args": {"timeout": 5.0, "check_same_thread": True},
    }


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


def test_assemble_services_builds_typed_lifecycle_bundle(monkeypatch):
    sqlite_wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    minio_wrapper = ServiceClientWrapper(client=Mock(), service_name="minio", healthcheck=Mock())
    monkeypatch.setattr("docmesh_py_core.factories.create_sqlite_client", Mock(return_value=sqlite_wrapper))
    monkeypatch.setattr("docmesh_py_core.factories.create_minio_client", Mock(return_value=minio_wrapper))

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


def test_service_bundle_context_manager_closes_clients(monkeypatch):
    wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    monkeypatch.setattr("docmesh_py_core.factories.create_sqlite_client", Mock(return_value=wrapper))

    with assemble_services(
        {"SQLITE_PATH": ":memory:"},
        services={"sqlite"},
        required={"sqlite"},
    ) as bundle:
        assert bundle.clients["sqlite"] is wrapper

    wrapper.client.close.assert_called_once_with()


def test_service_bundle_and_assembly_are_public_package_exports():
    import docmesh_py_core as package_root

    assert package_root.ServiceBundle is ServiceBundle
    assert package_root.assemble_services is assemble_services
    assert package_root.ServiceRuntime is ServiceRuntime
    assert package_root.ServiceContainerProtocol is ServiceContainerProtocol
    assert package_root.ServiceCloseError is ServiceCloseError
    assert package_root.assemble_service_runtime is assemble_service_runtime
    assert package_root.async_close_service_clients is async_close_service_clients


def test_create_service_specific_default_clients():
    fake_milvus_client = Mock(name="milvus-client")
    fake_ollama_client = Mock(name="ollama-client")
    milvus_ctor = Mock(return_value=fake_milvus_client)
    ollama_ctor = Mock(return_value=fake_ollama_client)

    settings = _settings()
    milvus_client = create_milvus_client(settings.milvus, client_factory=milvus_ctor)
    ollama_client = create_ollama_client(settings.ollama, client_factory=ollama_ctor)

    assert isinstance(milvus_client, ServiceClientWrapper)
    assert isinstance(ollama_client, ServiceClientWrapper)
    assert milvus_client.client is fake_milvus_client
    assert ollama_client.client is fake_ollama_client


def test_service_factories_preserve_runtime_defaults_not_accepted_by_sdk_constructors():
    settings = _settings()
    settings.minio.bucket = "documents"
    settings.minio.request_timeout_seconds = 17
    settings.minio.max_retries = 4
    settings.milvus.collection = "chunks"
    settings.milvus.connect_timeout_seconds = 8
    settings.milvus.max_retries = 5
    settings.milvus.secure = True
    settings.ollama.generation_model = "generation"
    settings.ollama.embedding_model = "embedding"
    settings.ollama.max_retries = 6

    minio = create_minio_client(settings.minio, client_factory=Mock(return_value=Mock()))
    milvus = create_milvus_client(settings.milvus, client_factory=Mock(return_value=Mock()))
    ollama = create_ollama_client(settings.ollama, client_factory=Mock(return_value=Mock()))

    assert minio.runtime_defaults == MinioRuntimeDefaults(bucket="documents", request_timeout_seconds=17, max_retries=4)
    assert milvus.runtime_defaults == MilvusRuntimeDefaults(collection="chunks", connect_timeout_seconds=8, max_retries=5, secure=True)
    assert ollama.runtime_defaults == OllamaRuntimeDefaults(generation_model="generation", embedding_model="embedding", max_retries=6)


def test_service_factories_accept_keyword_only_client_factory_hooks():
    settings = _settings()
    keycloak_factory = Mock(return_value=Mock(fetch_access_token=Mock()))
    minio_factory = Mock(return_value=Mock(list_buckets=Mock()))
    milvus_factory = Mock(return_value=Mock(list_collections=Mock()))
    ollama_factory = Mock(return_value=Mock(ps=Mock()))
    langfuse_factory = Mock(return_value=Mock(auth_check=Mock(), flush=Mock()))
    engine_factory = Mock(return_value=Mock(dispose=Mock()))
    connect_factory = AsyncMock()

    assert create_keycloak_client(settings.keycloak, client_factory=keycloak_factory).client is keycloak_factory.return_value
    assert create_postgres_client(settings.postgres, client_factory=engine_factory).client is engine_factory.return_value
    assert create_sqlite_client(settings.sqlite, client_factory=engine_factory, configure_engine=lambda *_: None).client is engine_factory.return_value
    assert create_minio_client(settings.minio, client_factory=minio_factory).client is minio_factory.return_value
    assert create_milvus_client(settings.milvus, client_factory=milvus_factory).client is milvus_factory.return_value
    assert create_ollama_client(settings.ollama, client_factory=ollama_factory).client is ollama_factory.return_value
    assert create_langfuse_client(settings.langfuse, client_factory=langfuse_factory).client is langfuse_factory.return_value
    assert create_nats_client(settings.nats, connect_factory=connect_factory)._connect_fn is connect_factory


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


def test_create_nats_client_preserves_connection_defaults():
    builder = create_nats_client(_settings().nats)

    assert builder.servers == ["nats://n1:4222"]
    assert builder.name == "docmesh-py-core"
    assert builder.connect_timeout_seconds == 10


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


@pytest.mark.asyncio
async def test_assemble_service_runtime_supports_nats_and_async_context_cleanup(monkeypatch):
    sqlite_wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    nats_builder = Mock(spec=NatsConnectionBuilder)
    nats_builder.check = AsyncMock(return_value=None)
    nats_builder.close = AsyncMock(return_value=None)
    monkeypatch.setattr("docmesh_py_core.factories.create_sqlite_client", Mock(return_value=sqlite_wrapper))
    monkeypatch.setattr("docmesh_py_core.factories.create_nats_client", Mock(return_value=nats_builder))

    async with await assemble_service_runtime(
        {"SQLITE_PATH": ":memory:", "NATS_SERVERS": "nats://n1:4222"},
        plan=RuntimePlan(
            services=(Service.SQLITE.required(), Service.NATS.required()),
            healthcheck=HealthcheckPolicy(on_startup=True),
        ),
    ) as runtime:
        assert isinstance(runtime, ServiceRuntime)
        assert runtime.require("sqlite") is sqlite_wrapper
        assert runtime.require("nats") is nats_builder

    nats_builder.check.assert_awaited_once_with()
    nats_builder.close.assert_awaited_once_with()
    sqlite_wrapper.client.close.assert_called_once_with()


@pytest.mark.asyncio
async def test_assemble_service_runtime_rolls_back_when_factory_creation_fails(monkeypatch):
    sqlite_wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    monkeypatch.setattr("docmesh_py_core.factories.create_sqlite_client", Mock(return_value=sqlite_wrapper))
    monkeypatch.setattr("docmesh_py_core.factories.create_nats_client", Mock(side_effect=RuntimeError("creation failed")))

    with pytest.raises(RuntimeError, match="creation failed"):
        await assemble_service_runtime(
            {"SQLITE_PATH": ":memory:", "NATS_SERVERS": "nats://n1:4222"},
            plan=RuntimePlan(services=(Service.SQLITE, Service.NATS)),
        )

    sqlite_wrapper.client.close.assert_called_once_with()
