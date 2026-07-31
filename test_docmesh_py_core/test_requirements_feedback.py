from __future__ import annotations

import json
from unittest.mock import AsyncMock, Mock

import pytest

import docmesh_py_core as package_root
import docmesh_py_core.service_assembly as service_assembly
import docmesh_py_core.service_factories as service_factories
from docmesh_py_core import HealthcheckPolicy, RuntimePlan, Service, StartupFailureMode
from docmesh_py_core.service_clients import ServiceClientWrapper
from docmesh_py_core.service_containers import (
    ServiceBundle,
    ServiceCloseError,
    ServiceCloseFailure,
    ServiceRuntime,
)
from test_docmesh_py_core.conftest import (
    assemble_test_service_runtime,
    assemble_test_services,
    load_test_service_configs,
)


pytestmark = [pytest.mark.unit]


def _sqlite_configs():
    return load_test_service_configs({"SQLITE_PATH": ":memory:"}, services={"sqlite"})


@pytest.mark.asyncio
async def test_runtime_applies_healthcheck_policy_without_closing_existing_runtime():
    check = Mock(side_effect=RuntimeError("not ready"))
    client = Mock()
    wrapper = ServiceClientWrapper(client=client, service_name="sqlite", healthcheck=check)
    runtime = ServiceRuntime(
        configs=_sqlite_configs(),
        clients={Service.SQLITE: wrapper},
        selected_services=frozenset({Service.SQLITE}),
        required_services=frozenset({Service.SQLITE}),
    )

    result = await runtime.check_with_policy(
        HealthcheckPolicy(
            on_startup=False,
            attempts=2,
            retry_delay_seconds=0,
            failure_mode=StartupFailureMode.REPORT,
        )
    )

    assert result.ok is False
    assert check.call_count == 2
    client.close.assert_not_called()


@pytest.mark.asyncio
async def test_runtime_policy_fail_mode_raises_complete_result_without_closing():
    check = Mock(side_effect=RuntimeError("not ready"))
    client = Mock()
    runtime = ServiceRuntime(
        configs=_sqlite_configs(),
        clients={
            Service.SQLITE: ServiceClientWrapper(
                client=client,
                service_name="sqlite",
                healthcheck=check,
            )
        },
        selected_services=frozenset({Service.SQLITE}),
        required_services=frozenset({Service.SQLITE}),
    )

    with pytest.raises(package_root.HealthCheckError) as exc_info:
        await runtime.check_with_policy(HealthcheckPolicy(on_startup=False))

    assert exc_info.value.result is not None
    assert exc_info.value.result.services[0].service == "sqlite"
    client.close.assert_not_called()


def test_sync_and_async_containers_expose_same_typed_concrete_client_api():
    concrete = Mock()
    wrapper = ServiceClientWrapper(
        client=concrete,
        service_name="sqlite",
        healthcheck=Mock(),
    )
    bundle = ServiceBundle(
        configs=_sqlite_configs(),
        clients={"sqlite": wrapper},
        selected_services=frozenset({"sqlite"}),
    )
    runtime = ServiceRuntime(
        configs=_sqlite_configs(),
        clients={Service.SQLITE: wrapper},
        selected_services=frozenset({Service.SQLITE}),
    )

    assert bundle.require_client(Service.SQLITE, Mock) is concrete
    assert runtime.require_client(Service.SQLITE, Mock) is concrete

    with pytest.raises(package_root.ServiceClientTypeError) as exc_info:
        runtime.require_client(Service.SQLITE, dict)

    assert exc_info.value.service == "sqlite"
    assert exc_info.value.reason_code == "service_client_type_mismatch"


def test_runtime_health_descriptor_is_immutable_and_validates_handle_identity():
    descriptor = package_root.RuntimeHealthDescriptor(
        service=Service.SQLITE,
        check=Mock(),
        required=True,
    )

    with pytest.raises(AttributeError):
        descriptor.required = False

    wrapper = ServiceClientWrapper(client=Mock(), service_name="postgres", healthcheck=Mock())
    with pytest.raises(package_root.RuntimeHealthDescriptorError) as exc_info:
        ServiceRuntime(
            configs=_sqlite_configs(),
            clients={Service.SQLITE: wrapper},
            selected_services=frozenset({Service.SQLITE}),
            required_services=frozenset({Service.SQLITE}),
            health_descriptors=(descriptor,),
        )

    assert exc_info.value.reason_code == "health_descriptor_service_mismatch"


