from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
pytestmark = [pytest.mark.unit]


def test_readme_defines_runtime_plan_as_the_single_standard_bootstrap_path():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

    assert "`assemble_service_runtime()`을 일반 애플리케이션의 표준 bootstrap 진입점" in readme
    assert "`assemble_services()`는 동기 전용 direct API" in readme
    assert "legacy 선택 인자는 v0.4.0 제거를 목표" not in readme


def test_readme_assigns_startup_healthcheck_control_only_to_runtime_plan():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

    assert "startup healthcheck는 `RuntimePlan.healthcheck`만 제어" in readme
    assert "`DOCMESH_HEALTHCHECK_ENABLED`는 지원하지 않습니다" in readme
