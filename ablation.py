"""Reproducible 10-goal comparison of raw versus budget-shaped observations."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from tokens import count_tokens
from tool_responses import ToolObserver

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Goal:
    goal_id: str
    answer: str


GOALS = tuple(Goal(f"goal-{index:02d}", f"answer-{index:02d}") for index in range(1, 11))
STEP_LIMIT = 4
CONTEXT_BUDGET = 80
OBSERVATION_BUDGET = 80


def _tool_payload(goal: Goal) -> dict[str, Any]:
    # The answer is first so truncation preserves the task-relevant evidence.
    return {
        "goal_id": goal.goal_id,
        "answer": goal.answer,
        "records": [
            {"id": f"noise-{i}", "description": "unrelated archived telemetry " * 12}
            for i in range(30)
        ],
    }


def _validated_answer(observation: str, expected: str) -> tuple[bool, str | None]:
    try:
        parsed = json.loads(observation)
    except json.JSONDecodeError:
        # A compact text observation may be valid even when a truncated JSON body is not.
        if expected in observation:
            return True, expected
        return False, None
    answer = parsed.get("answer") if isinstance(parsed, dict) else None
    if answer == expected:
        return True, answer
    return False, None


def _run_mode(goals: tuple[Goal, ...], shaped: bool) -> dict[str, Any]:
    observer = ToolObserver(timeout_seconds=0.25, backoff_seconds=0)
    successes = 0
    token_total = 0
    rows = []
    quarantined = []
    for goal in goals:
        steps = 0
        while steps < STEP_LIMIT:
            steps += 1
            if shaped:
                result = observer.observe(
                    "lookup_goal",
                    {"goal_id": goal.goal_id},
                    lambda goal_id, current=goal: _tool_payload(current),
                    budget=OBSERVATION_BUDGET,
                )
                observation = result["data"] if result["ok"] else ""
            else:
                observation = json.dumps(_tool_payload(goal), ensure_ascii=False)
                if count_tokens(observation) > CONTEXT_BUDGET:
                    logger.warning("budget_rejected mode=raw goal=%s tokens=%s limit=%s", goal.goal_id, count_tokens(observation), CONTEXT_BUDGET)
                    observation = ""

            token_total += count_tokens(observation)
            valid, answer = _validated_answer(observation, goal.answer)
            if valid:
                successes += 1
                rows.append({"goal": goal.goal_id, "success": True, "steps": steps, "answer": answer})
            else:
                quarantined.append({"goal": goal.goal_id, "reason": "unvalidated_or_missing_answer"})
                rows.append({"goal": goal.goal_id, "success": False, "steps": steps, "answer": None})
            break
        else:
            logger.error("step_limit_reached mode=%s goal=%s limit=%s", "shaped" if shaped else "raw", goal.goal_id, STEP_LIMIT)
    return {
        "successes": successes,
        "goals": len(goals),
        "success_rate": successes / len(goals) if goals else 0.0,
        "observation_tokens": token_total,
        "results": rows,
        "quarantined": quarantined,
    }


def run_ablation() -> dict[str, Any]:
    raw = _run_mode(GOALS, shaped=False)
    shaped = _run_mode(GOALS, shaped=True)
    return {
        "experiment": "raw_vs_budget_shaped_tool_observations",
        "goal_count": len(GOALS),
        "context_budget_tokens": CONTEXT_BUDGET,
        "observation_budget_tokens": OBSERVATION_BUDGET,
        "raw": raw,
        "shaped": shaped,
        "success_rate_delta": shaped["success_rate"] - raw["success_rate"],
        "note": "Local deterministic benchmark; no remote model or API credentials are used.",
    }
