from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from .errors import ConfigurationError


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
