from __future__ import annotations

from typing import get_type_hints
from unittest.mock import Mock

import pytest

from docmesh_py_core.config import CommonConfig, ServiceConfigs
from docmesh_py_core.service_clients import ServiceClientWrapper
from docmesh_py_core.service_containers import ServiceBundle
from docmesh_py_core.runtime_plan import Service


pytestmark = [pytest.mark.unit]


def test_service_bundle_owns_and_closes_selected_clients():
    client = Mock()
    wrapper = ServiceClientWrapper(
        client=client,
        healthcheck=lambda: True,
        service_name="sqlite",
    )
    bundle = ServiceBundle(
        configs=ServiceConfigs(common=CommonConfig()),
        clients={"sqlite": wrapper},
        selected_services=frozenset({"sqlite"}),
    )

    assert bundle.get_client(Service.SQLITE) is wrapper
    bundle.close()
    client.close.assert_called_once_with()


def test_service_bundle_get_client_accepts_typed_or_string_service_keys():
    annotation = get_type_hints(ServiceBundle.get_client)["service"]

    assert annotation == Service | str
