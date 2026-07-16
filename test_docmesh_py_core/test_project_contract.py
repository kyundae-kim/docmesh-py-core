from __future__ import annotations

from pathlib import Path
import tomllib

import pytest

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

    assert 'uv run pytest -q test_docmesh_py_core' in test_guide
    assert 'uv run pytest -q -m "not integration"' in test_guide
    assert 'DOCMESH_ENV=integration uv run pytest -q -m integration' in test_guide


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


def test_integration_tests_use_shared_helpers_from_conftest():
    integration_tests = (PROJECT_ROOT / "test_docmesh_py_core" / "test_integration_services.py").read_text(encoding="utf-8")
    conftest = (PROJECT_ROOT / "test_docmesh_py_core" / "conftest.py").read_text(encoding="utf-8")

    assert "from test_docmesh_py_core.conftest import" in integration_tests
    assert "require_integration_environment" in integration_tests
    assert "docmesh_env_context" in integration_tests
    assert "KeycloakIntegrationConfig" in integration_tests
    assert "PostgresIntegrationConfig" in integration_tests
    assert "NatsIntegrationConfig" in integration_tests
    assert "integration_service_is_configured" in integration_tests
    assert "keycloak_integration_discovery_is_configured" in integration_tests
    assert "keycloak_integration_token_is_configured" in integration_tests
    assert "    service_is_configured," not in integration_tests
    assert "    keycloak_discovery_is_configured," not in integration_tests
    assert "    keycloak_token_is_configured," not in integration_tests
    assert "activate_service_env" not in conftest
    assert "activated_service_env" not in conftest


def test_integration_test_module_documents_explicit_docmesh_env_gate():
    integration_tests = (PROJECT_ROOT / "test_docmesh_py_core" / "test_integration_services.py").read_text(encoding="utf-8")
    conftest = (PROJECT_ROOT / "test_docmesh_py_core" / "conftest.py").read_text(encoding="utf-8")

    assert 'pytestmark = [pytest.mark.integration]' in integration_tests
    assert 'INTEGRATION_ENV_NAME = "integration"' in conftest
    assert 'current_env != INTEGRATION_ENV_NAME' in conftest
    assert 'pytest.skip("Set DOCMESH_ENV=integration to run real-service integration tests")' in conftest


def test_common_integration_config_only_reads_dedicated_integration_file_before_process_env():
    conftest = (PROJECT_ROOT / "test_docmesh_py_core" / "conftest.py").read_text(encoding="utf-8")

    assert "parse_env_file(ROOT / 'env' / 'integration.env')" in conftest
    assert 'CommonIntegrationConfig()' in conftest
    assert 'ROOT / ".env"' not in conftest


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


def test_docs_and_contracts_use_docmesh_env_integration_selector_consistently():
    test_guide = (PROJECT_ROOT / "docs" / "test.md").read_text(encoding="utf-8")
    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")

    assert 'DOCMESH_ENV=integration uv run pytest -q -m integration' in test_guide
    assert '별도 플래그가 아니라 `DOCMESH_ENV=integration`' in test_guide
    assert 'DOCMESH_ENV=development' in env_example


