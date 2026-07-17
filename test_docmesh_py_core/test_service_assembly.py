from __future__ import annotations

import pytest

from docmesh_py_core import factories
from docmesh_py_core.service_assembly import assemble_service_runtime, assemble_services


pytestmark = [pytest.mark.unit]


def test_factories_facade_reexports_service_assembly():
    assert factories.assemble_services is assemble_services
    assert factories.assemble_service_runtime is assemble_service_runtime
