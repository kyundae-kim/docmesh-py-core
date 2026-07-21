from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import logging
import os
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


def _normalize_requested_services(services: set[str] | None) -> set[str]:
    if services is None:
        return set(SUPPORTED_SERVICES)
    try:
        return {Service.parse(service).value for service in services}
    except ConfigurationError as exc:
        raise ConfigError(str(exc)) from exc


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


def _load_runtime_settings(settings_cls: type[SettingsT]) -> SettingsT:
    try:
        return settings_cls()
    except ValidationError as exc:
        raise ConfigError(_rewrite_validation_message(settings_cls, exc), issues=_validation_issues(settings_cls, exc)) from exc


def _service_is_present(settings_cls: type[DocmeshBaseSettings], env: Mapping[str, str]) -> bool:
    prefix = str(settings_cls.model_config.get('env_prefix', '')).upper()
    return any(str(key).upper().startswith(prefix) for key in env)


@log_function_boundary()
def runtime_security_issues(common: CommonConfig, *, keycloak: KeycloakConfig | None=None, minio: MinioConfig | None=None, milvus: MilvusConfig | None=None, ollama: OllamaConfig | None=None) -> tuple[ConfigIssue, ...]:
    """Return actionable transport-security issues for the selected environment."""
    if not common.is_production:
        return ()
    checks = (
        ('keycloak', 'KEYCLOAK_VERIFY_SSL', keycloak is not None and not keycloak.verify_ssl),
        ('minio', 'MINIO_SECURE', minio is not None and not minio.secure),
        ('minio', 'MINIO_CERT_CHECK', minio is not None and not minio.cert_check),
        ('milvus', 'MILVUS_SECURE', milvus is not None and not milvus.secure),
        ('ollama', 'OLLAMA_VERIFY_SSL', ollama is not None and not ollama.verify_ssl),
    )
    return tuple(
        ConfigIssue(
            service=service,
            env_key=env_key,
            reason='SSL verification and transport security cannot be disabled in production',
            error_type='production_transport_security',
            remediation=f'Set {env_key}=true in production',
        )
        for service, env_key, violated in checks
        if violated
    )


@log_function_boundary()
def validate_runtime_security(common: CommonConfig, *, keycloak: KeycloakConfig | None=None, minio: MinioConfig | None=None, milvus: MilvusConfig | None=None, ollama: OllamaConfig | None=None) -> None:
    """Reject transport-security settings that are unsafe in production."""
    issues = runtime_security_issues(
        common,
        keycloak=keycloak,
        minio=minio,
        milvus=milvus,
        ollama=ollama,
    )
    if issues:
        raise ConfigError('\n'.join(issue.reason for issue in issues), issues=issues)


@log_function_boundary()
def load_service_configs(*, services: set[str] | None=None) -> ServiceConfigs:
    """Load selected configs directly from the process environment."""
    common = _load_runtime_settings(CommonConfig)
    logger.info(
        'runtime_security_mode',
        extra={
            'docmesh_env': common.env,
            'security_mode': 'production' if common.is_production else 'development',
        },
    )
    selected_services = _normalize_requested_services(services)
    service_configs = ServiceConfigs(common=common, keycloak=(_load_runtime_settings(KeycloakConfig) if 'keycloak' in selected_services else None), postgres=(_load_runtime_settings(PostgresConfig) if 'postgres' in selected_services else None), sqlite=(_load_runtime_settings(SqliteConfig) if 'sqlite' in selected_services else None), minio=(_load_runtime_settings(MinioConfig) if 'minio' in selected_services else None), milvus=(_load_runtime_settings(MilvusConfig) if 'milvus' in selected_services else None), ollama=(_load_runtime_settings(OllamaConfig) if 'ollama' in selected_services else None), langfuse=(_load_runtime_settings(LangfuseConfig) if 'langfuse' in selected_services else None), nats=(_load_runtime_settings(NatsConfig) if 'nats' in selected_services else None))
    validate_runtime_security(
        common,
        keycloak=service_configs.keycloak,
        minio=service_configs.minio,
        milvus=service_configs.milvus,
        ollama=service_configs.ollama,
    )
    return service_configs


@log_function_boundary()
def load_available_service_configs(*, services: set[str] | None=None) -> ServiceConfigs:
    """Load candidates whose prefix is present in the process environment."""
    env = os.environ
    selected_services = _normalize_requested_services(services)
    available_services = {
        service for service in selected_services
        if _service_is_present(SERVICE_CONFIG_TYPES[Service.parse(service)], env)
    }
    return load_service_configs(services=available_services)
