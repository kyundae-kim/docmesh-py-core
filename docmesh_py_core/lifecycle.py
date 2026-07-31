from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, TypeAlias

from .security import mask_sensitive_value


LifecycleOutcome: TypeAlias = Literal["started", "succeeded", "failed", "retrying"]


@dataclass(frozen=True)
class LifecycleEvent:
    """Backend-neutral, secret-safe lifecycle event."""

    operation: str
    outcome: LifecycleOutcome
    service: str | None = None
    latency_ms: int | None = None
    retry_count: int | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        if self.error is not None:
            object.__setattr__(self, "error", mask_sensitive_value(self.error) or "***")

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "service": self.service,
            "operation": self.operation,
            "outcome": self.outcome,
        }
        if self.latency_ms is not None:
            payload["latency_ms"] = self.latency_ms
        if self.retry_count is not None:
            payload["retry_count"] = self.retry_count
        if self.error is not None:
            payload["error"] = self.error
        return payload


LifecycleObserver: TypeAlias = Callable[[LifecycleEvent], None]


def emit_lifecycle_event(
    observer: LifecycleObserver | None,
    event: LifecycleEvent,
) -> None:
    """Notify an observer without allowing observer failures to replace lifecycle results."""
    if observer is None:
        return
    try:
        observer(event)
    except Exception:
        return


def _emit_lifecycle(
    observer: LifecycleObserver | None,
    operation: str,
    outcome: LifecycleOutcome,
    *,
    service: str | None = None,
    retry_count: int | None = None,
    error: str | None = None,
) -> None:
    emit_lifecycle_event(observer, LifecycleEvent(
        operation=operation, outcome=outcome, service=service,
        retry_count=retry_count, error=error,
    ))
