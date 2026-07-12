from __future__ import annotations

import asyncio
from threading import Event
from unittest.mock import AsyncMock, Mock

import pytest

from docmesh_py_core.health import HealthCheckError, HealthCheckResult, ServiceHealthStatus, async_check_all_services, check_all_services


pytestmark = [pytest.mark.unit, pytest.mark.health]


class _Timer:
    def __init__(self, values):
        self._values = iter(values)

    def __call__(self):
        return next(self._values)


def test_check_all_services_returns_aggregated_status_without_leaking_secrets():
    service_checks = {
        "postgres": Mock(return_value=None),
        "minio": Mock(side_effect=RuntimeError("dial tcp minio.example.com:9000 password=super-secret")),
    }

    result = check_all_services(service_checks, timer=_Timer([10.0, 10.05, 20.0, 20.2]))

    assert result.ok is False
    assert result.services[0].service == "postgres"
    assert result.services[0].ok is True
    assert result.services[0].latency_ms == 50
    assert result.services[1].service == "minio"
    assert result.services[1].ok is False
    assert result.services[1].latency_ms == 200
    assert "super-secret" not in result.services[1].error
    assert "***" in result.services[1].error


def test_health_result_exposes_json_friendly_structured_fields():
    result = check_all_services(
        {"minio": Mock(side_effect=TimeoutError("timed out"))},
        required_services=set(),
        timer=_Timer([0.0, 0.025]),
    )

    assert result.to_dict() == {
        "ok": False,
        "services": [
            {
                "service": "minio",
                "ok": False,
                "latency_ms": 25,
                "required": False,
                "error": "timed out",
                "error_type": "timeout_error",
            }
        ],
    }


def test_health_result_types_are_public_package_exports():
    import docmesh_py_core as package_root

    assert package_root.HealthCheckResult is HealthCheckResult
    assert package_root.ServiceHealthStatus is ServiceHealthStatus
    assert package_root.async_check_all_services is async_check_all_services


def test_check_all_services_raises_for_required_service_failure():
    service_checks = {
        "postgres": Mock(side_effect=RuntimeError("password=hunter2")),
    }

    try:
        check_all_services(service_checks, required_services={"postgres"}, timer=_Timer([0.0, 0.1]))
    except HealthCheckError as exc:
        assert exc.service == "postgres"
        assert exc.status.service == "postgres"
        assert exc.status.required is True
        assert exc.status.error_type == "runtime_error"
        assert "hunter2" not in str(exc)
        assert "***" in str(exc)
    else:
        raise AssertionError("HealthCheckError was not raised")


def test_check_all_services_supports_parallel_execution_while_preserving_input_order():
    first_started = Event()
    second_started = Event()
    release_checks = Event()

    def first_check():
        first_started.set()
        assert second_started.wait(timeout=0.2), "second check did not start in parallel"
        assert release_checks.wait(timeout=0.2), "parallel check did not finish in time"

    def second_check():
        second_started.set()
        assert first_started.wait(timeout=0.2), "first check did not start in time"
        release_checks.set()

    result = check_all_services(
        {"postgres": first_check, "minio": second_check},
        parallel=True,
    )

    assert result.ok is True
    assert [status.service for status in result.services] == ["postgres", "minio"]


def test_check_all_services_attaches_all_required_failures_to_error_result():
    with pytest.raises(HealthCheckError) as exc_info:
        check_all_services(
            {
                "postgres": Mock(side_effect=RuntimeError("postgres unavailable")),
                "minio": Mock(side_effect=RuntimeError("minio unavailable")),
            },
            required_services={"postgres", "minio"},
        )
    assert exc_info.value.result is not None
    assert {status.service for status in exc_info.value.failures} == {"postgres", "minio"}


def test_check_all_services_parallel_mode_still_masks_required_service_failures():
    release_checks = Event()

    def required_check():
        release_checks.wait(timeout=0.2)
        raise RuntimeError("token=very-secret")

    def optional_check():
        release_checks.set()

    try:
        check_all_services(
            {"postgres": required_check, "minio": optional_check},
            required_services={"postgres"},
            parallel=True,
        )
    except HealthCheckError as exc:
        assert exc.service == "postgres"
        assert "very-secret" not in str(exc)
        assert "***" in str(exc)
    else:
        raise AssertionError("HealthCheckError was not raised")


@pytest.mark.asyncio
async def test_async_check_all_services_accepts_sync_and_async_checks():
    async_check = AsyncMock(return_value=None)
    result = await async_check_all_services(
        {"postgres": Mock(return_value=None), "nats": async_check},
        required_services={"postgres", "nats"},
    )
    assert result.ok is True
    assert [status.service for status in result.services] == ["postgres", "nats"]
    async_check.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_async_check_all_services_aggregates_required_failures():
    async def fail(message: str):
        raise RuntimeError(message)

    with pytest.raises(HealthCheckError) as exc_info:
        await async_check_all_services(
            {
                "postgres": lambda: fail("password=postgres-secret"),
                "nats": lambda: fail("token=nats-secret"),
            },
            required_services={"postgres", "nats"},
            parallel=True,
        )
    assert exc_info.value.result is not None
    assert {status.service for status in exc_info.value.failures} == {"postgres", "nats"}
    assert "postgres-secret" not in str(exc_info.value)
    assert "nats-secret" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_async_check_all_services_applies_per_check_timeout():
    async def blocked_check():
        await asyncio.Event().wait()

    result = await async_check_all_services({"nats": blocked_check}, timeout_seconds=0.01)
    assert result.ok is False
    assert result.services[0].error_type == "timeout_error"
