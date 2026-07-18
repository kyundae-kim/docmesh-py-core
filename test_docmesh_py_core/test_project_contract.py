from __future__ import annotations

import ast
from pathlib import Path
import re
import tomllib

import pytest

import docmesh_py_core

from test_docmesh_py_core import conftest as test_conftest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


pytestmark = [pytest.mark.unit]


def test_pytest_markers_are_registered_for_documented_test_slices():
    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    markers = set(pyproject["tool"]["pytest"]["ini_options"]["markers"])

    expected_markers = {
        "unit: mark test as unit test (no external network dependencies)",
        "integration: mark test as integration test (requires external services)",
        "security: mark test as security-focused regression coverage",
        "keycloak: mark test as Keycloak-specific coverage",
        "health: mark test as service health-check coverage",
    }

    assert expected_markers.issubset(markers)


def test_test_guide_documents_uv_run_pytest_contract():
    test_guide = (PROJECT_ROOT / "docs" / "test.md").read_text(encoding="utf-8")

    assert 'uv run pytest -q -m "not integration"' in test_guide
    assert 'uv run pytest -q -m integration' in test_guide


def test_postgres_documentation_and_examples_prefer_individual_connection_fields():
    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    api_reference = (PROJECT_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    config_guide = (PROJECT_ROOT / "docs" / "config.md").read_text(encoding="utf-8")
    examples = (PROJECT_ROOT / "docs" / "examples.md").read_text(encoding="utf-8")
    test_guide = (PROJECT_ROOT / "docs" / "test.md").read_text(encoding="utf-8")

    assert "POSTGRES_DSN=" not in env_example
    assert "POSTGRES_HOST=postgres.example.com" in env_example
    assert "POSTGRES_DSN" not in examples
    assert "POSTGRES_DSN" not in test_guide
    assert "POSTGRES_DSN`은 deprecated" in api_reference
    assert "POSTGRES_DSN`은 deprecated" in config_guide


def test_legacy_and_compatibility_documentation_has_an_explicit_removal_policy():
    srs = (PROJECT_ROOT / "docs" / "srs.md").read_text(encoding="utf-8")
    api_reference = (PROJECT_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    config_guide = (PROJECT_ROOT / "docs" / "config.md").read_text(encoding="utf-8")
    examples = (PROJECT_ROOT / "docs" / "examples.md").read_text(encoding="utf-8")
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

    assert "기본 Grant는 `password`" in srs
    assert "`client_credentials` grant도 명시적으로 지원" in srs
    assert "v0.4.0" in api_reference
    assert "v0.4.0" in config_guide
    assert "RuntimePlan" in examples
    assert "호환 facade" in api_reference
    assert "호환 facade" in readme


def test_test_guide_example_structure_has_dedicated_security_and_provisioning_files():
    security_test = PROJECT_ROOT / "test_docmesh_py_core" / "test_security.py"
    provisioning_test = PROJECT_ROOT / "test_docmesh_py_core" / "test_keycloak_provisioning.py"

    assert security_test.exists()
    assert provisioning_test.exists()


def test_keycloak_related_tests_are_split_by_concern():
    keycloak_test = (PROJECT_ROOT / "test_docmesh_py_core" / "test_keycloak.py").read_text(encoding="utf-8")
    security_test = (PROJECT_ROOT / "test_docmesh_py_core" / "test_security.py").read_text(encoding="utf-8")
    provisioning_test = (PROJECT_ROOT / "test_docmesh_py_core" / "test_keycloak_provisioning.py").read_text(encoding="utf-8")

    assert "KeycloakProvisioner" not in keycloak_test
    assert "mask" in security_test.lower()
    assert "KeycloakProvisioner" in provisioning_test


def test_unit_test_conftest_centralizes_environment_isolation():
    conftest = (PROJECT_ROOT / "test_docmesh_py_core" / "conftest.py").read_text(encoding="utf-8")

    assert "DOCMESH_ENV_PREFIXES" in conftest
    assert "clear_docmesh_environment_for_unit_tests" in conftest
    assert "request.node.get_closest_marker(\"integration\")" in conftest
    assert "monkeypatch.delenv(env_key, raising=False)" in conftest


def test_integration_helper_has_environment_identity_check():
    integration_tests = (PROJECT_ROOT / "test_docmesh_py_core" / "test_integration_services.py").read_text(encoding="utf-8")
    conftest = (PROJECT_ROOT / "test_docmesh_py_core" / "conftest.py").read_text(encoding="utf-8")

    assert 'pytestmark = [pytest.mark.integration]' in integration_tests
    assert 'INTEGRATION_ENV_NAME = "integration"' in conftest
    assert 'current_env != INTEGRATION_ENV_NAME' in conftest
    assert 'pytest.skip("Set DOCMESH_ENV=integration to run real-service integration tests")' in conftest


def test_integration_common_config_returns_common_integration_settings_object(monkeypatch: pytest.MonkeyPatch):
    class FakeCommonIntegrationConfig:
        env = "integration"
        healthcheck_enabled = True

    monkeypatch.setattr(test_conftest, "CommonIntegrationConfig", FakeCommonIntegrationConfig)
    monkeypatch.setattr(test_conftest, "parse_env_file", lambda _: {})

    env = test_conftest.integration_common_config()

    assert isinstance(env, FakeCommonIntegrationConfig)


def test_integration_helpers_use_integration_settings_object(monkeypatch: pytest.MonkeyPatch):
    class FakeCommon:
        env = "integration"
        healthcheck_enabled = True

    class FakeKeycloak:
        model_fields = {
            "url": None,
            "realm": None,
            "client_id": None,
            "client_secret": None,
            "token_grant_type": None,
            "token_username": None,
            "token_password": None,
        }
        url = "http://keycloak:8080"
        realm = "docmesh"
        client_id = "py-core"
        client_secret = "secret"
        token_grant_type = "password"
        token_username = "tester"
        token_password = "pw"

        @classmethod
        def env_key(cls, field_name: str) -> str:
            return f"KEYCLOAK_{field_name.upper()}"

    class FakePostgres:
        model_fields = {"dsn": None, "host": None, "db": None, "user": None, "password": None}
        dsn = None
        host = "postgres"
        db = "postgres"
        user = "postgres"
        password = "postgres"

        @classmethod
        def env_key(cls, field_name: str) -> str:
            return f"POSTGRES_{field_name.upper()}"

    class FakeLangfuse:
        model_fields = {"enabled": None, "host": None, "public_key": None, "secret_key": None}
        enabled = False
        host = "http://langfuse"
        public_key = "pk"
        secret_key = "sk"

        @classmethod
        def env_key(cls, field_name: str) -> str:
            return f"LANGFUSE_{field_name.upper()}"

    class FakeNats:
        model_fields = {"servers": None}
        servers = ["nats://nats:4222"]

        @classmethod
        def env_key(cls, field_name: str) -> str:
            return f"NATS_{field_name.upper()}"

    class FakeIntegrationSettings:
        docmesh_env = "integration"
        common = FakeCommon()
        keycloak = FakeKeycloak()
        postgres = FakePostgres()
        langfuse = FakeLangfuse()
        nats = FakeNats()
        minio = None
        milvus = None
        ollama = None

    monkeypatch.setattr(test_conftest, "parse_env_file", lambda _: {})
    monkeypatch.setattr(test_conftest, "CommonIntegrationConfig", FakeCommon)
    monkeypatch.setattr(test_conftest, "KeycloakIntegrationDiscoveryConfig", FakeKeycloak)
    monkeypatch.setattr(test_conftest, "KeycloakIntegrationConfig", FakeKeycloak)
    monkeypatch.setitem(test_conftest.INTEGRATION_SERVICE_CONFIG_CLASSES, "keycloak", FakeKeycloak)
    monkeypatch.setitem(test_conftest.INTEGRATION_SERVICE_CONFIG_CLASSES, "postgres", FakePostgres)
    monkeypatch.setitem(test_conftest.INTEGRATION_SERVICE_CONFIG_CLASSES, "langfuse", FakeLangfuse)
    monkeypatch.setitem(test_conftest.INTEGRATION_SERVICE_CONFIG_CLASSES, "nats", FakeNats)

    test_conftest.require_integration_environment()
    assert test_conftest.keycloak_integration_discovery_is_configured() is True
    assert test_conftest.keycloak_integration_token_is_configured() is True
    assert test_conftest.integration_service_is_configured("postgres") is True
    assert test_conftest.integration_service_is_configured("nats") is True
    assert test_conftest.integration_service_is_configured("langfuse") is False
    assert test_conftest.integration_service_env("keycloak")["KEYCLOAK_URL"] == "http://keycloak:8080"
    assert test_conftest.integration_service_env("nats")["NATS_SERVERS"] == "nats://nats:4222"


def test_docs_describe_marker_selection_and_integration_environment_identity():
    test_guide = (PROJECT_ROOT / "docs" / "test.md").read_text(encoding="utf-8")
    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")

    assert 'uv run pytest -q -m integration' in test_guide
    assert '`DOCMESH_ENV=integration`은 별도의 opt-in 실행 플래그가 아닙니다' in test_guide
    assert 'DOCMESH_ENV=development' in env_example


def test_package_declares_mandatory_service_dependencies_and_public_result_types():
    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    service_packages = ("langfuse", "minio", "nats-py", "ollama", "psycopg", "pymilvus", "sqlalchemy")
    assert "optional-dependencies" not in project
    assert all(name in " ".join(project["dependencies"]) for name in service_packages)
    from docmesh_py_core import ProvisioningResult
    assert ProvisioningResult.__name__ == "ProvisioningResult"


def test_api_examples_do_not_print_tokens_or_mutate_validated_config():
    examples = (PROJECT_ROOT / "docs" / "examples.md").read_text(encoding="utf-8")

    assert "print(token.access_token)" not in examples
    assert 'keycloak.token_grant_type = "password"' not in examples
    assert "bool(token.access_token)" in examples
    assert "KEYCLOAK_TOKEN_GRANT_TYPE=password" in examples


def test_health_endpoint_example_returns_service_unavailable_with_full_result():
    examples = (PROJECT_ROOT / "docs" / "examples.md").read_text(encoding="utf-8")

    assert "JSONResponse" in examples
    assert "status_code=503" in examples
    assert "exc.result.to_dict()" in examples


def test_runtime_plan_catalog_and_service_recipes_are_documented():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    api_doc = (PROJECT_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    config_doc = (PROJECT_ROOT / "docs" / "config.md").read_text(encoding="utf-8")
    examples = (PROJECT_ROOT / "docs" / "examples.md").read_text(encoding="utf-8")

    assert "v0.3.0 기준 주요 기능" in readme
    assert "RuntimePlan" in readme
    assert "ServiceDescriptor" in api_doc
    assert "SERVICE_CATALOG" in api_doc
    assert "production_placeholder" in config_doc
    for service in ("Keycloak", "PostgreSQL", "SQLite", "MinIO", "Milvus", "Ollama", "Langfuse", "NATS"):
        assert f"### {service}" in examples
    assert "runtime.require(Service.SQLITE)" in examples


def test_api_and_config_docs_describe_health_and_optional_nats_auth_precisely():
    api_doc = (PROJECT_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    config_doc = (PROJECT_ROOT / "docs" / "config.md").read_text(encoding="utf-8")

    assert "`HealthCheckError.status`는 첫 번째 required 서비스 실패 상태" in api_doc
    assert "`HealthCheckError.failures`는 실패한 required 서비스 전체" in api_doc
    assert "인증 없이 연결하거나, 인증이 필요한 경우 아래 셋 중 최대 하나만 선택" in config_doc


def test_api_reference_documents_public_result_fields_and_extension_hooks():
    api_doc = (PROJECT_ROOT / "docs" / "api.md").read_text(encoding="utf-8")

    for heading in (
        "### 공개 결과 및 오류 데이터 구조",
        "#### `AccessTokenResult`",
        "#### `ProvisioningResult`",
        "#### `ConfigIssue`",
        "#### `ServiceCloseFailure`",
        "### Factory 확장 hook",
        "### 주요 예외 및 cleanup 계약",
    ):
        assert heading in api_doc
    for field_name in ("refresh_token", "planned", "remediation", "runtime_defaults"):
        assert f"`{field_name}`" in api_doc


def test_api_reference_package_root_imports_match_public_api_exactly():
    api_doc = (PROJECT_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    import_block = re.search(
        r"```python\nfrom docmesh_py_core import \(\n(?P<body>.*?)\n\)\n```",
        api_doc,
        re.DOTALL,
    )

    assert import_block is not None
    documented = {
        line.strip().removesuffix(",")
        for line in import_block.group("body").splitlines()
        if line.strip()
    }
    assert documented == set(docmesh_py_core.__all__)


def test_requirements_and_api_docs_cover_current_runtime_error_contract():
    prd = (PROJECT_ROOT / "docs" / "prd.md").read_text(encoding="utf-8")
    srs = (PROJECT_ROOT / "docs" / "srs.md").read_text(encoding="utf-8")
    api_doc = (PROJECT_ROOT / "docs" / "api.md").read_text(encoding="utf-8")

    assert "기본 grant는 `password`" in prd
    for symbol in (
        "ServiceSelection",
        "ServiceHandle",
        "UnknownServiceError",
        "ServiceNotSelectedError",
        "ServiceNotInitializedError",
        "StartupCheckError",
        "ShutdownError",
    ):
        assert f"`{symbol}`" in api_doc
    assert "RuntimePlan" in prd
    assert "RuntimePlan" in srs


def test_srs_requires_service_connection_settings_to_come_from_environment_only():
    srs = (PROJECT_ROOT / "docs" / "srs.md").read_text(encoding="utf-8")

    assert "모든 서비스 연결 설정은 프로세스 환경변수에서 직접 읽어야 한다" in srs
    assert "호출자가 제공한 환경값 mapping 또는 개별 인자로 연결 설정을 주입하면 안 된다" in srs


def test_test_guide_inventory_contains_every_current_test_module():
    test_guide = (PROJECT_ROOT / "docs" / "test.md").read_text(encoding="utf-8")
    test_modules = sorted(
        path.name for path in (PROJECT_ROOT / "test_docmesh_py_core").glob("test_*.py")
    )

    for module in test_modules:
        assert module in test_guide


def test_documentation_relative_links_resolve_and_python_blocks_parse():
    documents = [PROJECT_ROOT / "README.md", *sorted((PROJECT_ROOT / "docs").glob("*.md"))]
    markdown_link = re.compile(r"\[[^]]+\]\((?P<target>[^)]+)\)")
    python_block = re.compile(r"```python\n(?P<code>.*?)```", re.DOTALL)

    for document in documents:
        contents = document.read_text(encoding="utf-8")
        for match in markdown_link.finditer(contents):
            target = match.group("target").split("#", 1)[0]
            if not target or "://" in target:
                continue
            assert (document.parent / target).resolve().exists(), (
                f"Broken relative link in {document.relative_to(PROJECT_ROOT)}: {target}"
            )
        for index, match in enumerate(python_block.finditer(contents), start=1):
            ast.parse(
                match.group("code"),
                filename=f"{document.relative_to(PROJECT_ROOT)}:python-block-{index}",
            )


def test_docs_describe_current_integration_selection_and_real_test_files():
    test_guide = (PROJECT_ROOT / "docs" / "test.md").read_text(encoding="utf-8")

    assert 'uv run pytest -q -m "not integration"' in test_guide
    assert "실질적인 테스트 선택 기준은 pytest `integration` marker" in test_guide
    assert "`DOCMESH_ENV=integration`은 별도의 opt-in 실행 플래그가 아닙니다" in test_guide
    assert "test_service_factories.py" not in test_guide
    assert "test_service_factories_contracts.py" in test_guide


def test_api_and_config_docs_cover_runtime_edge_contracts():
    api_doc = (PROJECT_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    config_doc = (PROJECT_ROOT / "docs" / "config.md").read_text(encoding="utf-8")

    for phrase in (
        "`ServiceBundle`은 문자열 키",
        "`ServiceRuntime`은 `Service` enum 키",
        "`connect()`가 반환한 연결은 호출자가 종료",
        "이미 종료된 임시 연결",
        "`asyncio.TimeoutError`가 직접 전파",
    ):
        assert phrase in api_doc
    assert "`LANGFUSE_MAX_RETRIES`는 현재 설정 파싱과 검증에만 사용" in config_doc


def test_examples_cover_service_assembly_alternatives_jwt_and_provisioning():
    examples = (PROJECT_ROOT / "docs" / "examples.md").read_text(encoding="utf-8")

    for snippet in (
        "assemble_services(",
        'one_of=({"postgres", "sqlite"},)',
        "runtime.require(Service.NATS)",
        "extract_user_info(",
        "KeycloakProvisioner(",
        "provisioner.provision()",
    ):
        assert snippet in examples


def test_config_guide_distinguishes_runtime_wiring_and_links_env_template():
    config_doc = (PROJECT_ROOT / "docs" / "config.md").read_text(encoding="utf-8")

    assert "[`.env.example`](../.env.example)" in config_doc
    assert "### 설정값 적용 단계" in config_doc
    assert "`DOCMESH_HEALTHCHECK_ENABLED`는 `check_on_startup`에 자동 연결되지 않습니다" in config_doc
    for heading in ("#### MinIO 객체 저장소", "#### Milvus 벡터 저장소", "#### Ollama 모델 서비스"):
        assert heading in config_doc
