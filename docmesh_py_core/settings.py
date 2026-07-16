from __future__ import annotations

import logging
import warnings
from types import MappingProxyType
from typing import Annotated, Any, Literal, TypeVar

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from .function_logging import log_function_boundary
from .runtime_plan import Service


logger = logging.getLogger(__name__)

CsvList = Annotated[list[str], NoDecode]
SettingsT = TypeVar('SettingsT', bound='DocmeshBaseSettings')
SUPPORTED_SERVICES = frozenset(service.value for service in Service)

class DocmeshBaseSettings(BaseSettings):
    """Base environment settings with shared parsing and env-key helpers."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False)

    @classmethod
    @log_function_boundary()
    def env_key(cls, field_name: str) -> str:
        prefix = cls.model_config.get('env_prefix', '')
        return f'{prefix}{field_name.upper()}'

    @field_validator('*', mode='before')
    @classmethod
    @log_function_boundary()
    def strip_strings(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @classmethod
    @log_function_boundary()
    def _parse_bool(cls, value: Any, field_name: str) -> Any:
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.lower()
            if lowered in {'true', '1', 'yes', 'on'}:
                return True
            if lowered in {'false', '0', 'no', 'off'}:
                return False
        raise ValueError(
            f"{cls.env_key(field_name)} must be one of: "
            "true, false, 1, 0, yes, no, on, off"
        )

    @classmethod
    @log_function_boundary()
    def _parse_csv(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(',') if item.strip()]
        if isinstance(value, list):
            return value
        raise ValueError('must be a comma-separated string')

class CommonConfig(DocmeshBaseSettings):
    """Common DocMesh environment and runtime security configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='DOCMESH_')
    env: str = 'development'
    healthcheck_enabled: bool = True
    security_mode: Literal['development', 'production'] | None = None
    production_aliases: CsvList = Field(default_factory=lambda: ['prod', 'production'])

    @field_validator('healthcheck_enabled', mode='before')
    @classmethod
    @log_function_boundary()
    def parse_healthcheck_enabled(cls, value: Any) -> Any:
        return cls._parse_bool(value, 'healthcheck_enabled')

    @field_validator('production_aliases', mode='before')
    @classmethod
    @log_function_boundary()
    def parse_production_aliases(cls, value: Any) -> list[str]:
        return [alias.lower() for alias in cls._parse_csv(value)]

    @property
    @log_function_boundary()
    def is_production(self) -> bool:
        if self.security_mode is not None:
            return self.security_mode == 'production'
        return self.env.lower() in self.production_aliases

class KeycloakDiscoveryConfig(DocmeshBaseSettings):
    """Minimal Keycloak issuer discovery configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='KEYCLOAK_')
    url: str
    realm: str

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_required_fields(self) -> 'KeycloakDiscoveryConfig':
        required_fields = {self.env_key('url'): self.url, self.env_key('realm'): self.realm}
        missing = [name for name, value in required_fields.items() if value is None]
        if missing:
            raise ValueError(f'Missing required environment variable: {missing[0]}')
        return self


class KeycloakConfig(KeycloakDiscoveryConfig):
    """Keycloak authentication, token, and provisioning configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='KEYCLOAK_')
    client_id: str
    client_secret: str | None = Field(default=None, repr=False)
    verify_ssl: bool = True
    audience: str | None = None
    token_grant_type: str = 'password'
    token_scope: str | None = None
    token_username: str | None = None
    token_password: str | None = Field(default=None, repr=False)
    request_timeout_seconds: int = Field(default=10, ge=1)
    max_retries: int = Field(default=3, ge=0)
    jwks_cache_ttl_seconds: int = Field(default=300, ge=0)
    provisioning_enabled: bool = False
    provisioning_dry_run: bool = False
    admin_realm: str = 'master'
    admin_client_id: str = 'admin-cli'
    admin_client_secret: str | None = Field(default=None, repr=False)
    admin_username: str | None = None
    admin_password: str | None = Field(default=None, repr=False)
    realm_enabled: bool = True
    realm_display_name: str | None = None
    client_public: bool = False
    client_redirect_uris: CsvList = Field(default_factory=list)
    client_web_origins: CsvList = Field(default_factory=list)
    realm_roles: CsvList = Field(default_factory=list)
    client_roles: CsvList = Field(default_factory=list)

    @field_validator('verify_ssl', 'provisioning_enabled', 'provisioning_dry_run', 'realm_enabled', 'client_public', mode='before')
    @classmethod
    @log_function_boundary()
    def parse_boolean_fields(cls, value: Any, info) -> Any:
        return cls._parse_bool(value, info.field_name)

    @field_validator('client_redirect_uris', 'client_web_origins', 'realm_roles', 'client_roles', mode='before')
    @classmethod
    @log_function_boundary()
    def parse_csv_fields(cls, value: Any) -> list[str]:
        return cls._parse_csv(value)

    @field_validator('token_grant_type')
    @classmethod
    @log_function_boundary()
    def validate_token_grant_type(cls, value: str) -> str:
        allowed = {'client_credentials', 'password'}
        if value not in allowed:
            raise ValueError(f"{cls.env_key('token_grant_type')} must be one of: {', '.join(sorted(allowed))}")
        return value

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_required_fields(self) -> 'KeycloakConfig':
        required_fields = {self.env_key('client_id'): self.client_id}
        missing = [name for name, value in required_fields.items() if value is None]
        if missing:
            raise ValueError(f'Missing required environment variable: {missing[0]}')
        return self

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_client_secret_requirements(self) -> 'KeycloakConfig':
        if not self.client_public and self.client_secret is None:
            raise ValueError('Missing required environment variable: KEYCLOAK_CLIENT_SECRET')
        return self

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_provisioning_auth_mode(self) -> 'KeycloakConfig':
        if self.provisioning_enabled:
            has_service_account = bool(self.admin_client_secret)
            has_user_credentials = bool(self.admin_username and self.admin_password)
            if has_service_account == has_user_credentials:
                raise ValueError('KEYCLOAK provisioning requires a single admin auth mode')
        return self


