from __future__ import annotations

from unittest.mock import Mock

import pytest

from docmesh_py_core import factories
from docmesh_py_core.runtime_plan import RuntimePlan, Service
from docmesh_py_core.service_assembly import assemble_service_runtime, assemble_services
from docmesh_py_core.service_clients import ServiceClientWrapper


pytestmark = [pytest.mark.unit]


def test_factories_facade_reexports_service_assembly():
    assert factories.assemble_services is assemble_services
    assert factories.assemble_service_runtime is assemble_service_runtime


def test_sync_assembly_uses_normalized_factory_override():
    wrapper = ServiceClientWrapper(client=Mock(), healthcheck=Mock(), service_name="sqlite")
    factory = Mock(return_value=wrapper)

    bundle = assemble_services(
        {"SQLITE_PATH": ":memory:"},
        services={"sqlite"},
        factory_overrides={"SQLITE": factory},
    )

    assert bundle.clients == {"sqlite": wrapper}
    factory.assert_called_once_with(bundle.configs.require_sqlite())


@pytest.mark.asyncio
async def test_async_assembly_uses_runtime_plan_and_normalized_factory_override():
    wrapper = ServiceClientWrapper(client=Mock(), healthcheck=Mock(), service_name="sqlite")
    factory = Mock(return_value=wrapper)

    runtime = await assemble_service_runtime(
        {"SQLITE_PATH": ":memory:"},
        plan=RuntimePlan(services=(Service.SQLITE,)),
        factory_overrides={"SQLITE": factory},
    )

    assert runtime.clients == {Service.SQLITE: wrapper}
    factory.assert_called_once_with(runtime.configs.require_sqlite())
    await runtime.close()
