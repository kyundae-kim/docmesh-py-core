from __future__ import annotations

import importlib
from pathlib import Path
import tomllib
from types import ModuleType

import pytest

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


@pytest.mark.parametrize(
    ("facade_name", "canonical_name"),
    (
        ("docmesh_py_core.config", "docmesh_config"),
        ("docmesh_py_core.runtime_plan", "docmesh_config"),
        ("docmesh_py_core", "docmesh_config.plan_metadata"),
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


def test_distribution_metadata_uses_installable_immutable_docmesh_config_source():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert (
        "docmesh-config @ git+https://github.com/kyundae-kim/docmesh-config.git@v0.1.0"
        in project["project"]["dependencies"]
    )
    assert "sources" not in project.get("tool", {}).get("uv", {})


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
