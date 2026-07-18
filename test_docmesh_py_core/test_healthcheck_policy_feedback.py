from __future__ import annotations

from unittest.mock import Mock

import pytest

import docmesh_py_core as package_root
from docmesh_py_core import (
    HealthcheckPolicy,
    InvalidRuntimePlanError,
    RuntimePlan,
    Service,
    ServiceClientWrapper,
    StartupFailureMode,
)
from docmesh_py_core.settings import CommonConfig
from test_docmesh_py_core.conftest import assemble_test_service_runtime


pytestmark = [pytest.mark.unit]


def test_healthcheck_policy_validates_retry_configuration():
    with pytest.raises(InvalidRuntimePlanError, match="attempts"):
        HealthcheckPolicy(attempts=0)
    with pytest.raises(InvalidRuntimePlanError, match="retry_delay_seconds"):
        HealthcheckPolicy(retry_delay_seconds=-1)


def test_startup_failure_mode_is_exported_from_package_root():
    assert package_root.StartupFailureMode is StartupFailureMode


@pytest.mark.asyncio
async def test_startup_healthcheck_retries_required_failure_until_success():
    healthcheck = Mock(side_effect=[RuntimeError("not ready"), None])
    wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=healthcheck)
    plan = RuntimePlan(
        services=(Service.SQLITE.required(),),
        healthcheck=HealthcheckPolicy(on_startup=True, attempts=2, retry_delay_seconds=0),
    )

    runtime = await assemble_test_service_runtime(
        {"SQLITE_PATH": ":memory:"},
        plan=plan,
        factory_overrides={Service.SQLITE: Mock(return_value=wrapper)},
    )

    assert healthcheck.call_count == 2
    assert runtime.startup_healthcheck_result is not None
    assert runtime.startup_healthcheck_result.ok is True
    await runtime.close()


@pytest.mark.asyncio
async def test_report_failure_mode_keeps_runtime_and_exposes_failed_startup_result():
    healthcheck = Mock(side_effect=RuntimeError("not ready"))
    wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=healthcheck)
    plan = RuntimePlan(
        services=(Service.SQLITE.required(),),
        healthcheck=HealthcheckPolicy(
            on_startup=True,
            failure_mode=StartupFailureMode.REPORT,
        ),
    )

    runtime = await assemble_test_service_runtime(
        {"SQLITE_PATH": ":memory:"},
        plan=plan,
        factory_overrides={Service.SQLITE: Mock(return_value=wrapper)},
    )

    assert runtime.startup_healthcheck_result is not None
    assert runtime.startup_healthcheck_result.ok is False
    error = runtime.startup_healthcheck_result.services[0].error
    assert error is not None
    assert error.endswith("not ready")
    await runtime.close()


def test_common_config_no_longer_exposes_ignored_healthcheck_switch():
    assert "healthcheck_enabled" not in CommonConfig.model_fields
