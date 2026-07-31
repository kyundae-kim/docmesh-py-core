from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
import os
import time
from typing import Any

from docmesh_config.config_diagnostics import (
    _diagnose_service,
    _production_placeholder_issues,
    _requirement_issues,
)

from .config import (
    CommonConfig, ConfigError, ConfigIssue, EnvironmentDiagnosis, ServiceConfigs,
    ServiceConfigurationDiagnosis,
)
from .config_loading import runtime_security_issues
from .errors import ServiceClientCreationError
from .function_logging import log_function_boundary
from .health import HealthCheckError
from .lifecycle import LifecycleObserver, _emit_lifecycle
from .runtime_plan import HealthcheckPolicy, RuntimePlan, Service, StartupFailureMode
from .security import mask_sensitive_value
from .service_catalog import SERVICE_CATALOG
from .service_clients import ServiceClientWrapper
from .service_containers import (
    RuntimeHealthDescriptor, ServiceBundle, ServiceCloseError, ServiceRuntime,
    async_close_service_clients, close_service_clients,
)


@dataclass(frozen=True)
class _ServicePreflight:
    configs: ServiceConfigs
    diagnosis: EnvironmentDiagnosis
    selected_services: frozenset[Service]
    configured_services: frozenset[Service]


def _run_preflight(plan: RuntimePlan) -> _ServicePreflight:
    """Load every selected config exactly once and retain its canonical diagnosis."""
    environment = {key.upper(): value for key, value in os.environ.items()}
    diagnoses: dict[str, ServiceConfigurationDiagnosis] = {}
    loaded_configs: dict[str, Any] = {}
    issues: list[ConfigIssue] = []
    configured: set[str] = set()

    for service in plan.services:
        service_key = service.service
        service_name = service_key.value
        diagnosis, loaded = _diagnose_service(
            service_name,
            SERVICE_CATALOG[service_key].config_type,
            environment,
        )
        diagnoses[service_name] = diagnosis
        issues.extend(diagnosis.issues)
        if loaded is not None:
            loaded_configs[service_name] = loaded
            configured.add(service_name)

    common = CommonConfig()
    if common.is_production:
        production_issues = list(_production_placeholder_issues(loaded_configs))
        production_issues.extend(
            runtime_security_issues(
                common,
                keycloak=loaded_configs.get("keycloak"),
                minio=loaded_configs.get("minio"),
                milvus=loaded_configs.get("milvus"),
                ollama=loaded_configs.get("ollama"),
            )
        )
        issues.extend(production_issues)
        for service_name in {issue.service for issue in production_issues}:
            existing = diagnoses.get(service_name)
            if existing is None or existing.state != "complete":
                continue
            related = tuple(
                issue for issue in production_issues
                if issue.service == service_name
            )
            diagnoses[service_name] = ServiceConfigurationDiagnosis(
                service=service_name,
                state="invalid",
                issues=existing.issues + related,
                applied_defaults=existing.applied_defaults,
            )
            configured.discard(service_name)

    required = {service.value for service in plan.required_services}
    alternatives = tuple(
        {service.value for service in group}
        for group in plan.alternative_groups
    )
    issues.extend(_requirement_issues(configured, required, alternatives))
    if plan.minio_bucket_required:
        minio = loaded_configs.get("minio")
        if minio is None or not str(getattr(minio, "bucket", "") or "").strip():
            issues.append(ConfigIssue(
                service="minio",
                env_key="MINIO_BUCKET",
                reason="MinIO bucket is required",
                error_type="missing_required_setting",
                remediation="Set MINIO_BUCKET",
            ))

    diagnosis = EnvironmentDiagnosis(
        services=diagnoses,
        selected_services=frozenset(
            service.value for service in plan.selected_services
        ),
        configured_services=frozenset(configured),
        issues=tuple(issues),
    )
    if issues:
        error = ConfigError("Runtime preflight failed", issues=tuple(issues))
        error.diagnosis = diagnosis
        raise error

    configs = ServiceConfigs(common=common, **loaded_configs)
    return _ServicePreflight(
        configs=configs,
        diagnosis=diagnosis,
        selected_services=plan.selected_services,
        configured_services=frozenset(
            Service.parse(service) for service in configured
        ),
    )


