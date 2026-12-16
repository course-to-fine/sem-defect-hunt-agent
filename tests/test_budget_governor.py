"""BudgetGovernor soft/hard bands and priors."""

from __future__ import annotations

import pytest

from sem_hunt.budget import PRACTICE_BUDGET
from sem_hunt.budget_governor import (
    BudgetGovernor,
    extract_twin_usage,
    make_governor,
    prior_from_phase2_traces,
)


def test_prior_from_phase2():
    a, t = prior_from_phase2_traces()
    assert a == 58
    assert t == pytest.approx(115.2)


def test_soft_hard_bands():
    g = BudgetGovernor(budget=PRACTICE_BUDGET, prior_actions=58, prior_time_s=115.2)
    assert g.soft_actions == int(420 * 0.85)
    assert g.hard_actions == int(420 * 0.90)
    assert g.under_target(0, 0.0) is True
    # Session alone 300 actions → total 358 ≥ soft
    assert g.past_soft(300, 0.0) is True
    assert g.past_hard(400, 0.0) is True


def test_allow_submit_hard_refuse():
    g = BudgetGovernor(budget=PRACTICE_BUDGET, prior_actions=0, prior_time_s=0.0)
    ok, _ = g.allow_submit(100, 100.0)
    assert ok is True
    ok2, reason = g.allow_submit(g.hard_actions, 100.0)
    assert ok2 is False
    assert "hard" in reason


def test_extract_twin_usage():
    a, t = extract_twin_usage({"run": {"actions_used": 16, "time_s_used": 27.3}})
    assert a == 16
    assert t == 27.3
    a2, t2 = extract_twin_usage(
        {"run": {"actions_used": 248, "time_used": 635.7, "wall_used": 635.7}}
    )
    assert a2 == 248
    assert t2 == 635.7


def test_make_governor_phase2_prior():
    g = make_governor(use_phase2_prior=True)
    assert g.prior_actions == 58
    g0 = make_governor(use_phase2_prior=False)
    assert g0.prior_actions == 0
