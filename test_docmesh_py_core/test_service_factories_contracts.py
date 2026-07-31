from __future__ import annotations


import inspect
from unittest.mock import Mock

import pytest
from sqlalchemy.engine import URL

import docmesh_py_core.service_factories as service_factories
from docmesh_py_core.factories import (
    NatsConnectionBuilder,
    MinioRuntimeDefaults,
    MilvusRuntimeDefaults,
    OllamaRuntimeDefaults,
    ServiceClientWrapper,
    create_keycloak_client,
    create_langfuse_client,
    create_milvus_client,
    create_minio_client,
    create_nats_client,
    create_ollama_client,
    create_postgres_client,
    create_sqlite_client,
)
from test_docmesh_py_core.conftest import (
    complete_service_env,
    load_test_service_configs,
    service_env,
)


pytestmark = [pytest.mark.unit]


@pytest.mark.parametrize(
    "factory",
    (
        create_keycloak_client,
        create_postgres_client,
        create_sqlite_client,
        create_minio_client,
        create_milvus_client,
        create_ollama_client,
        create_langfuse_client,
        create_nats_client,
    ),
)
def test_service_factory_public_signatures_exclude_test_only_hooks(factory):
    parameters = inspect.signature(factory).parameters

    assert "client_factory" not in parameters
    assert "connect_factory" not in parameters
    assert "configure_engine" not in parameters
    assert "engine_options" not in parameters


def _settings():
    return load_test_service_configs(complete_service_env())


def test_create_postgres_and_minio_clients_are_lazy_wrapped(monkeypatch: pytest.MonkeyPatch):
    fake_postgres_client = Mock(name="postgres-client")
    fake_minio_client = Mock(name="minio-client")
    postgres_ctor = Mock(return_value=fake_postgres_client)
    minio_ctor = Mock(return_value=fake_minio_client)
    monkeypatch.setattr(service_factories, "create_engine", postgres_ctor)
    monkeypatch.setattr(service_factories, "Minio", minio_ctor)

    settings = _settings()
    postgres_client = create_postgres_client(settings.require_postgres())
    minio_config = settings.require_minio()
    minio_client = create_minio_client(minio_config)

    assert isinstance(postgres_client, ServiceClientWrapper)
    assert isinstance(minio_client, ServiceClientWrapper)
    assert postgres_client.client is fake_postgres_client
    assert minio_client.client is fake_minio_client
    postgres_ctor.assert_called_once()
    minio_ctor.assert_called_once_with(
        minio_config.endpoint,
        access_key=minio_config.access_key,
        secret_key=minio_config.secret_key,
        secure=minio_config.secure,
        region=minio_config.region,
        cert_check=minio_config.secure,
    )


def test_create_keycloak_nats_and_langfuse_clients_use_service_specific_constructors(monkeypatch: pytest.MonkeyPatch):
    fake_keycloak_client = Mock(name="keycloak-client")
    fake_langfuse_client = Mock(name="langfuse-client")
    keycloak_ctor = Mock(return_value=fake_keycloak_client)
    langfuse_ctor = Mock(return_value=fake_langfuse_client)
    monkeypatch.setattr(service_factories, "KeycloakAuthService", keycloak_ctor)
    monkeypatch.setattr(service_factories, "Langfuse", langfuse_ctor)

    settings = _settings()
    keycloak_config = settings.require_keycloak()
    keycloak_client = create_keycloak_client(keycloak_config)
    nats_client = create_nats_client(settings.require_nats())
    langfuse_client = create_langfuse_client(settings.require_langfuse())

    assert isinstance(keycloak_client, ServiceClientWrapper)
    assert isinstance(nats_client, NatsConnectionBuilder)
    assert isinstance(langfuse_client, ServiceClientWrapper)
    assert keycloak_client.client is fake_keycloak_client
    assert langfuse_client.client is fake_langfuse_client
    keycloak_ctor.assert_called_once_with(
        keycloak_config,
        allowed_algorithms=("RS256",),
    )
    assert nats_client.servers == ["nats://n1:4222"]
    assert nats_client.name == "docmesh-py-core"


def test_create_langfuse_client_returns_none_when_disabled():
    settings = load_test_service_configs(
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
            "MILVUS_ENDPOINT": "http://milvus.example.com:19530",
            "OLLAMA_HOST": "http://ollama.example.com:11434",
        },
        services={"langfuse", "keycloak", "minio", "milvus", "ollama", "nats"},
    )

    assert create_langfuse_client(settings.require_langfuse()) is None