def _run_observed_preflight(
    plan: RuntimePlan,
    observer: LifecycleObserver | None,
) -> _ServicePreflight:
    try:
        return _run_preflight(plan)
    except Exception as exc:
        _emit_lifecycle(observer, "bootstrap", "failed", error=str(exc))
        raise


def _attach_diagnosis(error: BaseException, diagnosis: EnvironmentDiagnosis) -> None:
    try:
        error.diagnosis = diagnosis
    except Exception:
        return


def _populate_service_clients(
    configs: Any, selected_services: frozenset[Service],
    clients: dict[Any, Any],
    *, names_as_keys: bool = False,
    observer: LifecycleObserver | None = None,
) -> None:
    """Create selected clients while preserving partial state for rollback."""
    for service, descriptor in SERVICE_CATALOG.items():
        if service in selected_services:
            _emit_lifecycle(
                observer, "client_create", "started", service=service.value,
            )
            try:
                client = descriptor.factory(getattr(configs, service.value))
            except Exception as exc:
                safe_error = mask_sensitive_value(str(exc)) or type(exc).__name__
                _emit_lifecycle(
                    observer, "client_create", "failed",
                    service=service.value, error=safe_error,
                )
                raise ServiceClientCreationError(
                    f"Failed to create {service.value} client: {safe_error}",
                    service=service.value,
                    reason_code="service_client_creation_failed",
                    remediation="Verify the service configuration and SDK client options",
                ) from exc
            if client is not None:
                clients[service.value if names_as_keys else service] = client
            _emit_lifecycle(
                observer, "client_create", "succeeded", service=service.value,
            )


@log_function_boundary()
async def assemble_service_runtime(
    *,
    plan: RuntimePlan,
    observer: LifecycleObserver | None = None,
) -> ServiceRuntime:
    """Assemble selected clients according to a typed runtime plan."""
    _emit_lifecycle(observer, "bootstrap", "started")
    preflight = _run_observed_preflight(plan, observer)
    clients: dict[Service, Any] = {}
    try:
        _populate_service_clients(
            preflight.configs,
            preflight.configured_services,
            clients,
            observer=observer,
        )
        runtime = ServiceRuntime(
            configs=preflight.configs,
            clients=clients,
            selected_services=preflight.selected_services,
            required_services=plan.required_services,
            diagnosis=preflight.diagnosis,
            observer=observer,
        )
    except Exception as exc:
        _attach_diagnosis(exc, preflight.diagnosis)
        try:
            await async_close_service_clients(clients.values())
        except ServiceCloseError as close_exc:
            exc.add_note(str(close_exc))
        _emit_lifecycle(observer, "bootstrap", "failed", error=str(exc))
        raise
    if plan.healthcheck.on_startup:
        try:
            await _run_startup_healthcheck(runtime, plan.healthcheck)
        except BaseException as exc:
            _attach_diagnosis(exc, preflight.diagnosis)
            try:
                await runtime.close()
            except ServiceCloseError as close_exc:
                exc.add_note(str(close_exc))
            _emit_lifecycle(observer, "bootstrap", "failed", error=str(exc))
            raise
    _emit_lifecycle(observer, "bootstrap", "succeeded")
    return runtime


async def _run_startup_healthcheck(
    runtime: ServiceRuntime,
    policy: HealthcheckPolicy,
) -> None:
    """Apply retry and exhausted-failure behavior to startup healthchecks."""
    try:
        runtime.startup_healthcheck_result = await runtime.check_with_policy(policy)
    except HealthCheckError as exc:
        runtime.startup_healthcheck_result = exc.result
        raise


