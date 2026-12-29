"""Typed, budget-aware tool observations with bounded retries and run-local caching."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass
from queue import Empty, Queue
from typing import Any, Callable

from tokens import count_tokens, truncate_to_budget

logger = logging.getLogger(__name__)
MAX_OUTPUT_BUDGET = 600
MAX_ARGUMENT_TOKENS = 2_000
DEFAULT_TIMEOUT_SECONDS = 2.0
MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class ToolFailure(Exception):
    """A tool error with an explicit retry policy."""

    message: str
    category: str = "fatal"
    retryable: bool = False

    def __str__(self) -> str:
        return self.message


def envelope(
    ok: bool,
    data: Any = None,
    error: dict[str, Any] | None = None,
    **meta: Any,
) -> dict[str, Any]:
    """Build the sole public return shape used for tool observations."""
    return {"ok": ok, "data": data, "error": error, "meta": meta}


def _failure(code: str, message: str, category: str, retryable: bool, **meta: Any) -> dict[str, Any]:
    return envelope(
        False,
        error={"code": code, "message": message, "category": category, "retryable": retryable},
        **meta,
    )


def _run_with_timeout(fn: Callable[..., Any], args: dict[str, Any], timeout: float) -> Any:
    result: Queue[tuple[bool, Any]] = Queue(maxsize=1)

    def invoke() -> None:
        try:
            result.put((True, fn(**args)))
        except BaseException as exc:
            result.put((False, exc))

    # A daemon worker ensures a timed-out tool cannot keep the process alive.
    threading.Thread(target=invoke, daemon=True, name="tool-call").start()
    try:
        succeeded, value = result.get(timeout=timeout)
    except Empty as exc:
        raise TimeoutError(f"Tool call exceeded {timeout:.3f}s timeout") from exc
    if not succeeded:
        raise value
    return value


class ToolObserver:
    """Observe tools through one envelope contract; cache is scoped to this instance/run."""

    def __init__(
        self,
        *,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_attempts: int = MAX_ATTEMPTS,
        backoff_seconds: float = 0.05,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if timeout_seconds <= 0 or max_attempts < 1 or backoff_seconds < 0:
            raise ValueError("timeout must be positive, attempts >= 1, and backoff >= 0")
        self.timeout_seconds = timeout_seconds
        self.max_attempts = min(max_attempts, MAX_ATTEMPTS)
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep
        self._cache: dict[str, dict[str, Any]] = {}
        self.trace: list[dict[str, Any]] = []

    def observe(
        self,
        name: str,
        args: dict[str, Any],
        fn: Callable[..., Any],
        budget: int = 600,
    ) -> dict[str, Any]:
        response = self._observe(name, args, fn, budget)
        safe_args = args if isinstance(args, dict) else {}
        try:
            serialized_args = json.dumps(safe_args, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            argument_hash = hashlib.sha256(serialized_args.encode("utf-8")).hexdigest()
        except (TypeError, ValueError):
            argument_hash = "unserializable"
        self.trace.append({
            "event": "tool_call",
            "tool": name,
            "argument_sha256": argument_hash,
            "ok": response["ok"],
            "error_code": response["error"]["code"] if response["error"] else None,
            "meta": copy.deepcopy(response["meta"]),
        })
        return response

    def _observe(
        self,
        name: str,
        args: dict[str, Any],
        fn: Callable[..., Any],
        budget: int,
    ) -> dict[str, Any]:
        if not isinstance(args, dict):
            return _failure("invalid_arguments", "Tool arguments must be an object", "user_fixable", False)
        if not isinstance(budget, int) or isinstance(budget, bool) or not 1 <= budget <= MAX_OUTPUT_BUDGET:
            logger.warning("budget_rejected tool=%s budget=%s max=%s", name, budget, MAX_OUTPUT_BUDGET)
            return _failure(
                "budget_exceeded",
                f"Output budget must be between 1 and {MAX_OUTPUT_BUDGET} tokens",
                "user_fixable",
                False,
                requested_budget=budget,
                max_budget=MAX_OUTPUT_BUDGET,
            )
        try:
            canonical_args = json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        except (TypeError, ValueError):
            return _failure("invalid_arguments", "Tool arguments must be JSON serializable", "user_fixable", False)
        argument_tokens = count_tokens(canonical_args)
        if argument_tokens > MAX_ARGUMENT_TOKENS:
            logger.warning("budget_rejected tool=%s argument_tokens=%s max=%s", name, argument_tokens, MAX_ARGUMENT_TOKENS)
            return _failure(
                "budget_exceeded",
                f"Arguments use {argument_tokens} tokens; maximum is {MAX_ARGUMENT_TOKENS}",
                "user_fixable",
                False,
                argument_tokens=argument_tokens,
                max_argument_tokens=MAX_ARGUMENT_TOKENS,
            )

        key = hashlib.sha256(f"{name}\0{canonical_args}\0{budget}".encode("utf-8")).hexdigest()
        if key in self._cache:
            logger.info("tool_cache_hit tool=%s key=%s", name, key[:12])
            cached = copy.deepcopy(self._cache[key])
            cached["meta"]["cached"] = True
            return cached

        for attempt in range(1, self.max_attempts + 1):
            try:
                raw_result = _run_with_timeout(fn, args, self.timeout_seconds)
                raw = raw_result if isinstance(raw_result, str) else json.dumps(
                    raw_result, ensure_ascii=False, sort_keys=True, default=None
                )
                if raw is None:
                    raise ToolFailure("Tool result is not JSON serializable", "fatal", False)
                shaped = truncate_to_budget(raw, budget)
                response = envelope(
                    True,
                    shaped,
                    tokens=count_tokens(shaped),
                    truncated=shaped != raw,
                    attempts=attempt,
                    cached=False,
                )
                self._cache[key] = copy.deepcopy(response)
                return response
            except TimeoutError as exc:
                retryable, category, code = True, "retryable", "timeout"
                message = str(exc)
            except ToolFailure as exc:
                retryable, category, code = exc.retryable, exc.category, "tool_failure"
                message = str(exc)
            except (ConnectionError, OSError) as exc:
                retryable, category, code = True, "retryable", "transient_tool_error"
                message = f"{type(exc).__name__}: {exc}"
            except Exception as exc:
                retryable, category, code = False, "fatal", "tool_error"
                message = f"{type(exc).__name__}: {exc}"

            if retryable and attempt < self.max_attempts:
                delay = self.backoff_seconds * (2 ** (attempt - 1))
                logger.warning("tool_retry tool=%s attempt=%s/%s delay_seconds=%.3f error=%s", name, attempt, self.max_attempts, delay, message)
                self.sleep(delay)
                continue
            if code == "timeout":
                logger.error("tool_timeout tool=%s attempt=%s", name, attempt)
            return _failure(
                code,
                message,
                category,
                retryable,
                attempts=attempt,
                cached=False,
            )
        raise AssertionError("bounded retry loop exited unexpectedly")


def observe(
    name: str,
    args: dict[str, Any],
    fn: Callable[..., Any],
    budget: int = 600,
    observer: ToolObserver | None = None,
) -> dict[str, Any]:
    """Convenience function; pass an observer to share a cache within one run."""
    return (observer or ToolObserver()).observe(name, args, fn, budget)
