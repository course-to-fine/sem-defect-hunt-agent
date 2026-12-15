"""Action / time budgets for practice and scored challenge runs."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Budget:
    time_s: float
    actions: int
    attempts: int = 1


# Scored-challenge budget from live challenge briefings (2026-12-14 scrape).
SCORED_BUDGET = Budget(time_s=600.0, actions=150, attempts=1)

# Practice-challenge briefings: larger wall-clock / action caps; still 0 points.
PRACTICE_BUDGET = Budget(time_s=1200.0, actions=420, attempts=3)


def agent_action_cap(budget: Budget, *, reserve_submit: int = 1) -> int:
    """Max actions the agent may use before the reserved submit."""
    if reserve_submit < 0:
        raise ValueError("reserve_submit must be >= 0")
    return max(0, budget.actions - reserve_submit)


def can_act(actions_used: int, budget: Budget, *, reserve_submit: int = 1) -> bool:
    return actions_used < agent_action_cap(budget, reserve_submit=reserve_submit)


def can_submit(actions_used: int, budget: Budget) -> bool:
    return actions_used < budget.actions


def within_time(time_s_used: float, budget: Budget) -> bool:
    return time_s_used <= budget.time_s


def assert_within(
    actions_used: int,
    time_s_used: float,
    budget: Budget,
    *,
    reserve_submit: int = 1,
    for_submit: bool = False,
) -> None:
    """Raise ``RuntimeError`` if the run is over budget."""
    if not within_time(time_s_used, budget):
        raise RuntimeError(
            f"time budget exceeded: {time_s_used:.3f}s > {budget.time_s:.3f}s"
        )
    if for_submit:
        if not can_submit(actions_used, budget):
            raise RuntimeError(
                f"no actions left for submit: used {actions_used}/{budget.actions}"
            )
        return
    if not can_act(actions_used, budget, reserve_submit=reserve_submit):
        raise RuntimeError(
            f"action budget exhausted (reserve {reserve_submit} for submit): "
            f"used {actions_used}/{budget.actions}"
        )
