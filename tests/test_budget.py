import pytest

from sem_hunt.budget import (
    PRACTICE_BUDGET,
    SCORED_BUDGET,
    agent_action_cap,
    assert_within,
    can_act,
    can_submit,
    within_time,
)


def test_scored_budget_constants():
    assert SCORED_BUDGET.time_s == 600
    assert SCORED_BUDGET.actions == 150
    assert SCORED_BUDGET.attempts == 1


def test_practice_budget_constants():
    assert PRACTICE_BUDGET.time_s == 1200
    assert PRACTICE_BUDGET.actions == 420
    assert PRACTICE_BUDGET.attempts == 3
    assert agent_action_cap(PRACTICE_BUDGET) == 419


def test_agent_action_cap_reserves_submit():
    assert agent_action_cap(SCORED_BUDGET) == 149
    assert agent_action_cap(SCORED_BUDGET, reserve_submit=0) == 150


def test_can_act_and_submit():
    assert can_act(0, SCORED_BUDGET)
    assert can_act(148, SCORED_BUDGET)
    assert not can_act(149, SCORED_BUDGET)
    assert can_submit(149, SCORED_BUDGET)
    assert not can_submit(150, SCORED_BUDGET)


def test_within_time():
    assert within_time(600.0, SCORED_BUDGET)
    assert not within_time(600.1, SCORED_BUDGET)


def test_assert_within_raises():
    with pytest.raises(RuntimeError, match="action budget"):
        assert_within(149, 0.0, SCORED_BUDGET)
    with pytest.raises(RuntimeError, match="time budget"):
        assert_within(0, 601.0, SCORED_BUDGET)
    assert_within(149, 0.0, SCORED_BUDGET, for_submit=True)