def test_create_postgres_client_builds_expected_sqlalchemy_url(monkeypatch: pytest.MonkeyPatch):
    postgres_ctor = Mock(return_value=Mock(name="postgres-engine"))
    monkeypatch.setattr(service_factories, "create_engine", postgres_ctor)

    settings = _settings()
    create_postgres_client(settings.require_postgres())

    postgres_url = postgres_ctor.call_args.args[0]
    assert isinstance(postgres_url, URL)
    assert postgres_url.render_as_string(hide_password=True) == "postgresql+psycopg://docmesh:***@db.example.com:5432/app"


def test_create_postgres_client_applies_typed_engine_options_from_environment(monkeypatch: pytest.MonkeyPatch):
    postgres_ctor = Mock(return_value=Mock(name="postgres-engine"))
    monkeypatch.setattr(service_factories, "create_engine", postgres_ctor)

    settings = load_test_service_configs(
        service_env(
            "postgres",
            overrides={
                "POSTGRES_POOL_PRE_PING": "true",
                "POSTGRES_POOL_RECYCLE_SECONDS": "600",
                "POSTGRES_ECHO": "true",
                "POSTGRES_APPLICATION_NAME": "dms",
            },
        ),
        services={"postgres"},
    )
    create_postgres_client(settings.require_postgres())

    assert postgres_ctor.call_args.kwargs["pool_pre_ping"] is True
    assert postgres_ctor.call_args.kwargs["pool_recycle"] == 600
    assert postgres_ctor.call_args.kwargs["echo"] is True
    assert postgres_ctor.call_args.kwargs["pool_size"] == 5
    assert postgres_ctor.call_args.kwargs["max_overflow"] == 10
    assert postgres_ctor.call_args.kwargs["connect_args"] == {
        "connect_timeout": 10,
        "sslmode": "prefer",
        "application_name": "dms",
    }


def test_create_sqlite_client_applies_typed_engine_options_from_environment(monkeypatch: pytest.MonkeyPatch):
    sqlite_engine = Mock(name="sqlite-engine")
    sqlite_ctor = Mock(return_value=sqlite_engine)
    monkeypatch.setattr(service_factories, "create_engine", sqlite_ctor)
    monkeypatch.setattr(service_factories, "_configure_sqlite_engine", Mock())
    settings = load_test_service_configs(
        {
            "SQLITE_PATH": ":memory:",
            "SQLITE_ECHO": "true",
            "SQLITE_CHECK_SAME_THREAD": "true",
        },
        services={"sqlite"},
    )
    create_sqlite_client(settings.require_sqlite())

    assert sqlite_ctor.call_args.kwargs == {
        "echo": True,
        "connect_args": {"timeout": 5.0, "check_same_thread": True},
    }


def test_service_factories_apply_documented_sdk_extension_options(monkeypatch: pytest.MonkeyPatch):
    minio_ctor = Mock(return_value=Mock(name="minio-client"))
    milvus_ctor = Mock(return_value=Mock(name="milvus-client"))
    ollama_ctor = Mock(return_value=Mock(name="ollama-client"))
    langfuse_ctor = Mock(return_value=Mock(name="langfuse-client"))
    monkeypatch.setattr(service_factories, "Minio", minio_ctor)
    monkeypatch.setattr(service_factories, "MilvusClient", milvus_ctor)
    monkeypatch.setattr(service_factories, "OllamaClient", ollama_ctor)
    monkeypatch.setattr(service_factories, "Langfuse", langfuse_ctor)

    settings = load_test_service_configs(
        service_env(
            "minio", "milvus", "ollama", "langfuse",
            overrides={
                "MINIO_CERT_CHECK": "false",
                "MILVUS_SECURE": "true",
                "OLLAMA_VERIFY_SSL": "false",
                "OLLAMA_FOLLOW_REDIRECTS": "false",
                "LANGFUSE_DEBUG": "true",
                "LANGFUSE_TRACING_ENABLED": "false",
                "LANGFUSE_FLUSH_AT": "11",
                "LANGFUSE_FLUSH_INTERVAL_SECONDS": "2.5",
                "LANGFUSE_SAMPLE_RATE": "0.25",
            },
        ),
        services={"minio", "milvus", "ollama", "langfuse"},
    )

    create_minio_client(settings.require_minio())
    create_milvus_client(settings.require_milvus())
    create_ollama_client(settings.require_ollama())
    create_langfuse_client(settings.require_langfuse())

    assert minio_ctor.call_args.kwargs["cert_check"] is False
    assert milvus_ctor.call_args.kwargs["secure"] is True
    assert ollama_ctor.call_args.kwargs["verify"] is False
    assert ollama_ctor.call_args.kwargs["follow_redirects"] is False
    assert langfuse_ctor.call_args.kwargs["debug"] is True
    assert langfuse_ctor.call_args.kwargs["tracing_enabled"] is False
    assert langfuse_ctor.call_args.kwargs["flush_at"] == 11
    assert langfuse_ctor.call_args.kwargs["flush_interval"] == 2.5
    assert langfuse_ctor.call_args.kwargs["sample_rate"] == 0.25


