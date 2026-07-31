from __future__ import annotations

import importlib
from types import ModuleType

import pytest

import docmesh_config
import docmesh_py_core
from docmesh_py_core.config import CommonConfig, ServiceConfigs
from docmesh_py_core.factories import (
    ServiceBundle,
    ServiceClientWrapper,
    ServiceRuntime,
)
from docmesh_py_core.runtime_plan import Service


pytestmark = [pytest.mark.unit]


def test_package_root_exports_only_public_objects():
    assert all(
        hasattr(docmesh_py_core, name)
        and not isinstance(getattr(docmesh_py_core, name), ModuleType)
        for name in docmesh_py_core.__all__
    )


def test_package_root_does_not_reexport_docmesh_config_public_api():
    upstream_objects = {
        id(getattr(docmesh_config, name))
        for name in docmesh_config.__all__
    }
    reexported = {
        name
        for name in docmesh_py_core.__all__
        if id(getattr(docmesh_py_core, name)) in upstream_objects
    }

    assert reexported == set()


@pytest.mark.parametrize(
    ("facade_name", "canonical_name"),
    (
        ("docmesh_py_core.config", "docmesh_config"),
        ("docmesh_py_core.runtime_plan", "docmesh_config"),
        ("docmesh_py_core.factories", "docmesh_py_core.service_clients"),
        ("docmesh_py_core.factories", "docmesh_py_core.service_containers"),
        ("docmesh_py_core.factories", "docmesh_py_core.service_assembly"),
    ),
)
def test_compatibility_modules_reexport_canonical_objects(
    facade_name: str,
    canonical_name: str,
):
    facade = importlib.import_module(facade_name)
    canonical = importlib.import_module(canonical_name)
    symbols = set(facade.__all__) & vars(canonical).keys()

    assert symbols
    assert all(getattr(facade, symbol) is getattr(canonical, symbol) for symbol in symbols)


def test_sync_and_async_containers_preserve_public_service_key_types():
    configs = ServiceConfigs(common=CommonConfig())
    wrapped = ServiceClientWrapper(
        client=object(),
        healthcheck=lambda: True,
        service_name="sqlite",
    )

    bundle = ServiceBundle(
        configs=configs,
        clients={"sqlite": wrapped},
        selected_services=frozenset({"sqlite"}),
    )
    runtime = ServiceRuntime(
        configs=configs,
        clients={Service.SQLITE: wrapped},
        selected_services=frozenset({Service.SQLITE}),
    )

    assert bundle.selected_services == frozenset({"sqlite"})
    assert set(bundle.clients) == {"sqlite"}
    assert runtime.selected_services == frozenset({Service.SQLITE})
    assert set(runtime.clients) == {Service.SQLITE}
