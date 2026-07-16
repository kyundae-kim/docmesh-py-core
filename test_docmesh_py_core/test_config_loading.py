from __future__ import annotations

import pytest

from docmesh_py_core import config
from docmesh_py_core.config_loading import (
    ServiceConfigs,
    load_available_service_configs,
    load_service_configs,
)


pytestmark = [pytest.mark.unit]


def test_config_facade_reexports_loading_api():
    assert config.ServiceConfigs is ServiceConfigs
    assert config.load_service_configs is load_service_configs
    assert config.load_available_service_configs is load_available_service_configs


def test_mapping_loader_does_not_fall_back_to_process_environment(monkeypatch):
    monkeypatch.setenv("POSTGRES_HOST", "process-db")
    monkeypatch.setenv("POSTGRES_DB", "process")
    monkeypatch.setenv("POSTGRES_USER", "process")
    monkeypatch.setenv("POSTGRES_PASSWORD", "process")

    configs = load_service_configs(
        {"SQLITE_PATH": ":memory:"},
        services={"sqlite"},
    )

    assert configs.sqlite is not None
    assert configs.postgres is None
