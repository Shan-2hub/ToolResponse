"""Error classification and bounded action policy for tool/agent failures."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ClassifiedError:
    code: str
    category: str
    message: str
    retryable: bool
    action: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "category": self.category,
            "message": self.message,
            "retryable": self.retryable,
            "action": self.action,
        }


def classify_error(code: str, message: str) -> ClassifiedError:
    if code in {"timeout", "transient_tool_error", "rate_limited"}:
        return ClassifiedError(code, "retryable", message, True, "retry_with_exponential_backoff")
    if code in {"invalid_arguments", "budget_exceeded", "missing_credential"}:
        return ClassifiedError(code, "user_fixable", message, False, "return_actionable_error_to_user")
    return ClassifiedError(code, "fatal", message, False, "stop_and_quarantine")
