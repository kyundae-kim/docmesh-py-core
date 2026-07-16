import ast
import re
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _public_api_names() -> list[str]:
    module = ast.parse((PROJECT_ROOT / "docmesh_py_core" / "__init__.py").read_text())
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError("docmesh_py_core.__all__ is missing")


def test_api_reference_tracks_every_root_public_api() -> None:
    api_reference = (PROJECT_ROOT / "docs" / "api.md").read_text()
    inventory = api_reference.split("### 공개 API 추적 인벤토리", 1)[1].split(
        "### 공개 결과 및 오류 데이터 구조", 1
    )[0]
    tracked = set(re.findall(r"\| `([A-Za-z_][A-Za-z0-9_]*)` \|", inventory))

    assert tracked == set(_public_api_names())


def test_config_and_examples_link_to_the_public_api_inventory() -> None:
    api_reference_link = "./api.md#공개-api-추적-인벤토리"

    assert api_reference_link in (PROJECT_ROOT / "docs" / "config.md").read_text()
    assert api_reference_link in (PROJECT_ROOT / "docs" / "examples.md").read_text()
