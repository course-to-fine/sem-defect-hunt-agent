"""Scripted hunt loop: focus → coarse→fine explore → submit; log every action."""

from __future__ import annotations

from typing import Any, Mapping

from sem_hunt.budget import PRACTICE_BUDGET, Budget, assert_within
from sem_hunt.focus import AutoFocusStub, FocusModule
from sem_hunt.policy import ExploreDone, ExplorePolicy, ExploreStep, ScriptedCoarseFine
from sem_hunt.session import SemSession
from sem_hunt.trace import TraceLogger
from sem_hunt.types import Observation


def run_scripted_hunt(
    session: SemSession,
    *,
    focus: FocusModule | None = None,
    policy: ExplorePolicy | None = None,
    logger: TraceLogger | None = None,
    budget: Budget = PRACTICE_BUDGET,
    max_steps: int | None = None,
) -> Mapping[str, Any]:
    """Run focus + explore stubs and submit; returns submit result."""
    log = logger or TraceLogger(also_stdout=True)
    focus_mod: FocusModule = focus or AutoFocusStub(logger=log)
    explore: ExplorePolicy = policy or ScriptedCoarseFine(logger=log)
    cap = budget.actions - 1 if max_steps is None else max_steps

    log.event(
        "start",
        {"budget_actions": budget.actions, "budget_time_s": budget.time_s, "cap": cap},
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )

    assert_within(session.actions_used, session.time_s_used, budget)
    focus_mod.run(session)
    log.event(
        "after_focus",
        {},
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )

    image, readouts = _logged_acquire(session, log, budget)
    obs = Observation(image=image, readouts=readouts)

    steps = 0
    while steps < cap:
        assert_within(session.actions_used, session.time_s_used, budget)
        action = explore.next(session, obs)
        if isinstance(action, ExploreDone):
            log.event(
                "explore_done",
                {"answer": action.answer.as_kwargs(), "note": action.note},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
            assert_within(
                session.actions_used,
                session.time_s_used,
                budget,
                for_submit=True,
            )
            result = session.submit(**action.answer.as_kwargs())
            log.event(
                "submit",
                dict(result),
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
            return result

        if isinstance(action, ExploreStep):
            log.event(
                "set",
                {"controls": action.controls, "note": action.note},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
            session.set(**action.controls)
            if action.wait_s > 0:
                log.event(
                    "wait",
                    {"seconds": action.wait_s},
                    actions_used=session.actions_used,
                    time_s_used=session.time_s_used,
                )
                session.wait(action.wait_s)
            image, readouts = _logged_acquire(session, log, budget)
            obs = Observation(image=image, readouts=readouts)
        steps += 1

    raise RuntimeError(f"explore did not finish within {cap} agent steps")


def _logged_acquire(
    session: SemSession,
    log: TraceLogger,
    budget: Budget,
) -> tuple[Any, Mapping[str, float]]:
    assert_within(session.actions_used, session.time_s_used, budget)
    image, readouts = session.acquire()
    log.event(
        "acquire",
        {
            "shape": list(getattr(image, "shape", [])),
            "readout_keys": sorted(readouts.keys()),
        },
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )
    return image, readouts
