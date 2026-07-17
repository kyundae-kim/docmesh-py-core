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
