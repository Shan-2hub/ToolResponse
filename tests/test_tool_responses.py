from __future__ import annotations

import json

from ablation import run_ablation
from error_taxonomy import classify_error
from tokens import count_tokens
from tool_responses import ToolObserver


def test_observation_returns_envelope_on_success_and_failure() -> None:
    observer = ToolObserver(backoff_seconds=0)
    success = observer.observe("ok", {"value": 4}, lambda value: {"result": value})
    failure = observer.observe("bad", {}, lambda: (_ for _ in ()).throw(ValueError("invalid")))

    assert set(success) == {"ok", "data", "error", "meta"}
    assert success["ok"] is True
    assert json.loads(success["data"]) == {"result": 4}
    assert set(failure) == {"ok", "data", "error", "meta"}
    assert failure["ok"] is False
    assert failure["error"]["category"] == "fatal"


def test_observation_truncates_within_token_budget_and_rejects_bad_budget() -> None:
    observer = ToolObserver()
    result = observer.observe("large", {}, lambda: "useful text " * 100, budget=12)
    rejected = observer.observe("bad_budget", {}, lambda: "not called", budget=601)

    assert result["ok"] is True
    assert result["meta"]["truncated"] is True
    assert count_tokens(result["data"]) <= 12
    assert rejected["ok"] is False
    assert rejected["error"]["code"] == "budget_exceeded"


def test_cache_hits_and_does_not_repeat_tool_call() -> None:
    calls = 0

    def lookup(query: str) -> str:
        nonlocal calls
        calls += 1
        return query

    observer = ToolObserver()
    first = observer.observe("lookup", {"query": "same"}, lookup)
    second = observer.observe("lookup", {"query": "same"}, lookup)
    assert calls == 1
    assert first["meta"]["cached"] is False
    assert second["meta"]["cached"] is True


def test_transient_error_retries_and_timeout_is_reported() -> None:
    calls = 0

    def flaky() -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError("temporary")
        return "ok"

    observer = ToolObserver(timeout_seconds=0.01, max_attempts=2, backoff_seconds=0)
    assert observer.observe("flaky", {}, flaky)["ok"] is True
    timeout = observer.observe("slow", {}, lambda: __import__("time").sleep(0.05))
    assert calls == 2
    assert timeout["error"]["code"] == "timeout"
    assert timeout["error"]["retryable"] is True


def test_error_taxonomy_and_ablation_measure_ten_goals() -> None:
    assert classify_error("invalid_arguments", "fix it").action == "return_actionable_error_to_user"
    result = run_ablation()
    assert result["goal_count"] == 10
    assert result["raw"]["successes"] == 0
    assert result["shaped"]["successes"] == 10
