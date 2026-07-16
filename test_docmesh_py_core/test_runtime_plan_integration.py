from __future__ import annotations

import pytest

from docmesh_py_core import (
    HealthcheckPolicy,
    RuntimePlan,
    Service,
    assemble_service_runtime,
)
from test_docmesh_py_core.conftest import (
    integration_service_env,
    integration_service_is_configured,
    require_integration_environment,
)


pytestmark = [pytest.mark.integration, pytest.mark.health]


@pytest.mark.asyncio
async def test_runtime_plan_assembles_and_checks_local_sqlite():
    plan = RuntimePlan(
        services=(Service.SQLITE.required(),),
        healthcheck=HealthcheckPolicy(
            on_startup=True,
            timeout_seconds=5,
            overall_timeout_seconds=10,
        ),
    )

    async with await assemble_service_runtime(
        {
            "DOCMESH_ENV": "integration",
            "SQLITE_PATH": ":memory:",
        },
        plan=plan,
    ) as runtime:
        result = await runtime.check(timeout_seconds=5)

        assert runtime.selected_services == frozenset({Service.SQLITE})
        assert runtime.required_services == frozenset({Service.SQLITE})
        assert runtime.require(Service.SQLITE).service_name == Service.SQLITE.value
        assert result.ok is True
        assert [(status.service, status.ok, status.required) for status in result.services] == [
            (Service.SQLITE.value, True, True),
        ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "service",
    [
        pytest.param(Service.POSTGRES, id="postgres"),
        pytest.param(Service.MINIO, id="minio"),
        pytest.param(Service.MILVUS, id="milvus"),
    ],
)
async def test_runtime_plan_assembles_and_checks_real_service(service: Service):
    require_integration_environment()
    if not integration_service_is_configured(service.value):
        pytest.skip(f"{service.value} integration settings are not configured")

    plan = RuntimePlan(
        services=(service.required(),),
        healthcheck=HealthcheckPolicy(
            on_startup=True,
            timeout_seconds=10,
            overall_timeout_seconds=20,
        ),
    )

    async with await assemble_service_runtime(
        integration_service_env(service.value),
        plan=plan,
    ) as runtime:
        result = await runtime.check(timeout_seconds=10, overall_timeout_seconds=20)

        assert runtime.selected_services == frozenset({service})
        assert runtime.required_services == frozenset({service})
        assert runtime.require(service).service_name == service.value
        assert result.ok is True
        assert [(status.service, status.ok, status.required) for status in result.services] == [
            (service.value, True, True),
        ]


@pytest.mark.asyncio
async def test_runtime_plan_checks_sync_and_async_services_in_parallel():
    require_integration_environment()
    if not integration_service_is_configured(Service.NATS.value):
        pytest.skip("NATS integration settings are not configured")

    env = integration_service_env(Service.NATS.value)
    env["SQLITE_PATH"] = ":memory:"
    plan = RuntimePlan(
        services=(Service.SQLITE.required(), Service.NATS.required()),
        one_of=((Service.SQLITE, Service.NATS),),
        healthcheck=HealthcheckPolicy(
            on_startup=True,
            parallel=True,
            timeout_seconds=10,
            overall_timeout_seconds=20,
        ),
    )

    async with await assemble_service_runtime(env, plan=plan) as runtime:
        result = await runtime.check(
            parallel=True,
            timeout_seconds=10,
            overall_timeout_seconds=20,
        )

        assert runtime.selected_services == frozenset({Service.SQLITE, Service.NATS})
        assert runtime.required_services == frozenset({Service.SQLITE, Service.NATS})
        assert runtime.require(Service.SQLITE).service_name == Service.SQLITE.value
        assert runtime.require(Service.NATS).service_name == Service.NATS.value
        assert result.ok is True
        assert {
            (status.service, status.ok, status.required)
            for status in result.services
        } == {
            (Service.SQLITE.value, True, True),
            (Service.NATS.value, True, True),
        }
