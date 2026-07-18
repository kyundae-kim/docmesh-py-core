from __future__ import annotations

from types import MappingProxyType
from unittest.mock import Mock

import pytest

pytestmark = [pytest.mark.unit]

from docmesh_py_core import (
    ConfigurationError,
    DocMeshError,
    HealthcheckPolicy,
    InvalidRuntimePlanError,
    RuntimePlan,
    Service,
    ServiceDescriptor,
    ServiceHandle,
    ServiceNotInitializedError,
    ServiceNotSelectedError,
    StartupCheckError,
    SERVICE_CATALOG,
    assemble_service_runtime,
    diagnose_services,
)
from docmesh_py_core.factories import ServiceRuntime
from test_docmesh_py_core.conftest import (
    assemble_test_service_runtime,
    diagnose_test_services,
    load_test_service_configs,
)


def test_service_catalog_is_immutable_and_describes_every_supported_service():
    assert isinstance(SERVICE_CATALOG, MappingProxyType)
    assert set(SERVICE_CATALOG) == set(Service)
    assert [descriptor.service for descriptor in SERVICE_CATALOG.values()] == list(Service)
    assert all(isinstance(descriptor, ServiceDescriptor) for descriptor in SERVICE_CATALOG.values())
    assert SERVICE_CATALOG[Service.NATS].supports_sync_runtime is False
    assert SERVICE_CATALOG[Service.SQLITE].config_type.__name__ == "SqliteConfig"

    with pytest.raises(TypeError):
        SERVICE_CATALOG[Service.SQLITE] = SERVICE_CATALOG[Service.SQLITE]


def test_service_descriptor_exposes_safe_environment_requirements():
    sqlite = SERVICE_CATALOG[Service.SQLITE]
    minio = SERVICE_CATALOG[Service.MINIO]

    assert [item.key for item in sqlite.required_environment()] == ["SQLITE_PATH"]
    assert {item.key for item in minio.required_environment()} == {
        "MINIO_ENDPOINT",
        "MINIO_ACCESS_KEY",
        "MINIO_SECRET_KEY",
    }
    assert next(item for item in minio.required_environment() if item.key == "MINIO_SECRET_KEY").secret is True


def test_service_factories_return_common_runtime_handles():
    from docmesh_py_core import NatsConnectionBuilder, ServiceClientWrapper

    wrapper = ServiceClientWrapper(client=Mock(), service_name="sqlite", healthcheck=Mock())
    nats = NatsConnectionBuilder(
        servers=["nats://localhost:4222"],
        name="test",
        connect_timeout_seconds=1,
        max_reconnect_attempts=0,
        _connect_fn=Mock(),
    )

    assert isinstance(wrapper, ServiceHandle)
    assert isinstance(nats, ServiceHandle)
    assert nats.service_name == "nats"


def test_runtime_plan_exposes_normalized_selection_and_health_policy():
    plan = RuntimePlan(
        services=(Service.SQLITE.required(), Service.NATS.optional()),
        one_of=((Service.SQLITE, Service.NATS),),
        healthcheck=HealthcheckPolicy(on_startup=True, timeout_seconds=5),
    )

    assert plan.selected_services == frozenset({Service.SQLITE, Service.NATS})
    assert plan.required_services == frozenset({Service.SQLITE})
    assert plan.alternative_groups == (frozenset({Service.SQLITE, Service.NATS}),)
    assert plan.healthcheck.on_startup is True
    assert plan.healthcheck.timeout_seconds == 5


@pytest.mark.parametrize(
    ("kwargs", "reason_code"),
    [
        ({"services": ()}, "empty_service_selection"),
        ({"services": (Service.SQLITE, Service.SQLITE)}, "duplicate_service_selection"),
        ({"services": (Service.SQLITE,), "one_of": ((),)}, "empty_service_alternative"),
        (
            {"services": (Service.SQLITE,), "one_of": ((Service.SQLITE, Service.NATS),)},
            "alternative_service_not_selected",
        ),
    ],
)
def test_runtime_plan_rejects_contradictory_declarations(kwargs, reason_code):
    with pytest.raises(InvalidRuntimePlanError) as exc_info:
        RuntimePlan(**kwargs)

    assert exc_info.value.reason_code == reason_code
    assert isinstance(exc_info.value, ConfigurationError)
    assert isinstance(exc_info.value, DocMeshError)


