from __future__ import annotations

from typing import get_type_hints
from unittest.mock import AsyncMock, Mock

from minio import Minio
import pytest
from sqlalchemy.engine import Engine

import docmesh_py_core.service_factories as service_factories
from docmesh_py_core.factories import (
    NatsConnectionBuilder,
    ServiceClientWrapper,
    ServiceClientWrapperError,
    ServiceClientProtocol,
    create_minio_client,
    create_postgres_client,
    create_sqlite_client,
)
from test_docmesh_py_core.conftest import load_test_service_configs


pytestmark = [pytest.mark.unit]


def _sqlite_settings():
    return load_test_service_configs({"SQLITE_PATH": ":memory:"}, services={"sqlite"})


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


def test_create_sqlite_client_creates_wrapper_and_healthcheck(monkeypatch: pytest.MonkeyPatch):
    fake_sqlite_client = Mock(name="sqlite-engine")
    connection = Mock()
    connection.exec_driver_sql.return_value = Mock()
    connection_context = Mock()
    connection_context.__enter__ = Mock(return_value=connection)
    connection_context.__exit__ = Mock(return_value=False)
    fake_sqlite_client.connect.return_value = connection_context
    fake_sqlite_client.dispose = Mock()

    sqlite_ctor = Mock(return_value=fake_sqlite_client)
    monkeypatch.setattr(service_factories, "create_engine", sqlite_ctor)
    monkeypatch.setattr(service_factories, "_configure_sqlite_engine", Mock())
    sqlite_client = create_sqlite_client(_sqlite_settings().require_sqlite())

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
