from __future__ import annotations

from unittest.mock import Mock

import pytest

from docmesh_py_core import factories
from docmesh_py_core.service_clients import (
    NatsConnectionBuilder,
    ServiceClientProtocol,
    ServiceClientWrapper,
    ServiceClientWrapperError,
)


pytestmark = [pytest.mark.unit]


def test_factories_facade_reexports_service_client_types():
    assert factories.ServiceClientWrapper is ServiceClientWrapper
    assert factories.ServiceClientProtocol is ServiceClientProtocol
    assert factories.ServiceClientWrapperError is ServiceClientWrapperError
    assert factories.NatsConnectionBuilder is NatsConnectionBuilder


def test_service_client_wrapper_delegates_to_underlying_client():
    client = Mock()
    client.answer = 42
    wrapper = ServiceClientWrapper(
        client=client,
        healthcheck=lambda: True,
        service_name="example",
    )

    assert wrapper.answer == 42
    assert wrapper.check() is True
