from __future__ import annotations

import pytest

from docmesh_py_core.error_utils import exception_reason_code


pytestmark = [pytest.mark.unit]


@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        (RuntimeError(), "runtime_error"),
        (type("HTTPError", (Exception,), {})(), "h_t_t_p_error"),
        (type("", (Exception,), {})(), "error"),
    ],
)
def test_exception_reason_code_preserves_existing_error_type_conversion(exception, expected):
    assert exception_reason_code(exception) == expected