class PostgresConfig(DocmeshBaseSettings):
    """PostgreSQL connection and SQLAlchemy pool configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='POSTGRES_')
    dsn: str | None = None
    host: str | None = None
    port: int = Field(default=5432, ge=1)
    db: str | None = None
    user: str | None = None
    password: str | None = None
    sslmode: str = 'prefer'
    connect_timeout_seconds: int = Field(default=10, ge=1)
    pool_size: int = Field(default=5, ge=1)
    max_overflow: int = Field(default=10, ge=0)

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_connection_shape(self) -> 'PostgresConfig':
        if self.dsn:
            individual_fields = {'host', 'port', 'db', 'user', 'password'}
            configured_individual_fields = {
                field_name
                for field_name in self.model_fields_set.intersection(individual_fields)
                if getattr(self, field_name) is not None
            }
            if configured_individual_fields:
                raise ValueError(
                    'POSTGRES_DSN cannot be combined with individual PostgreSQL connection fields'
                )
            warnings.warn(
                'POSTGRES_DSN is deprecated; use POSTGRES_HOST, POSTGRES_PORT, '
                'POSTGRES_DB, POSTGRES_USER, and POSTGRES_PASSWORD instead',
                DeprecationWarning,
                stacklevel=2,
            )
            return self
        required_fields = {self.env_key('host'): self.host, self.env_key('db'): self.db, self.env_key('user'): self.user, self.env_key('password'): self.password}
        missing = [name for name, value in required_fields.items() if value is None]
        if missing:
            raise ValueError(f'Missing required environment variables: {", ".join(missing)}')
        return self

class SqliteConfig(DocmeshBaseSettings):
    """SQLite path, locking, readonly, and WAL configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='SQLITE_')
    path: str
    readonly: bool = False
    enable_wal: bool = False
    busy_timeout_ms: int = Field(default=5000, ge=0)

    @field_validator('readonly', 'enable_wal', mode='before')
    @classmethod
    @log_function_boundary()
    def parse_boolean_fields(cls, value: Any, info) -> Any:
        return cls._parse_bool(value, info.field_name)

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_required_fields(self) -> 'SqliteConfig':
        if self.path is None:
            raise ValueError(f"Missing required environment variable: {self.env_key('path')}")
        return self