@pytest.mark.asyncio
async def test_empty_runtime_skips_preflight_factories_and_network(monkeypatch: pytest.MonkeyPatch):
    preflight = Mock(side_effect=AssertionError("preflight must not run"))
    populate = Mock(side_effect=AssertionError("factory must not run"))
    monkeypatch.setattr(service_assembly, "_run_preflight", preflight)
    monkeypatch.setattr(service_assembly, "_populate_service_clients", populate)

    runtime = package_root.create_empty_service_runtime()

    assert runtime.selected_services == frozenset()
    assert runtime.required_services == frozenset()
    assert runtime.clients == {}
    assert runtime.health_descriptors == ()
    assert (await runtime.check()).to_dict() == {"ok": True, "services": []}
    await runtime.close()
    await runtime.close()
    preflight.assert_not_called()
    populate.assert_not_called()


@pytest.mark.asyncio
async def test_assembly_preserves_canonical_diagnosis_on_success(mock_sqlite_engine):
    runtime = await assemble_test_service_runtime(
        {"SQLITE_PATH": ":memory:"},
        plan=RuntimePlan(services=(Service.SQLITE.required(),)),
    )

    assert runtime.diagnosis is not None
    assert runtime.diagnosis.ok is True
    assert runtime.diagnosis.configured_services == frozenset({"sqlite"})
    await runtime.close()


@pytest.mark.asyncio
async def test_runtime_validation_failure_rolls_back_created_clients(
    mock_sqlite_engine,
):
    with pytest.raises(package_root.RuntimeHealthDescriptorError) as exc_info:
        await assemble_test_service_runtime(
            {
                "SQLITE_PATH": ":memory:",
                "LANGFUSE_ENABLED": "false",
            },
            plan=RuntimePlan(
                services=(Service.SQLITE, Service.LANGFUSE.required()),
            ),
        )

    assert exc_info.value.reason_code == "required_service_not_healthcheck_capable"
    assert exc_info.value.diagnosis.configured_services == frozenset(
        {"sqlite", "langfuse"}
    )
    mock_sqlite_engine.dispose.assert_called_once_with()


def test_sync_preflight_failure_emits_bootstrap_failed_event():
    events = []

    with pytest.raises(package_root.ConfigError):
        assemble_test_services(
            {},
            plan=RuntimePlan(services=(Service.SQLITE.required(),)),
            observer=events.append,
        )

    assert [(event.operation, event.outcome) for event in events] == [
        ("bootstrap", "started"),
        ("bootstrap", "failed"),
    ]


def test_sync_startup_rejects_unsupported_timeout_before_client_creation(
    mock_sqlite_engine,
):
    with pytest.raises(package_root.ConfigError) as exc_info:
        assemble_test_services(
            {"SQLITE_PATH": ":memory:"},
            plan=RuntimePlan(
                services=(Service.SQLITE.required(),),
                healthcheck=HealthcheckPolicy(
                    on_startup=True,
                    timeout_seconds=1,
                ),
            ),
        )

    assert exc_info.value.issues[0].error_type == "unsupported_sync_healthcheck_timeout"
    mock_sqlite_engine.test_constructor.assert_not_called()


@pytest.mark.asyncio
async def test_startup_rollback_preserves_health_error_when_shutdown_fails(
    mock_sqlite_engine,
):
    mock_sqlite_engine.test_connection.exec_driver_sql.side_effect = RuntimeError(
        "not ready"
    )
    mock_sqlite_engine.dispose.side_effect = RuntimeError("close failed")

    with pytest.raises(package_root.HealthCheckError) as exc_info:
        await assemble_test_service_runtime(
            {"SQLITE_PATH": ":memory:"},
            plan=RuntimePlan(
                services=(Service.SQLITE.required(),),
                healthcheck=HealthcheckPolicy(on_startup=True),
            ),
        )

    assert any(
        "Failed to close 1 service client" in note
        for note in exc_info.value.__notes__
    )
    mock_sqlite_engine.dispose.assert_called_once_with()