def test_create_service_specific_default_clients(monkeypatch: pytest.MonkeyPatch):
    fake_milvus_client = Mock(name="milvus-client")
    fake_ollama_client = Mock(name="ollama-client")
    milvus_ctor = Mock(return_value=fake_milvus_client)
    ollama_ctor = Mock(return_value=fake_ollama_client)
    monkeypatch.setattr(service_factories, "MilvusClient", milvus_ctor)
    monkeypatch.setattr(service_factories, "OllamaClient", ollama_ctor)

    settings = _settings()
    milvus_client = create_milvus_client(settings.require_milvus())
    ollama_client = create_ollama_client(settings.require_ollama())

    assert isinstance(milvus_client, ServiceClientWrapper)
    assert isinstance(ollama_client, ServiceClientWrapper)
    assert milvus_client.client is fake_milvus_client
    assert ollama_client.client is fake_ollama_client


def test_service_factories_preserve_runtime_defaults_not_accepted_by_sdk_constructors(monkeypatch: pytest.MonkeyPatch):
    settings = _settings()
    minio_config = settings.require_minio()
    milvus_config = settings.require_milvus()
    ollama_config = settings.require_ollama()
    minio_config.bucket = "documents"
    minio_config.request_timeout_seconds = 17
    minio_config.max_retries = 4
    milvus_config.collection = "chunks"
    milvus_config.connect_timeout_seconds = 8
    milvus_config.max_retries = 5
    milvus_config.secure = True
    ollama_config.generation_model = "generation"
    ollama_config.embedding_model = "embedding"
    ollama_config.max_retries = 6
    monkeypatch.setattr(service_factories, "Minio", Mock(return_value=Mock()))
    monkeypatch.setattr(service_factories, "MilvusClient", Mock(return_value=Mock()))
    monkeypatch.setattr(service_factories, "OllamaClient", Mock(return_value=Mock()))

    minio = create_minio_client(minio_config)
    milvus = create_milvus_client(milvus_config)
    ollama = create_ollama_client(ollama_config)

    assert minio.runtime_defaults == MinioRuntimeDefaults(bucket="documents", request_timeout_seconds=17, max_retries=4)
    assert milvus.runtime_defaults == MilvusRuntimeDefaults(collection="chunks", connect_timeout_seconds=8, max_retries=5, secure=True)
    assert ollama.runtime_defaults == OllamaRuntimeDefaults(generation_model="generation", embedding_model="embedding", max_retries=6)


def test_create_nats_client_preserves_connection_defaults():
    builder = create_nats_client(_settings().require_nats())

    assert builder.servers == ["nats://n1:4222"]
    assert builder.name == "docmesh-py-core"
    assert builder.connect_timeout_seconds == 10


def test_create_nats_client_preserves_explicit_connection_name():
    settings = load_test_service_configs(
        service_env("nats", overrides={"NATS_NAME": "worker"}),
        services={"nats"},
    )

    builder = create_nats_client(settings.require_nats())

    assert builder.name == "worker"


def test_create_nats_client_applies_typed_reconnect_and_ping_options():
    settings = load_test_service_configs(
        service_env(
            "nats",
            overrides={
                "NATS_RECONNECT_TIME_WAIT_SECONDS": "3.5",
                "NATS_PING_INTERVAL_SECONDS": "45",
                "NATS_MAX_OUTSTANDING_PINGS": "4",
                "NATS_NO_ECHO": "true",
            },
        ),
        services={"nats"},
    )

    builder = create_nats_client(settings.require_nats())

    assert builder.connect_kwargs["reconnect_time_wait"] == 3.5
    assert builder.connect_kwargs["ping_interval"] == 45
    assert builder.connect_kwargs["max_outstanding_pings"] == 4
    assert builder.connect_kwargs["no_echo"] is True