class MinioConfig(DocmeshBaseSettings):
    """MinIO connection credentials and runtime defaults."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='MINIO_')
    endpoint: str
    access_key: str
    secret_key: str
    secure: bool = True
    region: str | None = None
    bucket: str | None = None
    request_timeout_seconds: int = Field(default=30, ge=1)
    max_retries: int = Field(default=3, ge=0)

    @field_validator('secure', mode='before')
    @classmethod
    @log_function_boundary()
    def parse_secure(cls, value: Any) -> Any:
        return cls._parse_bool(value, 'secure')

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_required_fields(self) -> 'MinioConfig':
        required_fields = {self.env_key('endpoint'): self.endpoint, self.env_key('access_key'): self.access_key, self.env_key('secret_key'): self.secret_key}
        missing = [name for name, value in required_fields.items() if value is None]
        if missing:
            raise ValueError(f'Missing required environment variable: {missing[0]}')
        return self

class MilvusConfig(DocmeshBaseSettings):
    """Milvus connection and collection runtime configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='MILVUS_')
    uri: str
    token: str | None = None
    db_name: str = 'default'
    collection: str | None = None
    secure: bool = False
    connect_timeout_seconds: int = Field(default=10, ge=1)
    request_timeout_seconds: int = Field(default=30, ge=1)
    max_retries: int = Field(default=3, ge=0)

    @field_validator('secure', mode='before')
    @classmethod
    @log_function_boundary()
    def parse_secure(cls, value: Any) -> Any:
        return cls._parse_bool(value, 'secure')

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_required_fields(self) -> 'MilvusConfig':
        if self.uri is None:
            raise ValueError(f"Missing required environment variable: {self.env_key('uri')}")
        return self

class OllamaConfig(DocmeshBaseSettings):
    """Ollama endpoint, model defaults, timeout, and retry configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='OLLAMA_')
    host: str
    generation_model: str | None = None
    embedding_model: str | None = None
    request_timeout_seconds: int = Field(default=120, ge=1)
    max_retries: int = Field(default=2, ge=0)

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_required_fields(self) -> 'OllamaConfig':
        if self.host is None:
            raise ValueError(f"Missing required environment variable: {self.env_key('host')}")
        return self

class LangfuseConfig(DocmeshBaseSettings):
    """Langfuse enablement, credentials, and tracing configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='LANGFUSE_')
    enabled: bool = True
    host: str | None = None
    public_key: str | None = None
    secret_key: str | None = None
    release: str | None = None
    environment: str | None = None
    request_timeout_seconds: int = Field(default=10, ge=1)
    max_retries: int = Field(default=3, ge=0)

    @field_validator('enabled', mode='before')
    @classmethod
    @log_function_boundary()
    def parse_enabled(cls, value: Any) -> Any:
        return cls._parse_bool(value, 'enabled')

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_required_when_enabled(self) -> 'LangfuseConfig':
        if self.environment is None:
            self.environment = CommonConfig().env
        if not self.enabled:
            return self
        required_fields = {self.env_key('host'): self.host, self.env_key('public_key'): self.public_key, self.env_key('secret_key'): self.secret_key}
        missing = [name for name, value in required_fields.items() if value is None]
        if missing:
            raise ValueError(f'Missing required environment variable: {missing[0]}')
        return self

class NatsConfig(DocmeshBaseSettings):
    """NATS servers, authentication mode, and reconnect configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False, env_prefix='NATS_')
    servers: CsvList = Field(default_factory=list)
    user: str | None = None
    password: str | None = None
    token: str | None = None
    creds_file: str | None = None
    name: str = 'docmesh-py-core'
    connect_timeout_seconds: int = Field(default=10, ge=1)
    max_reconnect_attempts: int = Field(default=10, ge=0)

    @field_validator('servers', mode='before')
    @classmethod
    @log_function_boundary()
    def parse_servers(cls, value: Any) -> list[str]:
        return cls._parse_csv(value)

    @model_validator(mode='after')
    @log_function_boundary()
    def validate_auth_modes(self) -> 'NatsConfig':
        if not self.servers:
            raise ValueError('Missing required environment variable: NATS_SERVERS')
        auth_modes = [bool(self.user or self.password), bool(self.token), bool(self.creds_file)]
        if sum(auth_modes) > 1:
            raise ValueError('NATS requires a single authentication mode')
        if self.user and (not self.password) or (self.password and (not self.user)):
            raise ValueError('NATS_USER and NATS_PASSWORD must be provided together')
        return self

SERVICE_CONFIG_TYPES = MappingProxyType({
    Service.KEYCLOAK: KeycloakConfig,
    Service.POSTGRES: PostgresConfig,
    Service.SQLITE: SqliteConfig,
    Service.MINIO: MinioConfig,
    Service.MILVUS: MilvusConfig,
    Service.OLLAMA: OllamaConfig,
    Service.LANGFUSE: LangfuseConfig,
    Service.NATS: NatsConfig,
})
