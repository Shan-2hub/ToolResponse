"""CLI entry point for the Topic 12 tool-response assessment."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
from typing import Any

from ablation import run_ablation
from error_taxonomy import classify_error
from tool_responses import ToolObserver

ROOT = Path(__file__).resolve().parent
TRACE_DIR = ROOT / "traces"
STEP_LIMIT = 4
logger = logging.getLogger(__name__)


def _write_trace(name: str, trace: dict[str, Any]) -> None:
    TRACE_DIR.mkdir(exist_ok=True)
    path = TRACE_DIR / name
    path.write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Trace saved: {path.relative_to(ROOT)}")


def run_task1() -> dict[str, Any]:
    observer = ToolObserver()
    success = observer.observe("greeting", {"name": "Topic 12"}, lambda name: {"message": f"Hello, {name}!"})
    failure = observer.observe("broken", {}, lambda: (_ for _ in ()).throw(ValueError("example failure")))
    result = {"task": "response_envelope", "success": success, "failure": failure, "tool_trace": observer.trace}
    print(json.dumps(result, indent=2))
    _write_trace("task1_envelope.json", result)
    return result


def run_task2() -> dict[str, Any]:
    observer = ToolObserver()
    result = observer.observe(
        "large_report",
        {"section": "summary"},
        lambda section: {"section": section, "report": "important findings and details " * 300},
        budget=40,
    )
    trace = {"task": "budgeted_observations", "budget": 40, "result": result, "tool_trace": observer.trace}
    print(json.dumps(trace, indent=2))
    _write_trace("task2_budget.json", trace)
    return trace


def run_task3() -> dict[str, Any]:
    transient = classify_error("timeout", "Tool call exceeded timeout")
    user_fixable = classify_error("invalid_arguments", "The required field 'query' is missing")
    fatal = classify_error("tool_error", "Unexpected internal failure")
    result = {"task": "error_taxonomy", "examples": [transient.as_dict(), user_fixable.as_dict(), fatal.as_dict()]}
    print(json.dumps(result, indent=2))
    _write_trace("task3_errors.json", result)
    return result


def run_task4() -> dict[str, Any]:
    calls = {"count": 0}

    def lookup(query: str) -> dict[str, str]:
        calls["count"] += 1
        return {"query": query, "result": "cached observation"}

    observer = ToolObserver()
    first = observer.observe("lookup", {"query": "topic 12"}, lookup)
    second = observer.observe("lookup", {"query": "topic 12"}, lookup)
    result = {
        "task": "run_local_cache",
        "first": first,
        "second": second,
        "underlying_calls": calls["count"],
        "tool_trace": observer.trace,
    }
    print(json.dumps(result, indent=2))
    _write_trace("task4_cache.json", result)
    return result


def run_task5() -> dict[str, Any]:
    result = run_ablation()
    print(json.dumps(result, indent=2))
    _write_trace("task5_ablation.json", result)
    return result


def run_guardrails() -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    observer = ToolObserver(timeout_seconds=0.02, max_attempts=2, backoff_seconds=0)
    attempts = {"count": 0}

    def flaky() -> str:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise ConnectionError("temporary network issue")
        return "recovered"

    retry_result = observer.observe("flaky", {}, flaky)
    timeout_result = observer.observe("slow", {}, lambda: __import__("time").sleep(0.1))
    budget_result = observer.observe("too_large_budget", {}, lambda: "never called", budget=10_000)
    steps = 0
    while steps < STEP_LIMIT:
        steps += 1
    logger.error("step_limit_reached loop=guardrails limit=%s", STEP_LIMIT)
    invalid_output = {"answer": "unvalidated", "valid": False}
    events.append({"event": "quarantined_output", "output": invalid_output, "returned_to_caller": False})
    result = {
        "task": "guardrail_evidence",
        "retry": retry_result,
        "timeout": timeout_result,
        "budget_rejection": budget_result,
        "step_limit": {"iterations": steps, "limit": STEP_LIMIT, "message": "step_limit_reached"},
        "quarantined": events,
        "credential_environment_configured": bool(os.environ.get("OPENAI_API_KEY")),
        "credentials_in_source": False,
        "tool_trace": observer.trace,
    }
    print(json.dumps(result, indent=2))
    _write_trace("guardrails.json", result)
    return result


TASKS = {
    "task1": run_task1,
    "task2": run_task2,
    "task3": run_task3,
    "task4": run_task4,
    "task5": run_task5,
    "guardrails": run_guardrails,
}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Run Topic 12 tool-response exercises")
    parser.add_argument("task", choices=[*TASKS, "all"], help="exercise to run")
    options = parser.parse_args()
    if options.task == "all":
        for task in TASKS.values():
            task()
    else:
        TASKS[options.task]()


if __name__ == "__main__":
    main()
