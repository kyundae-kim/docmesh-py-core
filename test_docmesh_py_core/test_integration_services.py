from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
from typing import Any
from urllib.request import urlopen

import pytest

from docmesh_py_core.factories import (
    create_langfuse_client,
    create_milvus_client,
    create_minio_client,
    create_nats_client,
    create_ollama_client,
    create_postgres_client,
    create_sqlite_client,
    create_keycloak_client,
    create_nats_client,
)
from docmesh_py_core.keycloak import KeycloakAuthService
from test_docmesh_py_core.conftest import (
    docmesh_env_context,
    integration_service_is_configured,
    keycloak_integration_discovery_is_configured,
    keycloak_integration_token_is_configured,
    require_integration_environment,
)
from docmesh_py_core.config import (
    KeycloakDiscoveryConfig,
    KeycloakConfig,
    LangfuseConfig,
    MilvusConfig,
    MinioConfig,
    OllamaConfig,
    PostgresConfig,
    SqliteConfig,
    NatsConfig,
)


pytestmark = [pytest.mark.integration]


def _fetch_real_access_token(
    keycloak: KeycloakConfig,
    *,
    allowed_algorithms: list[str] | None = None,
):
    auth = KeycloakAuthService(keycloak, allowed_algorithms=allowed_algorithms)
    fetch_kwargs = {}
    if keycloak.token_grant_type == "password":
        fetch_kwargs = {
            "username": keycloak.token_username,
            "password": keycloak.token_password,
        }
    return auth, auth.fetch_access_token(**fetch_kwargs)


@pytest.mark.keycloak
def test_keycloak_oidc_discovery_endpoint_is_reachable():
    if not keycloak_integration_discovery_is_configured():
        pytest.skip("KEYCLOAK_URL/KEYCLOAK_REALM not configured for integration testing")

    settings = KeycloakDiscoveryConfig()

    issuer = f"{settings.url.rstrip('/')}/realms/{settings.realm}"
    discovery_url = f"{issuer}/.well-known/openid-configuration"

    with urlopen(discovery_url, timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8"))

    assert payload["issuer"] == issuer
    assert payload["token_endpoint"].startswith(issuer)
    assert payload["jwks_uri"].startswith(issuer)


@pytest.mark.keycloak
def test_keycloak_fetch_access_token_against_real_service():
    if not keycloak_integration_token_is_configured():
        pytest.skip("Keycloak token grant settings are incomplete for integration testing")

    keycloak = KeycloakConfig()
    _, token = _fetch_real_access_token(keycloak)

    assert token.access_token
    assert token.token_type
    assert token.expires_in > 0


@pytest.mark.keycloak
def test_keycloak_extract_user_info_from_real_access_token():
    if not keycloak_integration_token_is_configured():
        pytest.skip("Keycloak token grant settings are incomplete for integration testing")

    keycloak = KeycloakConfig()
    auth, token = _fetch_real_access_token(keycloak, allowed_algorithms=["RS256"])
    user = auth.extract_user_info(token.access_token)

    assert user.sub
    assert user.claims["iss"] == auth.issuer
    assert user.claims["exp"] > 0


@pytest.mark.health
def test_sqlite_wrapper_check_with_local_memory_database():
    with docmesh_env_context(
        {
            "DOCMESH_ENV": "integration",
            "SQLITE_PATH": ":memory:",
        },
    ):
        sqlite = SqliteConfig()
        client = create_sqlite_client(sqlite)
        try:
            result = client.check()
        finally:
            client.close()

    assert result is not None


@pytest.mark.health
@pytest.mark.parametrize(
    ("service_name", "config_type", "client_factory"),
    [
        pytest.param("keycloak", KeycloakConfig, create_keycloak_client, id="keycloak"),
        pytest.param("postgres", PostgresConfig, create_postgres_client, id="postgres"),
        pytest.param("sqlite", SqliteConfig, create_sqlite_client, id="sqlite"),
        pytest.param("minio", MinioConfig, create_minio_client, id="minio"),
        pytest.param("milvus", MilvusConfig, create_milvus_client, id="milvus"),
        pytest.param("ollama", OllamaConfig, create_ollama_client, id="ollama"),
        pytest.param("langfuse", LangfuseConfig, create_langfuse_client, id="langfuse"),
        pytest.param("nats", NatsConfig, create_nats_client, id="nats"),
    ],
)
def test_sync_wrapper_check_against_real_service(
    service_name: str,
    config_type: type,
    client_factory: Callable[[Any], Any],
):
    require_integration_environment()
    if not integration_service_is_configured(service_name):
        pytest.skip(f"{service_name} integration settings are not configured or the service is disabled")

    client = client_factory(config_type())
    assert client is not None
    try:
        result = client.check()
    finally:
        client.close()

    assert result is not None


@pytest.mark.health
def test_nats_builder_check_against_real_service():
    require_integration_environment()
    if not integration_service_is_configured("nats"):
        pytest.skip("NATS integration settings are not configured")

    nats = NatsConfig()
    builder = create_nats_client(nats)

    result = asyncio.run(builder.check())

    assert result is not None
