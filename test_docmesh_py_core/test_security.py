from __future__ import annotations

from unittest.mock import Mock

import pytest


from docmesh_py_core.keycloak import (
    KeycloakAuthService,
    KeycloakTokenAuthenticationError,
    KeycloakTokenTemporaryError,
)
from docmesh_py_core.security import mask_sensitive_value
from test_docmesh_py_core.conftest import keycloak_env, load_test_service_configs


pytestmark = [pytest.mark.unit, pytest.mark.security, pytest.mark.keycloak]


def _settings() -> object:
    return load_test_service_configs(
        keycloak_env(overrides={
            "KEYCLOAK_TOKEN_GRANT_TYPE": "client_credentials",
            "KEYCLOAK_PROVISIONING_ENABLED": "true",
            "KEYCLOAK_ADMIN_CLIENT_SECRET": "admin-secret",
            "KEYCLOAK_REALM_ROLES": "reader,writer",
            "KEYCLOAK_CLIENT_ROLES": "admin",
        }),
        services={"keycloak"},
    )


def test_keycloak_auth_service_masks_authentication_failures():
    http_client = Mock()
    http_client.post.return_value = {
        "status_code": 401,
        "json": {"error_description": "client_secret invalid-secret"},
    }

    auth = KeycloakAuthService(_settings().keycloak, http_client=http_client)

    with pytest.raises(KeycloakTokenAuthenticationError) as exc_info:
        auth.fetch_access_token()

    assert "invalid-secret" not in str(exc_info.value)
    assert "***" in str(exc_info.value)


def test_keycloak_auth_service_masks_temporary_failures():
    http_client = Mock()
    http_client.post.return_value = {
        "status_code": 503,
        "json": {"error_description": "access_token raw-token-value client_secret leaked-secret"},
    }

    auth = KeycloakAuthService(_settings().keycloak, http_client=http_client)

    with pytest.raises(KeycloakTokenTemporaryError) as exc_info:
        auth.fetch_access_token()

    message = str(exc_info.value)
    assert "raw-token-value" not in message
    assert "leaked-secret" not in message
    assert "***" in message


def test_mask_sensitive_value_masks_raw_bearer_tokens():
    raw_bearer_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyLTEyMyIsInRva2VuIjoiYWJjMTIzIn0.signature"

    assert mask_sensitive_value(raw_bearer_token) == "***"


def test_mask_sensitive_value_preserves_non_sensitive_diagnostics():
    assert mask_sensitive_value("connection refused by upstream") == "connection refused by upstream"


def test_keycloak_config_repr_does_not_expose_password_grant_secret():
    settings = _settings()
    settings.keycloak.token_password = "password-grant-secret"

    assert "password-grant-secret" not in repr(settings.keycloak)
