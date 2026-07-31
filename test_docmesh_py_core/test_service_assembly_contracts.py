from __future__ import annotations


import inspect
from unittest.mock import AsyncMock, Mock

import pytest

import docmesh_py_core.service_factories as service_factories
from docmesh_py_core.config import ConfigError
from docmesh_py_core.factories import (
    ServiceBundle,
    ServiceCloseError,
    ServiceContainerProtocol,
    ServiceRuntime,
    assemble_service_runtime as runtime_assemble_service_runtime,
    assemble_services as runtime_assemble_services,
    async_close_service_clients,
)
from docmesh_py_core.runtime_plan import HealthcheckPolicy, RuntimePlan, Service
from test_docmesh_py_core.conftest import (
    assemble_test_service_runtime as assemble_service_runtime,
    assemble_test_services as assemble_services,
)


pytestmark = [pytest.mark.unit]


def test_assemble_services_builds_selected_clients_and_checks_startup(mock_sqlite_engine):
    bundle = assemble_services(
        {"SQLITE_PATH": ":memory:"},
        plan=RuntimePlan(
            services=(Service.POSTGRES, Service.SQLITE.required()),
            one_of=({Service.POSTGRES, Service.SQLITE},),
            healthcheck=HealthcheckPolicy(on_startup=True),
        ),
    )

    assert isinstance(bundle, ServiceBundle)
    assert bundle.selected_services == frozenset({"postgres", "sqlite"})
    assert bundle.required_services == frozenset({"sqlite"})
    assert bundle.clients["sqlite"].unwrap() is mock_sqlite_engine
    mock_sqlite_engine.test_connection.exec_driver_sql.assert_called_once_with("SELECT 1")

    bundle.close()
    mock_sqlite_engine.dispose.assert_called_once_with()


def test_assemble_services_builds_and_closes_minio(monkeypatch):
    minio_client = Mock()
    constructor = Mock(return_value=minio_client)
    monkeypatch.setattr(service_factories, "Minio", constructor)

    bundle = assemble_services(
        {
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "access",
            "MINIO_SECRET_KEY": "secret",
        },
        plan=RuntimePlan(services=(Service.MINIO.required(),)),
    )

    assert bundle.clients["minio"].unwrap() is minio_client
    constructor.assert_called_once()
    bundle.close()
    minio_client.close.assert_called_once_with()


def test_assemble_services_rejects_async_nats_lifecycle():
    with pytest.raises(ConfigError) as exc_info:
        assemble_services(
            {"NATS_SERVERS": "nats://n1:4222"},
            plan=RuntimePlan(services=(Service.NATS,)),
        )

    assert exc_info.value.issues[0].error_type == "unsupported_sync_assembly"


def test_service_bundle_and_assembly_are_public_package_exports():
    import docmesh_py_core as package_root

    assert package_root.ServiceBundle is ServiceBundle
    assert package_root.assemble_services is runtime_assemble_services
    assert package_root.ServiceRuntime is ServiceRuntime
    assert package_root.ServiceContainerProtocol is ServiceContainerProtocol
    assert package_root.ServiceCloseError is ServiceCloseError
    assert package_root.assemble_service_runtime is runtime_assemble_service_runtime
    assert package_root.async_close_service_clients is async_close_service_clients


def test_service_assembly_public_signatures_exclude_test_only_hooks():
    assert tuple(inspect.signature(runtime_assemble_service_runtime).parameters) == (
        "plan",
        "observer",
    )
    assert tuple(inspect.signature(runtime_assemble_services).parameters) == (
        "plan",
        "observer",
    )


@pytest.mark.asyncio
async def test_assemble_service_runtime_supports_nats_and_async_context_cleanup(
    monkeypatch,
    mock_sqlite_engine,
):
    nats_client = Mock()
    nats_client.flush = AsyncMock(return_value=None)
    nats_client.drain = AsyncMock(return_value=None)
    connect = AsyncMock(return_value=nats_client)
    monkeypatch.setattr(service_factories, "nats_connect", connect)

    async with await assemble_service_runtime(
        {"SQLITE_PATH": ":memory:", "NATS_SERVERS": "nats://n1:4222"},
        plan=RuntimePlan(
            services=(Service.SQLITE.required(), Service.NATS.required()),
            healthcheck=HealthcheckPolicy(on_startup=True),
        ),
    ) as runtime:
        assert isinstance(runtime, ServiceRuntime)
        assert runtime.require("sqlite").service_name == "sqlite"
        assert runtime.require("nats").service_name == "nats"

    connect.assert_awaited_once()
    nats_client.flush.assert_awaited_once_with()
    nats_client.drain.assert_awaited_once_with()
    mock_sqlite_engine.dispose.assert_called_once_with()


@pytest.mark.asyncio
async def test_assemble_service_runtime_rolls_back_when_factory_creation_fails(
    monkeypatch,
    mock_sqlite_engine,
):
    monkeypatch.setattr(
        service_factories,
        "Minio",
        Mock(side_effect=RuntimeError("creation failed")),
    )

    with pytest.raises(RuntimeError, match="creation failed"):
        await assemble_service_runtime(
            {
                "SQLITE_PATH": ":memory:",
                "MINIO_ENDPOINT": "minio.example.com:9000",
                "MINIO_ACCESS_KEY": "access",
                "MINIO_SECRET_KEY": "secret",
            },
            plan=RuntimePlan(services=(Service.SQLITE, Service.MINIO)),
        )

    mock_sqlite_engine.dispose.assert_called_once_with()