def test_public_error_serializer_is_json_safe_and_secret_safe():
    error = package_root.ServiceClientTypeError(
        "postgres client type mismatch: password=super-secret",
        service="postgres",
        reason_code="service_client_type_mismatch",
        remediation="Request the configured concrete client type",
    )

    payload = package_root.serialize_error(error)

    assert payload["error_type"] == "ServiceClientTypeError"
    assert payload["service"] == "postgres"
    assert payload["reason_code"] == "service_client_type_mismatch"
    assert payload["remediation"] == "Request the configured concrete client type"
    assert "super-secret" not in json.dumps(payload)


@pytest.mark.asyncio
async def test_framework_neutral_lifespan_closes_runtime(monkeypatch: pytest.MonkeyPatch):
    runtime = Mock()
    runtime.close = AsyncMock()
    assemble = AsyncMock(return_value=runtime)
    monkeypatch.setattr(service_assembly, "assemble_service_runtime", assemble)
    plan = RuntimePlan(services=(Service.SQLITE,))

    async with package_root.service_lifespan(plan=plan) as yielded:
        assert yielded is runtime

    assemble.assert_awaited_once_with(plan=plan, observer=None)
    runtime.close.assert_awaited_once_with()


def test_catalog_generates_deterministic_secret_safe_configuration_docs():
    first = package_root.generate_environment_template()
    second = package_root.generate_environment_template()
    reference = package_root.generate_configuration_reference()

    assert first == second
    assert "SQLITE_PATH=" in first
    assert "MINIO_SECRET_KEY=" in first
    assert "placeholder-secret" not in first
    assert "MINIO_SECRET_KEY" in reference
    assert "secret: yes" in reference


@pytest.mark.asyncio
async def test_factory_failure_is_structured_and_preserves_preflight_diagnosis(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        service_factories,
        "create_engine",
        Mock(side_effect=RuntimeError("password=raw-secret")),
    )

    with pytest.raises(package_root.ServiceClientCreationError) as exc_info:
        await assemble_test_service_runtime(
            {"SQLITE_PATH": ":memory:"},
            plan=RuntimePlan(services=(Service.SQLITE.required(),)),
        )

    assert exc_info.value.service == "sqlite"
    assert exc_info.value.reason_code == "service_client_creation_failed"
    assert exc_info.value.diagnosis.configured_services == frozenset({"sqlite"})
    assert "raw-secret" not in json.dumps(package_root.serialize_error(exc_info.value))


@pytest.mark.asyncio
async def test_lifecycle_observer_failure_does_not_change_runtime_result():
    observer = Mock(side_effect=RuntimeError("observer failed"))
    check = Mock(return_value=None)
    client = Mock()
    runtime = ServiceRuntime(
        configs=_sqlite_configs(),
        clients={
            Service.SQLITE: ServiceClientWrapper(
                client=client,
                service_name="sqlite",
                healthcheck=check,
            )
        },
        selected_services=frozenset({Service.SQLITE}),
        observer=observer,
    )

    result = await runtime.check_with_policy(HealthcheckPolicy(on_startup=False))
    await runtime.close()

    assert result.ok is True
    client.close.assert_called_once_with()
    assert observer.call_count >= 4


def test_shutdown_error_serialization_excludes_raw_client_objects():
    failure = ServiceCloseFailure(
        client=Mock(name="must-not-be-serialized"),
        error=RuntimeError("token=raw-secret"),
    )

    payload = package_root.serialize_error(ServiceCloseError((failure,)))
    serialized = json.dumps(payload)

    assert "must-not-be-serialized" not in serialized
    assert "raw-secret" not in serialized
    assert payload["details"]["failures"][0]["error"]["error_type"] == "RuntimeError"