def _sync_assembly_issue(
    plan: RuntimePlan,
    selected_services: frozenset[Service],
) -> ConfigIssue | None:
    unsupported = next((
        descriptor for service, descriptor in SERVICE_CATALOG.items()
        if service in selected_services and not descriptor.supports_sync_runtime
    ), None)
    if unsupported is not None:
        return ConfigIssue(
            service=unsupported.service.value,
            env_key=None,
            reason=f'{unsupported.service.value} uses an async lifecycle and cannot be assembled in the synchronous ServiceBundle',
            error_type='unsupported_sync_assembly',
            remediation='Use assemble_service_runtime() for async lifecycle services',
        )
    policy = plan.healthcheck
    if policy.on_startup and (
        policy.timeout_seconds is not None
        or policy.overall_timeout_seconds is not None
    ):
        return ConfigIssue(
            service="runtime",
            env_key=None,
            reason="Synchronous startup healthchecks do not support timeout policies",
            error_type="unsupported_sync_healthcheck_timeout",
            remediation="Remove sync timeouts or use assemble_service_runtime()",
        )
    return None


@log_function_boundary()
def assemble_services(
    *,
    plan: RuntimePlan,
    observer: LifecycleObserver | None = None,
) -> ServiceBundle:
    """Assemble synchronous services and own their health and shutdown lifecycle."""
    _emit_lifecycle(observer, "bootstrap", "started")
    preflight = _run_observed_preflight(plan, observer)
    issue = _sync_assembly_issue(plan, preflight.selected_services)
    if issue is not None:
        error = ConfigError(issue.reason, issues=(issue,))
        error.diagnosis = preflight.diagnosis
        _emit_lifecycle(observer, "bootstrap", "failed", error=str(error))
        raise error
    clients: dict[str, ServiceClientWrapper[Any]] = {}
    try:
        _populate_service_clients(
            preflight.configs,
            preflight.configured_services,
            clients,
            names_as_keys=True,
            observer=observer,
        )
    except Exception as exc:
        _attach_diagnosis(exc, preflight.diagnosis)
        try:
            close_service_clients(clients.values())
        except ServiceCloseError as close_exc:
            exc.add_note(str(close_exc))
        _emit_lifecycle(observer, "bootstrap", "failed", error=str(exc))
        raise
    bundle = ServiceBundle(
        configs=preflight.configs,
        clients=clients,
        selected_services=frozenset(
            service.value for service in preflight.selected_services
        ),
        required_services=frozenset(
            service.value for service in plan.required_services
        ),
        diagnosis=preflight.diagnosis,
        observer=observer,
    )
    if plan.healthcheck.on_startup:
        try:
            _run_sync_healthcheck(bundle, plan.healthcheck)
        except Exception as exc:
            _attach_diagnosis(exc, preflight.diagnosis)
            try:
                bundle.close()
            except ServiceCloseError as close_exc:
                exc.add_note(str(close_exc))
            _emit_lifecycle(observer, "bootstrap", "failed", error=str(exc))
            raise
    _emit_lifecycle(observer, "bootstrap", "succeeded")
    return bundle


def _run_sync_healthcheck(
    bundle: ServiceBundle,
    policy: HealthcheckPolicy,
) -> None:
    for attempt in range(policy.attempts):
        try:
            bundle.startup_healthcheck_result = bundle.check(
                parallel=policy.parallel,
            )
            return
        except HealthCheckError as exc:
            bundle.startup_healthcheck_result = exc.result
            if attempt + 1 < policy.attempts:
                if policy.retry_delay_seconds:
                    time.sleep(policy.retry_delay_seconds)
                continue
            if policy.failure_mode == StartupFailureMode.REPORT:
                return
            raise


def create_empty_service_runtime() -> ServiceRuntime:
    """Create a canonical empty runtime without reading settings or calling factories."""
    common = CommonConfig.model_construct()
    configs = ServiceConfigs(common=common)
    diagnosis = EnvironmentDiagnosis(
        services={},
        selected_services=frozenset(),
        configured_services=frozenset(),
    )
    return ServiceRuntime(
        configs=configs,
        clients={},
        selected_services=frozenset(),
        required_services=frozenset(),
        health_descriptors=(),
        diagnosis=diagnosis,
    )


@asynccontextmanager
async def service_lifespan(
    *,
    plan: RuntimePlan,
    observer: LifecycleObserver | None = None,
):
    """Framework-neutral async lifespan boundary for one service runtime."""
    runtime = await assemble_service_runtime(plan=plan, observer=observer)
    try:
        yield runtime
    finally:
        await runtime.close()
