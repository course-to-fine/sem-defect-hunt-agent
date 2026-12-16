"""Budget governor for deep practice burns (soft/hard target bands)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from sem_hunt.budget import PRACTICE_BUDGET, Budget, can_submit

# Client-local a1+a2 ≈ 48 actions / 96 s; +20% safety when twin absolute unknown.
DEFAULT_PRIOR_ACTIONS = 58
DEFAULT_PRIOR_TIME_S = 115.2

SOFT_FRAC = 0.85
HARD_FRAC = 0.90
TARGET_LO_FRAC = 0.80
TARGET_HI_FRAC = 0.90


@dataclass(frozen=True)
class BudgetGovernor:
    """Track prior + session usage against soft/hard fractions of a budget."""

    budget: Budget = PRACTICE_BUDGET
    prior_actions: int = 0
    prior_time_s: float = 0.0
    soft_frac: float = SOFT_FRAC
    hard_frac: float = HARD_FRAC
    target_lo_frac: float = TARGET_LO_FRAC
    target_hi_frac: float = TARGET_HI_FRAC

    @property
    def soft_actions(self) -> int:
        return int(self.budget.actions * self.soft_frac)

    @property
    def hard_actions(self) -> int:
        return int(self.budget.actions * self.hard_frac)

    @property
    def soft_time_s(self) -> float:
        return float(self.budget.time_s) * self.soft_frac

    @property
    def hard_time_s(self) -> float:
        return float(self.budget.time_s) * self.hard_frac

    @property
    def target_lo_actions(self) -> int:
        return int(self.budget.actions * self.target_lo_frac)

    @property
    def target_hi_actions(self) -> int:
        return int(self.budget.actions * self.target_hi_frac)

    @property
    def target_lo_time_s(self) -> float:
        return float(self.budget.time_s) * self.target_lo_frac

    @property
    def target_hi_time_s(self) -> float:
        return float(self.budget.time_s) * self.target_hi_frac

    def total_actions(self, session_actions: int) -> int:
        return int(self.prior_actions) + int(session_actions)

    def total_time_s(self, session_time_s: float) -> float:
        return float(self.prior_time_s) + float(session_time_s)

    def remaining_actions(self, session_actions: int, *, reserve_submit: int = 1) -> int:
        used = self.total_actions(session_actions)
        return max(0, self.budget.actions - used - int(reserve_submit))

    def remaining_time_s(self, session_time_s: float) -> float:
        return max(0.0, float(self.budget.time_s) - self.total_time_s(session_time_s))

    def can_spend(
        self,
        session_actions: int,
        session_time_s: float,
        *,
        extra_actions: int = 1,
        extra_time_s: float = 0.0,
        reserve_submit: int = 1,
    ) -> bool:
        next_a = self.total_actions(session_actions) + int(extra_actions)
        next_t = self.total_time_s(session_time_s) + float(extra_time_s)
        if next_t > self.budget.time_s:
            return False
        return next_a <= self.budget.actions - int(reserve_submit)

    def past_soft(self, session_actions: int, session_time_s: float) -> bool:
        return (
            self.total_actions(session_actions) >= self.soft_actions
            or self.total_time_s(session_time_s) >= self.soft_time_s
        )

    def past_hard(self, session_actions: int, session_time_s: float) -> bool:
        return (
            self.total_actions(session_actions) >= self.hard_actions
            or self.total_time_s(session_time_s) >= self.hard_time_s
        )

    def under_target(self, session_actions: int, session_time_s: float) -> bool:
        """True if still below the 80% band on both axes."""
        return (
            self.total_actions(session_actions) < self.target_lo_actions
            and self.total_time_s(session_time_s) < self.target_lo_time_s
        )

    def in_target_band(self, session_actions: int, session_time_s: float) -> bool:
        a = self.total_actions(session_actions)
        t = self.total_time_s(session_time_s)
        return (
            self.target_lo_actions <= a <= self.target_hi_actions
            or self.target_lo_time_s <= t <= self.target_hi_time_s
        )

    def allow_submit(self, session_actions: int, session_time_s: float) -> tuple[bool, str]:
        """Hard refuse above 90%; require room for the submit write itself."""
        total_a = self.total_actions(session_actions)
        total_t = self.total_time_s(session_time_s)
        if total_t > self.hard_time_s:
            return False, f"past hard time band: {total_t:.1f}s > {self.hard_time_s:.1f}s"
        if total_a >= self.hard_actions:
            return False, f"past hard action band: {total_a} >= {self.hard_actions}"
        if not can_submit(total_a, self.budget):
            return False, f"no actions left for submit: {total_a}/{self.budget.actions}"
        if total_t > self.budget.time_s:
            return False, f"time budget exceeded: {total_t:.1f}s"
        return True, "ok"

    def as_dict(self, session_actions: int = 0, session_time_s: float = 0.0) -> dict[str, Any]:
        return {
            "prior_actions": self.prior_actions,
            "prior_time_s": self.prior_time_s,
            "session_actions": session_actions,
            "session_time_s": session_time_s,
            "total_actions": self.total_actions(session_actions),
            "total_time_s": self.total_time_s(session_time_s),
            "budget_actions": self.budget.actions,
            "budget_time_s": self.budget.time_s,
            "soft_actions": self.soft_actions,
            "hard_actions": self.hard_actions,
            "soft_time_s": self.soft_time_s,
            "hard_time_s": self.hard_time_s,
            "under_target": self.under_target(session_actions, session_time_s),
            "past_soft": self.past_soft(session_actions, session_time_s),
            "past_hard": self.past_hard(session_actions, session_time_s),
        }


def prior_from_phase2_traces(*, safety: float = 1.2) -> tuple[int, float]:
    """Default prior when twin absolute usage is unknown."""
    return (
        int(round(48 * float(safety))),
        float(96.0 * float(safety)),
    )


def extract_twin_usage(payload: Mapping[str, Any] | None) -> tuple[int | None, float | None]:
    """Best-effort parse of twin ``state`` / ``run`` usage fields."""
    if not payload:
        return None, None
    candidates: list[Mapping[str, Any]] = [payload]
    for key in ("run", "timing", "readouts", "budget"):
        nested = payload.get(key)
        if isinstance(nested, Mapping):
            candidates.append(nested)
    actions: int | None = None
    time_s: float | None = None
    for block in candidates:
        for ak in ("actions_used", "actionsUsed", "actions", "budget-actions"):
            if ak in block and block[ak] is not None:
                try:
                    actions = int(block[ak])
                    break
                except (TypeError, ValueError):
                    pass
        for tk in (
            "time_used",
            "wall_used",
            "time_s_used",
            "timeUsed",
            "instrument_s",
            "elapsed",
            "budget-time",
            "t",
        ):
            if tk in block and block[tk] is not None:
                try:
                    time_s = float(block[tk])
                    break
                except (TypeError, ValueError):
                    pass
    return actions, time_s


def make_governor(
    *,
    budget: Budget = PRACTICE_BUDGET,
    prior_actions: int | None = None,
    prior_time_s: float | None = None,
    twin_state: Mapping[str, Any] | None = None,
    use_phase2_prior: bool = True,
) -> BudgetGovernor:
    """Build a governor; prefer twin state, else phase-2 prior with safety."""
    ta, tt = extract_twin_usage(twin_state)
    if ta is None and use_phase2_prior:
        pa, pt = prior_from_phase2_traces()
    else:
        pa, pt = 0, 0.0
    if ta is not None:
        pa = ta
    if tt is not None:
        pt = tt
    if prior_actions is not None:
        pa = int(prior_actions)
    if prior_time_s is not None:
        pt = float(prior_time_s)
    return BudgetGovernor(budget=budget, prior_actions=pa, prior_time_s=pt)
