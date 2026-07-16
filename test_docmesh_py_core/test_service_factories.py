from __future__ import annotations

from unittest.mock import Mock

import pytest

from docmesh_py_core import factories
from docmesh_py_core.config import SqliteConfig
from docmesh_py_core.service_clients import ServiceClientWrapper
from docmesh_py_core.service_factories import create_sqlite_client


pytestmark = [pytest.mark.unit]


def test_factories_facade_reexports_concrete_service_factories():
    assert factories.create_sqlite_client is create_sqlite_client


def test_sqlite_factory_builds_wrapper_without_opening_connection():
    engine = Mock()
    engine.dispose = Mock()
    engine_factory = Mock(return_value=engine)

    wrapper = create_sqlite_client(
        SqliteConfig(path=":memory:"),
        client_factory=engine_factory,
        configure_engine=lambda *_: None,
    )

    assert isinstance(wrapper, ServiceClientWrapper)
    assert wrapper.client is engine
    engine_factory.assert_called_once()
