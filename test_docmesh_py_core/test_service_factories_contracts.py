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


def test_create_nats_client_preserves_connection_defaults():
    builder = create_nats_client(_settings().nats)

    assert builder.servers == ["nats://n1:4222"]
    assert builder.name == "docmesh-py-core"
    assert builder.connect_timeout_seconds == 10