@pytest.mark.asyncio
async def test_assemble_service_runtime_accepts_plan_and_rejects_mixed_legacy_arguments():
    plan = RuntimePlan(services=(Service.SQLITE.required(),))
    wrapper = Mock()
    wrapper.check = Mock(return_value=None)
    wrapper.close = Mock(return_value=None)

    runtime = await assemble_test_service_runtime(
        {"SQLITE_PATH": ":memory:"},
        plan=plan,
        factory_overrides={Service.SQLITE: Mock(return_value=wrapper)},
    )
    assert runtime.selected_services == frozenset({Service.SQLITE})
    assert runtime.required_services == frozenset({Service.SQLITE})
    await runtime.close()

    with pytest.raises(InvalidRuntimePlanError) as exc_info:
        await assemble_test_service_runtime(
            {"SQLITE_PATH": ":memory:"},
            plan=plan,
            services={"sqlite"},
        )
    assert exc_info.value.reason_code == "mixed_runtime_plan_arguments"


@pytest.mark.asyncio
async def test_assemble_service_runtime_warns_for_legacy_runtime_arguments():
    wrapper = Mock()
    wrapper.check = Mock(return_value=None)
    wrapper.close = Mock(return_value=None)

    with pytest.warns(
        DeprecationWarning,
        match=r"Legacy assemble_service_runtime\(\) arguments are deprecated.*RuntimePlan",
    ):
        runtime = await assemble_test_service_runtime(
            {"SQLITE_PATH": ":memory:"},
            services={"sqlite"},
            required={"sqlite"},
            factory_overrides={Service.SQLITE: Mock(return_value=wrapper)},
        )

    await runtime.close()


def test_diagnose_services_warns_for_legacy_runtime_arguments():
    with pytest.warns(
        DeprecationWarning,
        match=r"Legacy diagnose_services\(\) arguments are deprecated.*RuntimePlan",
    ):
        diagnosis = diagnose_test_services(
            {"SQLITE_PATH": ":memory:"},
            services={"sqlite"},
            required={"sqlite"},
        )

    assert diagnosis.ok is True


def test_runtime_typed_get_and_require_distinguish_selection_from_initialization():
    settings = load_test_service_configs({"SQLITE_PATH": ":memory:"}, services={"sqlite"})
    runtime = ServiceRuntime(
        configs=settings,
        clients={},
        selected_services=frozenset({Service.SQLITE}),
    )

    assert runtime.get(Service.SQLITE) is None
    with pytest.raises(ServiceNotInitializedError) as missing:
        runtime.require(Service.SQLITE)
    assert missing.value.service == "sqlite"
    assert missing.value.reason_code == "service_not_initialized"

    with pytest.raises(ServiceNotSelectedError) as unselected:
        runtime.require(Service.NATS)
    assert unselected.value.service == "nats"
    assert unselected.value.reason_code == "service_not_selected"


def test_diagnose_services_accepts_plan_and_rejects_production_placeholders_without_leaking_values():
    plan = RuntimePlan(services=(Service.MINIO.required(),))
    diagnosis = diagnose_test_services(
        {
            "DOCMESH_ENV": "production",
            "MINIO_ENDPOINT": "minio.example.com:9000",
            "MINIO_ACCESS_KEY": "replace-me",
            "MINIO_SECRET_KEY": "super-secret-placeholder",
            "MINIO_SECURE": "true",
        },
        plan=plan,
    )

    assert diagnosis.ok is False
    assert diagnosis.selected_services == frozenset({Service.MINIO})
    assert any(issue.error_type == "production_placeholder" for issue in diagnosis.issues)
    serialized = str(diagnosis.to_dict())
    assert "replace-me" not in serialized
    assert "super-secret-placeholder" not in serialized


def test_existing_errors_participate_in_stable_taxonomy():
    assert issubclass(StartupCheckError, DocMeshError)


def test_public_runtime_and_config_symbols_have_docstrings():
    public_symbols = (
        Service,
        ServiceDescriptor,
        RuntimePlan,
        HealthcheckPolicy,
        ServiceRuntime,
        assemble_service_runtime,
        diagnose_services,
    )

    assert all(symbol.__doc__ for symbol in public_symbols)
