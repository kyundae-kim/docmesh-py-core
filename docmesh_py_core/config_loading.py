from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import logging
import re
from typing import Any

from pydantic import ValidationError

from .config_errors import ConfigError, ConfigIssue
from .errors import ConfigurationError
from .function_logging import log_function_boundary
from .runtime_plan import Service
from .settings import (
    CommonConfig, DocmeshBaseSettings, KeycloakConfig, LangfuseConfig,
    MilvusConfig, MinioConfig, NatsConfig, OllamaConfig, PostgresConfig,
    SERVICE_CONFIG_TYPES, SUPPORTED_SERVICES, SettingsT, SqliteConfig,
)


logger = logging.getLogger("docmesh_py_core.config")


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
