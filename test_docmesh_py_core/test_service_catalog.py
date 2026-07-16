from __future__ import annotations

import pytest

from docmesh_py_core import factories
from docmesh_py_core.service_catalog import SERVICE_CATALOG, ServiceDescriptor
from docmesh_py_core.settings import SERVICE_CONFIG_TYPES


pytestmark = [pytest.mark.unit]


def test_factories_facade_reexports_service_catalog():
    assert factories.SERVICE_CATALOG is SERVICE_CATALOG
    assert factories.ServiceDescriptor is ServiceDescriptor


def test_catalog_and_settings_registry_cover_the_same_services():
    assert set(SERVICE_CATALOG) == set(SERVICE_CONFIG_TYPES)
    assert all(descriptor.service is service for service, descriptor in SERVICE_CATALOG.items())
    assert len({descriptor.order for descriptor in SERVICE_CATALOG.values()}) == len(SERVICE_CATALOG)
    assert all(
        descriptor.config_type is SERVICE_CONFIG_TYPES[service]
        for service, descriptor in SERVICE_CATALOG.items()
    )
