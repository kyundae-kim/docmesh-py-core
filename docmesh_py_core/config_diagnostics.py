from __future__ import annotations

from collections.abc import Mapping
import os
from typing import Literal

from .config_errors import (
    ConfigError, ConfigIssue, EnvironmentDiagnosis, ServiceConfigurationDiagnosis,
)
from .config_loading import (
    ServiceConfigs, _load_runtime_settings, _normalize_requested_services, _service_is_present,
    runtime_security_issues,
)
from .function_logging import log_function_boundary
from .runtime_plan import RuntimePlan, Service
from .settings import (
    CommonConfig, DocmeshBaseSettings, KeycloakConfig, MilvusConfig, MinioConfig,
    SERVICE_CONFIG_TYPES, SUPPORTED_SERVICES,
)


@log_function_boundary()
def diagnose_services(
    *,
    plan: RuntimePlan,
    selection_mode: Literal['auto', 'explicit', 'strict'] = 'auto',
) -> EnvironmentDiagnosis:
    """Diagnose process-environment configuration for a typed runtime plan."""
    env = os.environ
    if selection_mode not in {'auto', 'explicit', 'strict'}:
        raise ConfigError(f'Unsupported selection mode: {selection_mode}')

    services = {service.value for service in plan.selected_services}
    required = {service.value for service in plan.required_services}
    one_of = tuple({service.value for service in group} for group in plan.alternative_groups)

    candidate_services = _normalize_requested_services(services)
    diagnoses: dict[str, ServiceConfigurationDiagnosis] = {}
    loaded_configs: dict[str, DocmeshBaseSettings] = {}
    issues: list[ConfigIssue] = []
    selected_services: set[str] = set()
    for service in sorted(candidate_services):
        settings_cls = SERVICE_CONFIG_TYPES[Service.parse(service)]
        if not _service_is_present(settings_cls, env):
            diagnoses[service] = ServiceConfigurationDiagnosis(service=service, state='absent')
            continue
        try:
            loaded_config = _load_runtime_settings(settings_cls)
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
        diagnoses[service] = ServiceConfigurationDiagnosis(
            service=service,
            state='complete',
            applied_defaults=_applied_defaults(loaded_config),
        )
        loaded_configs[service] = loaded_config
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
    common = _load_runtime_settings(CommonConfig)
    if common.is_production:
        issues.extend(_production_placeholder_issues(env, selected_services))
        keycloak = loaded_configs.get('keycloak')
        minio = loaded_configs.get('minio')
        milvus = loaded_configs.get('milvus')
        issues.extend(runtime_security_issues(
            common,
            keycloak=keycloak if isinstance(keycloak, KeycloakConfig) else None,
            minio=minio if isinstance(minio, MinioConfig) else None,
            milvus=milvus if isinstance(milvus, MilvusConfig) else None,
        ))

    return EnvironmentDiagnosis(
        services=diagnoses,
        selected_services=frozenset(selected_services),
        issues=tuple(issues),
    )


def _applied_defaults(config: DocmeshBaseSettings) -> dict[str, object]:
    """Return non-secret values supplied by model defaults rather than the environment."""
    defaults: dict[str, object] = {}
    for field_name, field_info in type(config).model_fields.items():
        if field_name in config.model_fields_set or not field_info.repr:
            continue
        value = getattr(config, field_name)
        if value is not None:
            defaults[type(config).env_key(field_name)] = value
    return defaults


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