def test_package_root_exports_service_specific_config_api_and_docs_document_loader_flow():
    package_init = (PROJECT_ROOT / "docmesh_py_core" / "__init__.py").read_text(encoding="utf-8")
    api_doc = (PROJECT_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    examples_doc = (PROJECT_ROOT / "docs" / "examples.md").read_text(encoding="utf-8")
    config_doc = (PROJECT_ROOT / "docs" / "config.md").read_text(encoding="utf-8")
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

    assert '"load_common_config"' not in package_init
    assert '"require_keycloak_config"' not in package_init
    assert '"require_langfuse_config"' not in package_init
    assert '"load_postgres_config"' not in package_init
    assert '"require_postgres_config"' not in package_init
    assert '"require_sqlite_config"' not in package_init
    assert '"load_keycloak_config"' not in package_init
    assert '"load_minio_config"' not in package_init
    assert '"load_milvus_config"' not in package_init
    assert '"load_ollama_config"' not in package_init
    assert '"load_nats_config"' not in package_init
    assert '"load_settings"' not in package_init
    assert '"create_postgres_client"' in package_init
    assert '"create_sqlite_client"' in package_init
    assert '"close_service_clients"' in package_init
    assert '"ServiceConfigs"' in package_init
    assert '"load_service_configs"' in package_init
    assert '"KeycloakConfig"' in package_init
    assert '"CommonConfig"' in package_init
    assert '### Direct API용 config entrypoint' in api_doc
    assert 'KeycloakAuthService(keycloak)' in api_doc
    assert 'create_postgres_client' in api_doc
    assert 'close_service_clients' in api_doc
    assert 'CommonConfig()' in api_doc
    assert 'KeycloakConfig()' in api_doc
    assert 'require_postgres_config' not in api_doc
    assert 'require_sqlite_config' not in api_doc
    assert 'load_keycloak_config' not in api_doc
    assert 'load_minio_config' not in api_doc
    assert 'load_milvus_config' not in api_doc
    assert 'load_ollama_config' not in api_doc
    assert 'load_nats_config' not in api_doc
    assert '서비스별 config class를 직접 쓰는 예시' in examples_doc
    assert 'KeycloakConfig()' in examples_doc
    assert '서비스별 config class(`CommonConfig`, `KeycloakConfig`, `LangfuseConfig`, `PostgresConfig`, `SqliteConfig` 등)' in config_doc
    assert 'load_settings' not in config_doc
    assert '이 패키지는 **assembly-first, direct-api-when-needed** 정책을 따릅니다.' in readme
    assert '### A. 권장: 동기 서비스 assembly 경로' in readme
    assert '### C. 필요 시: 서비스별 direct API 경로' in readme
    assert 'KeycloakAuthService(keycloak)' in readme
    assert '`assemble_services()` 또는 `assemble_service_runtime()`을 우선 권장합니다.' in readme
    assert '서비스별 config/factory API는 direct-api-when-needed 경로로 유지합니다.' in readme
    assert 'create_*_client()' in readme


def test_integration_examples_use_service_specific_keycloak_loader_and_scoped_settings_loading():
    integration_tests = (PROJECT_ROOT / "test_docmesh_py_core" / "test_integration_services.py").read_text(encoding="utf-8")

    assert 'KeycloakIntegrationDiscoveryConfig' in integration_tests
    assert 'KeycloakIntegrationConfig' in integration_tests
    assert 'postgres = PostgresIntegrationConfig()' in integration_tests
    assert 'create_postgres_client(postgres)' in integration_tests
    assert 'with docmesh_env_context(' in integration_tests
    assert 'sqlite = SqliteIntegrationConfig()' in integration_tests
    assert 'nats = NatsIntegrationConfig()' in integration_tests
    assert 'create_nats_client(nats)' in integration_tests


def test_non_integration_test_modules_declare_documented_pytest_slices():

    expected_module_markers = {
        'test_settings_contracts.py': 'pytestmark = [pytest.mark.unit]',
        'test_config_loading_contracts.py': 'pytestmark = [pytest.mark.unit]',
        'test_config_diagnostics_contracts.py': 'pytestmark = [pytest.mark.unit]',
        'test_integration_config_contracts.py': 'pytestmark = [pytest.mark.unit]',
        'test_env_example.py': 'pytestmark = [pytest.mark.unit]',
        'test_service_clients_contracts.py': 'pytestmark = [pytest.mark.unit]',
        'test_service_factories_contracts.py': 'pytestmark = [pytest.mark.unit]',
        'test_service_containers_contracts.py': 'pytestmark = [pytest.mark.unit]',
        'test_service_assembly_contracts.py': 'pytestmark = [pytest.mark.unit]',
        'test_health.py': 'pytestmark = [pytest.mark.unit, pytest.mark.health]',
        'test_keycloak.py': 'pytestmark = [pytest.mark.unit, pytest.mark.keycloak]',
        'test_observability.py': 'pytestmark = [pytest.mark.unit]',
        'test_keycloak_provisioning.py': 'pytestmark = [pytest.mark.unit, pytest.mark.keycloak]',
        'test_project_contract.py': 'pytestmark = [pytest.mark.unit]',
        'test_runtime_plan.py': 'pytestmark = [pytest.mark.unit]',
        'test_security.py': 'pytestmark = [pytest.mark.unit, pytest.mark.security, pytest.mark.keycloak]',
    }

    for file_name, marker_snippet in expected_module_markers.items():
        content = (PROJECT_ROOT / 'test_docmesh_py_core' / file_name).read_text(encoding='utf-8')
        assert marker_snippet in content, file_name


def test_security_and_provisioning_test_files_cover_documented_regression_scenarios():
    security_test = (PROJECT_ROOT / 'test_docmesh_py_core' / 'test_security.py').read_text(encoding='utf-8')
    provisioning_test = (PROJECT_ROOT / 'test_docmesh_py_core' / 'test_keycloak_provisioning.py').read_text(encoding='utf-8')

    assert 'test_keycloak_auth_service_masks_temporary_failures' in security_test
    assert 'test_mask_sensitive_value_masks_raw_bearer_tokens' in security_test
    assert 'test_keycloak_provisioner_is_idempotent_when_resources_already_exist' in provisioning_test
    assert 'test_keycloak_provisioner_does_not_delete_unspecified_resources' in provisioning_test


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

    assert "v0.2.0 기준 주요 기능" in readme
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


def test_examples_cover_service_assembly_alternatives_jwt_and_provisioning():
    examples = (PROJECT_ROOT / "docs" / "examples.md").read_text(encoding="utf-8")

    for snippet in (
        "assemble_services(",
        'one_of=({"postgres", "sqlite"},)',
        'runtime.require("nats")',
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
