"""Scripted hunt loop: focus → coarse→fine explore → submit; log every action."""

from __future__ import annotations

from collections.abc import Callable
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
    submit: bool = True,
    max_proposals: int = 1,
    policy_factory: Callable[[], ExplorePolicy] | None = None,
) -> Mapping[str, Any]:
    """Run focus + explore; submit or record proposed answers.

    When ``submit`` is False (sandbox rehearsal), ``ExploreDone`` is logged as
    ``proposed_answer`` and never sent to the twin. Up to ``max_proposals``
    proposals are collected; after each (except the last), ``policy_factory``
    rebuilds the explore policy if provided, else the same policy continues.
    """
    log = logger or TraceLogger(also_stdout=True)
    focus_mod: FocusModule = focus or AutoFocusStub(logger=log)
    explore: ExplorePolicy = policy or ScriptedCoarseFine(logger=log)
    if max_proposals < 1:
        raise ValueError("max_proposals must be >= 1")
    # Reserve one action for a real submit; sandbox proposals need no reserve.
    reserve = 1 if submit else 0
    cap = budget.actions - reserve if max_steps is None else max_steps

    log.event(
        "start",
        {
            "budget_actions": budget.actions,
            "budget_time_s": budget.time_s,
            "cap": cap,
            "submit": submit,
            "max_proposals": max_proposals,
        },
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )

    assert_within(
        session.actions_used,
        session.time_s_used,
        budget,
        reserve_submit=reserve,
    )
    focus_mod.run(session)
    log.event(
        "after_focus",
        {},
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )

    image, readouts = _logged_acquire(
        session, log, budget, reserve_submit=reserve
    )
    obs = Observation(image=image, readouts=readouts)

    proposals: list[dict[str, Any]] = []
    steps = 0
    while steps < cap:
        assert_within(
            session.actions_used,
            session.time_s_used,
            budget,
            reserve_submit=reserve,
        )
        action = explore.next(session, obs)
        if isinstance(action, ExploreDone):
            answer_kw = action.answer.as_kwargs()
            log.event(
                "explore_done",
                {"answer": answer_kw, "note": action.note},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
            if not submit:
                proposal = {
                    "answer": answer_kw,
                    "note": action.note,
                    "actions_used": session.actions_used,
                    "time_s_used": session.time_s_used,
                }
                proposals.append(proposal)
                log.event(
                    "proposed_answer",
                    proposal,
                    actions_used=session.actions_used,
                    time_s_used=session.time_s_used,
                )
                if len(proposals) >= max_proposals:
                    return {
                        "ok": None,
                        "proposed": True,
                        "answer": answer_kw,
                        "proposals": proposals,
                        "note": action.note,
                    }
                if policy_factory is not None:
                    explore = policy_factory()
                steps += 1
                continue

            assert_within(
                session.actions_used,
                session.time_s_used,
                budget,
                for_submit=True,
            )
            result = session.submit(**answer_kw)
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
            image, readouts = _logged_acquire(
                session, log, budget, reserve_submit=reserve
            )
            obs = Observation(image=image, readouts=readouts)
        steps += 1

    if proposals:
        last = proposals[-1]
        return {
            "ok": None,
            "proposed": True,
            "answer": last["answer"],
            "proposals": proposals,
            "note": "budget exhausted after partial proposals",
        }
    raise RuntimeError(f"explore did not finish within {cap} agent steps")


def _logged_acquire(
    session: SemSession,
    log: TraceLogger,
    budget: Budget,
    *,
    reserve_submit: int = 1,
) -> tuple[Any, Mapping[str, float]]:
    assert_within(
        session.actions_used,
        session.time_s_used,
        budget,
        reserve_submit=reserve_submit,
    )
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
