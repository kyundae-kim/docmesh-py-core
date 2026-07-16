from __future__ import annotations
from collections.abc import Mapping
from dataclasses import dataclass
import logging
import re
from types import MappingProxyType
import warnings
from typing import Annotated, Any, Literal, TypeVar
from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from .errors import ConfigurationError
from .function_logging import log_function_boundary
from .runtime_plan import RuntimePlan, Service

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class ConfigIssue:
    """One secret-safe configuration issue with remediation metadata."""

    service: str
    env_key: str | None
    reason: str
    error_type: str
    remediation: str | None = None


@dataclass(frozen=True)
class ServiceConfigurationDiagnosis:
    """Validation state and issues for one service configuration."""

    service: str
    state: Literal['absent', 'complete', 'partial', 'invalid']
    issues: tuple[ConfigIssue, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            'service': self.service,
            'state': self.state,
            'issues': [
                {
                    'service': issue.service,
                    'env_key': issue.env_key,
                    'reason': issue.reason,
                    'error_type': issue.error_type,
                    'remediation': issue.remediation,
                }
                for issue in self.issues
            ],
        }


@dataclass(frozen=True)
class EnvironmentDiagnosis:
    """Aggregated preflight result for a service selection policy."""

    services: Mapping[str, ServiceConfigurationDiagnosis]
    selected_services: frozenset[str]
    issues: tuple[ConfigIssue, ...] = ()
    warnings: tuple[ConfigIssue, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.issues

    def to_dict(self) -> dict[str, object]:
        def serialize(issue: ConfigIssue) -> dict[str, str | None]:
            return {
                'service': issue.service,
                'env_key': issue.env_key,
                'reason': issue.reason,
                'error_type': issue.error_type,
                'remediation': issue.remediation,
            }

        return {
            'ok': self.ok,
            'selected_services': sorted(self.selected_services),
            'services': {
                name: diagnosis.to_dict()
                for name, diagnosis in self.services.items()
            },
            'issues': [serialize(issue) for issue in self.issues],
            'warnings': [serialize(issue) for issue in self.warnings],
        }


class ConfigError(ConfigurationError):
    """Structured configuration failure containing safe issue records."""

    def __init__(self, message: str, *, issues: tuple[ConfigIssue, ...] = ()):
        services = {issue.service for issue in issues}
        service = next(iter(services)) if len(services) == 1 else None
        reason_code = issues[0].error_type if len(issues) == 1 else "configuration_error"
        remediation = issues[0].remediation if len(issues) == 1 else None
        super().__init__(
            message,
            service=service,
            reason_code=reason_code,
            remediation=remediation,
        )
        self.issues = issues
        self.errors = issues
        self.env_keys = tuple(dict.fromkeys(
            issue.env_key for issue in issues if issue.env_key is not None
        ))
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


@dataclass
class ServiceConfigs:
    """Aggregate of common settings and optional service-specific configs."""

    common: CommonConfig
    keycloak: KeycloakConfig | None = None
    postgres: PostgresConfig | None = None
    sqlite: SqliteConfig | None = None
    minio: MinioConfig | None = None
    milvus: MilvusConfig | None = None
    ollama: OllamaConfig | None = None
    langfuse: LangfuseConfig | None = None
    nats: NatsConfig | None = None

    @property
    @log_function_boundary()
    def docmesh_env(self) -> str:
        return self.common.env


    def _require(self, service: str) -> Any:
        config = getattr(self, service, None)
        if config is not None:
            return config
        issue = ConfigIssue(
            service=service,
            env_key=None,
            reason=f'Service configuration is not loaded: {service}',
            error_type='service_not_loaded',
            remediation=f'Include {service} in the requested services and provide its configuration',
        )
        raise ConfigError(issue.reason, issues=(issue,))

    def require_keycloak(self) -> KeycloakConfig:
        return self._require('keycloak')

    def require_postgres(self) -> PostgresConfig:
        return self._require('postgres')

    def require_sqlite(self) -> SqliteConfig:
        return self._require('sqlite')

    def require_minio(self) -> MinioConfig:
        return self._require('minio')

    def require_milvus(self) -> MilvusConfig:
        return self._require('milvus')

    def require_ollama(self) -> OllamaConfig:
        return self._require('ollama')

    def require_langfuse(self) -> LangfuseConfig:
        return self._require('langfuse')

    def require_nats(self) -> NatsConfig:
        return self._require('nats')

@log_function_boundary()
def _normalize_requested_services(services: set[str] | None) -> set[str]:
    if services is None:
        return set(SUPPORTED_SERVICES)
    try:
        return {Service.parse(service).value for service in services}
    except ConfigurationError as exc:
        raise ConfigError(str(exc)) from exc

@log_function_boundary()
def _rewrite_validation_message(settings_cls: type[SettingsT], exc: ValidationError) -> str:
    rewritten_lines: list[str] = []
    for error in exc.errors():
        loc = error.get('loc', ())
        field_name = loc[0] if loc else None
        field_label = settings_cls.env_key(field_name) if isinstance(field_name, str) else str(field_name)
        message = error.get('msg', 'Invalid configuration')
        if error.get('type') == 'missing':
            rewritten = f'Missing required environment variable: {field_label}'
        elif field_name:
            rewritten = f'{field_label}: {message}'
        else:
            rewritten = message
        rewritten_lines.append(rewritten)
    return '\n'.join(dict.fromkeys(rewritten_lines))

@log_function_boundary()
def _validation_issues(settings_cls: type[SettingsT], exc: ValidationError) -> tuple[ConfigIssue, ...]:
    service = str(settings_cls.model_config.get('env_prefix', '')).rstrip('_').lower() or 'common'
    issues: list[ConfigIssue] = []
    seen: set[tuple[str | None, str]] = set()
    for error in exc.errors():
        loc = error.get('loc', ())
        field_name = loc[0] if loc else None
        message = error.get('msg', 'Invalid configuration')
        env_keys = re.findall(r'\b[A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+\b', message)
        if error.get('type') == 'missing' and isinstance(field_name, str):
            env_keys = [settings_cls.env_key(field_name)]
        if not env_keys:
            env_keys = [settings_cls.env_key(field_name) if isinstance(field_name, str) else None]
        for env_key in env_keys:
            reason = 'missing' if error.get('type') == 'missing' or message.startswith('Value error, Missing required') else message
            identity = (env_key, reason)
            if identity in seen:
                continue
            seen.add(identity)
            issues.append(ConfigIssue(
                service=service,
                env_key=env_key,
                reason=reason,
                error_type=str(error.get('type', 'validation_error')),
                remediation=(f'Set {env_key} to a valid value' if env_key else None),
            ))
    return tuple(issues)

@log_function_boundary()
def _load_runtime_settings(settings_cls: type[SettingsT]) -> SettingsT:
    try:
        return settings_cls()
    except ValidationError as exc:
        raise ConfigError(_rewrite_validation_message(settings_cls, exc), issues=_validation_issues(settings_cls, exc)) from exc

@log_function_boundary()
def _load_mapping_settings(settings_cls: type[SettingsT], env: Mapping[str, str]) -> SettingsT:
    normalized_env = {str(key).upper(): value for key, value in env.items()}
    values = {
        field_name: normalized_env[settings_cls.env_key(field_name).upper()]
        for field_name in settings_cls.model_fields
        if settings_cls.env_key(field_name).upper() in normalized_env
    }
    try:
        return settings_cls(_env_prefix='__DOCMESH_MAPPING_DISABLED__', **values)
    except ValidationError as exc:
        raise ConfigError(_rewrite_validation_message(settings_cls, exc), issues=_validation_issues(settings_cls, exc)) from exc

@log_function_boundary()
def _load_settings(settings_cls: type[SettingsT], env: Mapping[str, str] | None) -> SettingsT:
    return _load_runtime_settings(settings_cls) if env is None else _load_mapping_settings(settings_cls, env)

@log_function_boundary()
def _service_is_present(settings_cls: type[DocmeshBaseSettings], env: Mapping[str, str]) -> bool:
    prefix = str(settings_cls.model_config.get('env_prefix', '')).upper()
    return any(str(key).upper().startswith(prefix) for key in env)

@log_function_boundary()
def validate_runtime_security(common: CommonConfig, *, keycloak: KeycloakConfig | None=None, minio: MinioConfig | None=None, milvus: MilvusConfig | None=None) -> None:
    """Reject transport-security settings that are unsafe in production."""
    if not common.is_production:
        return
    if ((keycloak is not None and (not keycloak.verify_ssl)) or (minio is not None and (not minio.secure)) or (milvus is not None and (not milvus.secure))):
        raise ConfigError('SSL verification cannot be disabled in production')

@log_function_boundary()
def load_service_configs(env: Mapping[str, str] | None=None, *, services: set[str] | None=None) -> ServiceConfigs:
    """Load selected configs from a mapping or the process environment."""
    common = _load_settings(CommonConfig, env)
    logger.info(
        'runtime_security_mode',
        extra={
            'docmesh_env': common.env,
            'security_mode': 'production' if common.is_production else 'development',
        },
    )
    selected_services = _normalize_requested_services(services)
    langfuse = None
    if 'langfuse' in selected_services:
        langfuse_env = env
        if env is not None and not any(str(key).upper() == 'LANGFUSE_ENVIRONMENT' for key in env):
            langfuse_env = {**env, 'LANGFUSE_ENVIRONMENT': common.env}
        langfuse = _load_settings(LangfuseConfig, langfuse_env)
    service_configs = ServiceConfigs(common=common, keycloak=(_load_settings(KeycloakConfig, env) if 'keycloak' in selected_services else None), postgres=(_load_settings(PostgresConfig, env) if 'postgres' in selected_services else None), sqlite=(_load_settings(SqliteConfig, env) if 'sqlite' in selected_services else None), minio=(_load_settings(MinioConfig, env) if 'minio' in selected_services else None), milvus=(_load_settings(MilvusConfig, env) if 'milvus' in selected_services else None), ollama=(_load_settings(OllamaConfig, env) if 'ollama' in selected_services else None), langfuse=langfuse, nats=(_load_settings(NatsConfig, env) if 'nats' in selected_services else None))
    validate_runtime_security(common, keycloak=service_configs.keycloak, minio=service_configs.minio, milvus=service_configs.milvus)
    return service_configs

@log_function_boundary()
def load_available_service_configs(env: Mapping[str, str], *, services: set[str] | None=None) -> ServiceConfigs:
    """Load candidates whose service-specific environment prefix is present."""
    selected_services = _normalize_requested_services(services)
    available_services = {
        service for service in selected_services
        if _service_is_present(SERVICE_CONFIG_TYPES[Service.parse(service)], env)
    }
    return load_service_configs(env, services=available_services)


@log_function_boundary()
def diagnose_services(
    env: Mapping[str, str],
    *,
    plan: RuntimePlan | None = None,
    services: set[str] | None = None,
    required: set[str] | None = None,
    one_of: tuple[set[str], ...] = (),
    selection_mode: Literal['auto', 'explicit', 'strict'] = 'auto',
) -> EnvironmentDiagnosis:
    """Diagnose configuration; legacy selection arguments are deprecated."""
    if selection_mode not in {'auto', 'explicit', 'strict'}:
        raise ConfigError(f'Unsupported selection mode: {selection_mode}')

    if plan is not None:
        if services is not None or required is not None or one_of:
            raise ConfigError(
                'Runtime plan cannot be combined with legacy selection arguments',
                issues=(ConfigIssue(
                    service='services',
                    env_key=None,
                    reason='Runtime plan cannot be combined with legacy selection arguments',
                    error_type='mixed_runtime_plan_arguments',
                    remediation='Pass plan or services/required/one_of, not both',
                ),),
            )
        services = {service.value for service in plan.selected_services}
        required = {service.value for service in plan.required_services}
        one_of = tuple({service.value for service in group} for group in plan.alternative_groups)
    else:
        warnings.warn(
            'Legacy diagnose_services() arguments are deprecated and will be '
            'removed in a future release; pass a RuntimePlan via plan= instead',
            DeprecationWarning,
            stacklevel=2,
        )

    candidate_services = _normalize_requested_services(services)
    diagnoses: dict[str, ServiceConfigurationDiagnosis] = {}
    issues: list[ConfigIssue] = []
    selected_services: set[str] = set()
    for service in sorted(candidate_services):
        settings_cls = SERVICE_CONFIG_TYPES[Service.parse(service)]
        if not _service_is_present(settings_cls, env):
            diagnoses[service] = ServiceConfigurationDiagnosis(service=service, state='absent')
            continue
        try:
            _load_settings(settings_cls, env)
        except ConfigError as exc:
            state: Literal['partial', 'invalid'] = (
                'partial'
                if any(issue.error_type == 'missing' or issue.reason == 'missing' for issue in exc.issues)
                else 'invalid'
            )
            diagnoses[service] = ServiceConfigurationDiagnosis(
                service=service,
                state=state,
                issues=exc.issues,
            )
            issues.extend(exc.issues)
            continue
        diagnoses[service] = ServiceConfigurationDiagnosis(service=service, state='complete')
        selected_services.add(service)

    required_services = _normalize_requested_services(required or set())
    alternative_groups = tuple(_normalize_requested_services(group) for group in one_of)
    for service in sorted(required_services.difference(selected_services)):
        issues.append(ConfigIssue(
            service=service,
            env_key=None,
            reason=f'Required service is not configured: {service}',
            error_type='missing_required_service',
            remediation=f'Configure the {service} service',
        ))
    for group in alternative_groups:
        if not group:
            raise ConfigError('Service alternative group cannot be empty')
        configured = selected_services.intersection(group)
        if not configured:
            names = ', '.join(sorted(group))
            issues.append(ConfigIssue(
                service='services',
                env_key=None,
                reason=f'At least one service must be configured: {names}',
                error_type='missing_service_alternative',
                remediation=f'Configure one of: {names}',
            ))
        elif selection_mode == 'strict' and len(configured) > 1:
            names = ', '.join(sorted(configured))
            issues.append(ConfigIssue(
                service='services',
                env_key=None,
                reason=f'Ambiguous service alternative configuration: {names}',
                error_type='ambiguous_service_alternative',
                remediation=f'Configure exactly one of: {", ".join(sorted(group))}',
            ))
    common = _load_settings(CommonConfig, env)
    if common.is_production:
        issues.extend(_production_placeholder_issues(env, selected_services))

    return EnvironmentDiagnosis(
        services=diagnoses,
        selected_services=frozenset(selected_services),
        issues=tuple(issues),
    )


def _production_placeholder_issues(
    env: Mapping[str, str],
    selected_services: set[str],
) -> tuple[ConfigIssue, ...]:
    """Return secret-safe issues for placeholder values forbidden in production."""
    normalized = {str(key).upper(): str(value).strip().lower() for key, value in env.items()}
    placeholder_tokens = ('replace-me', 'changeme', 'change-me', 'placeholder')
    secret_markers = ('PASSWORD', 'SECRET', 'TOKEN', 'ACCESS_KEY', 'PUBLIC_KEY')
    endpoint_markers = ('URL', 'URI', 'HOST', 'ENDPOINT', 'SERVERS', 'DSN')
    issues: list[ConfigIssue] = []
    for key, value in normalized.items():
        prefix = key.split('_', 1)[0].lower()
        if prefix not in selected_services:
            continue
        is_secret_placeholder = any(marker in key for marker in secret_markers) and any(
            token in value for token in placeholder_tokens
        )
        is_endpoint_placeholder = any(marker in key for marker in endpoint_markers) and (
            'example.com' in value or 'localhost' in value or '127.0.0.1' in value
        )
        if not is_secret_placeholder and not is_endpoint_placeholder:
            continue
        issues.append(ConfigIssue(
            service=prefix,
            env_key=key,
            reason='Placeholder configuration is not allowed in production',
            error_type='production_placeholder',
            remediation=f'Set {key} to a production value',
        ))
    return tuple(issues)


def validate_service_requirements(
    configs: ServiceConfigs,
    *,
    required: set[str] | None = None,
    one_of: tuple[set[str], ...] = (),
) -> frozenset[str]:
    """Validate required and one-of policy against loaded configs."""
    required_services = _normalize_requested_services(required or set())
    alternative_groups = tuple(_normalize_requested_services(group) for group in one_of)
    configured = frozenset(
        service for service in SUPPORTED_SERVICES
        if getattr(configs, service) is not None
    )
    issues: list[ConfigIssue] = []
    for service in sorted(required_services.difference(configured)):
        issues.append(ConfigIssue(
            service=service,
            env_key=None,
            reason=f'Required service is not configured: {service}',
            error_type='missing_required_service',
            remediation=f'Configure the {service} service',
        ))
    for group in alternative_groups:
        if not group:
            raise ConfigError('Service alternative group cannot be empty')
        if configured.isdisjoint(group):
            names = ', '.join(sorted(group))
            issues.append(ConfigIssue(
                service='services',
                env_key=None,
                reason=f'At least one service must be configured: {names}',
                error_type='missing_service_alternative',
                remediation=f'Configure one of: {names}',
            ))
    if issues:
        raise ConfigError('\n'.join(issue.reason for issue in issues), issues=tuple(issues))
    return configured


@log_function_boundary()
def require_minio_bucket(config: MinioConfig | None) -> str:
    """Return a configured bucket or raise a structured config error."""
    if config is not None and config.bucket is not None:
        return config.bucket
    issue = ConfigIssue(
        service='minio',
        env_key='MINIO_BUCKET',
        reason='Missing required environment variable: MINIO_BUCKET',
        error_type='missing',
        remediation='Set MINIO_BUCKET to the required bucket name',
    )
    raise ConfigError(issue.reason, issues=(issue,))


