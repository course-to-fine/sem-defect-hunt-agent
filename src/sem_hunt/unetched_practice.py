"""Unattended practice repeat for try-hunt-patch-unetched.

One new open run. Hunt until about 80% of that run's server clock, then one
measure Submit of this run's accepted median. Practice score stays 0.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from sem_hunt.budget import PRACTICE_BUDGET, Budget
from sem_hunt.budget_governor import BudgetGovernor
from sem_hunt.unetched_series import (
    TASK_ID,
    UNETCHED_MAG_RANGE,
    accepted_cluster_numbers,
    close_orphan_sandboxes,
)

# Morning hunt: about 113 s wall and 35 actions. The look-ahead uses the
# larger of this estimate and the median of hunts already finished.
PLAN_HUNT_WALL_S = 113.0
PLAN_HUNT_ACTIONS = 35
PLAN_HUNT_INSTRUMENT_S = 60.0
_SEARCH_MISS = "search did not put the target class in frame"


class PracticeBlocked(RuntimeError):
    """A practice start the sandbox gate refused."""


def instrument_clock(session: Any) -> tuple[int, float]:
    """Actions and instrument seconds on the open run.

    ``sim_used`` is the instrument clock. ``wall_used`` is only an estimate
    of that clock, so a resume does not stop on it.
    """
    state = _state_blocks(session)
    actions = _first_number(state, ("actions_used", "actionsUsed", "actions", "budget-actions"))
    sim_s = _first_number(state, ("sim_used", "instrument_s"))
    if actions is None:
        actions = getattr(session, "actions_used", 0)
    if sim_s is None:
        sim_s = getattr(session, "time_s_used", 0.0)
    return int(actions or 0), float(sim_s or 0.0)


def actions_allow_hunt(
    actions: int,
    instrument_s: float,
    *,
    hunt_actions: int,
    hunt_instrument_s: float,
    budget: Budget = PRACTICE_BUDGET,
) -> bool:
    """True when this hunt fits in the actions still left and in instrument time."""
    if int(actions) + int(hunt_actions) > int(budget.actions):
        return False
    if float(instrument_s) + float(hunt_instrument_s) > float(budget.time_s):
        return False
    return True


def server_clock(session: Any) -> tuple[int, float]:
    """Actions and wall on the open run.

    Prefer ``wall_used``, then ``time_used``, from the twin state. Fall back
    to the session counters when the state payload has neither.
    """
    state = _state_blocks(session)
    actions = _first_number(state, ("actions_used", "actionsUsed", "actions", "budget-actions"))
    time_s = _first_number(state, ("wall_used", "time_used", "time_s_used", "timeUsed"))
    if actions is None:
        actions = getattr(session, "actions_used", 0)
    if time_s is None:
        time_s = getattr(session, "time_s_used", 0.0)
    return int(actions or 0), float(time_s or 0.0)


def hunt_cost(
    walls_s: Sequence[float],
    actions: Sequence[int],
) -> tuple[int, float]:
    """Actions and wall the next hunt is assumed to cost."""
    wall = PLAN_HUNT_WALL_S
    acts = PLAN_HUNT_ACTIONS
    if walls_s:
        wall = max(wall, float(np.median(np.asarray(list(walls_s), dtype=np.float64))))
    if actions:
        acts = max(acts, int(round(float(np.median(np.asarray(list(actions), dtype=np.float64))))))
    return acts, wall


def should_start_hunt(
    actions: int,
    time_s: float,
    *,
    hunt_actions: int,
    hunt_wall_s: float,
    budget: Budget = PRACTICE_BUDGET,
) -> bool:
    """True while the run is under 80% and the next hunt would finish under 90%."""
    gov = BudgetGovernor(budget=budget)
    if not gov.under_target(actions, time_s):
        return False
    if float(time_s) + float(hunt_wall_s) > gov.hard_time_s:
        return False
    if int(actions) + int(hunt_actions) >= gov.hard_actions:
        return False
    return True


def record_submit(reply: Mapping[str, Any]) -> dict[str, Any]:
    """Practice score 0 is expected. ``correct`` is the judgment."""
    correct = bool(reply.get("correct"))
    reason = reply.get("reason")
    return {
        "accepted": correct,
        "correct": correct,
        "reason": None if correct else reason,
        "score": reply.get("score"),
        "attempts_left": reply.get("attempts_left"),
        "status": reply.get("status"),
    }


def gate_reason_text(result: Mapping[str, Any]) -> str:
    """The gate's own words. An empty answer is not a reason."""
    sharp = result.get("sharp") if isinstance(result.get("sharp"), Mapping) else {}
    reasons = sharp.get("gate_reasons") if isinstance(sharp, Mapping) else None
    if not isinstance(reasons, list):
        reasons = result.get("gate_reasons")
    if not isinstance(reasons, list):
        return ""
    parts = [str(reason) for reason in reasons if str(reason).strip()]
    return "; ".join(parts)


def framed_square(result: Mapping[str, Any]) -> bool:
    """True when this hunt framed a square, even if the gate refused the fit.

    A search miss is not a frame. The next pose is drawn only then.
    """
    text = gate_reason_text(result)
    if _SEARCH_MISS in text:
        return False
    estimate = result.get("estimate") if isinstance(result.get("estimate"), Mapping) else {}
    span = estimate.get("span_px") if isinstance(estimate, Mapping) else None
    if isinstance(span, (int, float)) and float(span) > 1.0:
        return True
    return "fills" in text or "edge uncertainty" in text


def classify_hunt_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Tag each hunt with one of the four outcomes. Issues pass through."""
    hunts = [dict(row) for row in rows if row.get("kind", "hunt") == "hunt"]
    numbers = accepted_cluster_numbers(hunts)
    kept = [float(value) for value in numbers["kept_m"]]
    tagged: list[dict[str, Any]] = []
    hunt_index = 0
    for row in rows:
        item = dict(row)
        if item.get("kind", "hunt") != "hunt":
            tagged.append(item)
            continue
        text = str(item.get("failure_mode") or "")
        gate = item.get("gate_ok") is True and isinstance(item.get("value_m"), (int, float))
        if not gate:
            if _SEARCH_MISS in text or (
                not text and item.get("value_m") is None and item.get("span_px") is None
            ):
                item["outcome"] = "miss"
            else:
                item["outcome"] = "gate_fail"
        elif not numbers["submit"]:
            item["outcome"] = "gate_pass"
        elif any(float(item["value_m"]) == value for value in kept):
            item["outcome"] = "gate_pass_cluster"
        else:
            item["outcome"] = "gate_pass_far"
        item["kind"] = "hunt"
        item["trial"] = hunt_index
        hunt_index += 1
        tagged.append(item)
    return tagged


class DrySession:
    """Clock and submit stand-in. No twin and no restart."""

    def __init__(self) -> None:
        self.actions_used = 0
        self.time_s_used = 0.0
        self.submitted: dict[str, float] | None = None
        self.closed = False

    def twin_state(self) -> dict[str, float]:
        return {"actions_used": self.actions_used, "wall_used": self.time_s_used}

    def submit(self, **answer: float) -> dict[str, Any]:
        self.actions_used += 1
        self.submitted = {key: float(value) for key, value in answer.items()}
        return {
            "correct": True,
            "reason": None,
            "score": 0,
            "attempts_left": 2,
            "status": "solved",
        }

    def close(self) -> None:
        self.closed = True


def _dry_hunt(session: DrySession, trial_dir: Path, index: int) -> dict[str, Any]:
    """Advance the dry clock by the planning estimate and return a length."""
    del trial_dir
    session.actions_used += PLAN_HUNT_ACTIONS
    session.time_s_used += PLAN_HUNT_WALL_S
    if index % 5 == 3:
        value = 3.83e-4
    else:
        cycle = (5.990e-5, 5.995e-5, 6.000e-5, 5.993e-5)
        value = cycle[index % len(cycle)]
    return {
        "answer": {"value": value},
        "estimate": {"error_m": 1.0e-7},
        "sharp": {"gate_ok": True},
        "actions_used": session.actions_used,
        "instrument_s_used": 50.0,
    }


def run_practice_repeat(
    campaign_dir: Path,
    *,
    live: bool,
    master_seed: int = 1,
    session_factory: Callable[[], Any] | None = None,
    hunt_fn: Callable[..., dict[str, Any]] | None = None,
    close_sandboxes: Callable[[], int] | None = None,
) -> dict[str, Any]:
    """Repeat hunts on one session, then submit the median or withhold it."""
    campaign_dir.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    gov = BudgetGovernor(budget=PRACTICE_BUDGET)
    launch = {
        "campaign": "unetched_practice",
        "task": TASK_ID,
        "grid_half": 0,
        "live": bool(live),
        "restart": bool(live),
        "budget_time_s": PRACTICE_BUDGET.time_s,
        "budget_actions": PRACTICE_BUDGET.actions,
        "stop_time_s": gov.target_lo_time_s,
        "stop_actions": gov.target_lo_actions,
        "hard_time_s": gov.hard_time_s,
        "hard_actions": gov.hard_actions,
        "started_utc": started,
        "master_seed": int(master_seed),
    }
    (campaign_dir / "launch.json").write_text(
        json.dumps(launch, indent=2) + "\n",
        encoding="utf-8",
    )
    rows: list[dict[str, Any]] = []
    summary: dict[str, Any] = {
        "campaign_dir": str(campaign_dir),
        "live": bool(live),
        "submitted": False,
        "withheld": None,
        "reply": None,
        "cluster": None,
        "issues": [],
    }

    def issue(name: str, what: str, change: str) -> None:
        row = {"kind": "issue", "issue": name, "what": what, "change": change}
        rows.append(row)
        summary["issues"].append(row)
        _write_rows(campaign_dir, rows)
        _emit(campaign_dir, f"issue · {name} · {what} · {change}")

    session: Any = None
    try:
        if session_factory is not None:
            session = session_factory()
        elif live:
            session = _open_live_session(close_sandboxes)
        else:
            session = DrySession()
        _emit(campaign_dir, _status_line(campaign_dir, server_s=0.0))
        if hunt_fn is not None:
            bound = hunt_fn
        elif live:
            hold_pose = {"draw": True}

            def bound(session: Any, trial_dir: Path, index: int, _seed: int = master_seed) -> dict[str, Any]:
                result = _live_hunt(
                    session,
                    trial_dir,
                    index,
                    seed=_seed + index,
                    pose=hold_pose["draw"],
                )
                hold_pose["draw"] = not framed_square(result)
                return result
        else:
            bound = _dry_hunt

        walls: list[float] = []
        deltas: list[int] = []
        index = 0
        aborted = False
        while True:
            actions, time_s = server_clock(session)
            cost_actions, cost_wall = hunt_cost(walls, deltas)
            if not should_start_hunt(
                actions,
                time_s,
                hunt_actions=cost_actions,
                hunt_wall_s=cost_wall,
            ):
                break
            trial_dir = campaign_dir / f"trial-{index:03d}"
            trial_dir.mkdir(parents=True, exist_ok=True)
            before_actions, before_time = actions, time_s
            try:
                result = bound(session, trial_dir, index)
            except Exception as exc:  # noqa: BLE001 — record and stop
                issue(type(exc).__name__, _short(exc), "stop; no further hunt and no submit")
                aborted = True
                break
            if not isinstance(result, dict):
                issue("hunt", "hunt returned no result", "stop; no further hunt and no submit")
                aborted = True
                break
            after_actions, after_time = server_clock(session)
            walls.append(max(0.0, after_time - before_time))
            deltas.append(max(0, after_actions - before_actions))
            row = _hunt_row(index, trial_dir, result, after_actions, after_time)
            rows.append(row)
            rows = classify_hunt_rows(rows)
            _write_rows(campaign_dir, rows)
            hunts_now = [item for item in rows if item.get("kind") == "hunt"]
            _write_result(trial_dir, result, hunts_now[-1] if hunts_now else row)
            line = _status_line(campaign_dir, server_s=after_time)
            _emit(campaign_dir, line)
            index += 1

        actions, time_s = server_clock(session) if session is not None else (0, 0.0)
        hunts = [row for row in rows if row.get("kind") == "hunt"]
        cluster = accepted_cluster_numbers(hunts)
        summary["cluster"] = cluster
        summary["server_actions"] = actions
        summary["server_s"] = time_s
        if aborted:
            summary["withheld"] = "stopped after a problem"
        elif not cluster["submit"]:
            summary["withheld"] = "fewer than two lengths in the cluster"
            _emit(campaign_dir, "withheld · fewer than two lengths in the cluster")
        else:
            allowed, reason = gov.allow_submit(actions, time_s)
            if not allowed:
                summary["withheld"] = reason
                issue("submit", reason, "withhold the median")
            else:
                reply = session.submit(value=float(cluster["median_m"]))
                recorded = record_submit(reply if isinstance(reply, Mapping) else {"result": reply})
                summary["submitted"] = True
                summary["reply"] = recorded
                summary["value_m"] = float(cluster["median_m"])
                rows.append({"kind": "submit", **recorded, "value_m": float(cluster["median_m"])})
                _write_rows(campaign_dir, rows)
                judgment = "accepted" if recorded["accepted"] else f"reason {recorded['reason']}"
                _emit(
                    campaign_dir,
                    (
                        f"submit · {judgment} · value {float(cluster['median_m']):.6e} m "
                        f"· score {recorded['score']} · attempts_left {recorded['attempts_left']} "
                        f"· status {recorded['status']}"
                    ),
                )
    except PracticeBlocked as exc:
        issue("practice_start_block", str(exc), "stop; do not restart")
        summary["withheld"] = str(exc)
    except Exception as exc:  # noqa: BLE001 — open failure, including 429
        name = "429" if "429" in str(exc) else type(exc).__name__
        issue(name, _short(exc), "stop; do not open another session")
        summary["withheld"] = _short(exc)
    finally:
        if session is not None:
            close = getattr(session, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass
    summary["rows"] = rows
    report = render_practice_report(summary)
    (campaign_dir / "campaign_report.md").write_text(report, encoding="utf-8")
    summary["report"] = str(campaign_dir / "campaign_report.md")
    return summary


def _seed_action_counter(session: Any, actions: int) -> None:
    """Make the hunt's local cap the server's action count.

    The wrapper starts at zero. Without this seed a resumed hunt would spend
    another full budget on top of the actions already used.
    """
    if hasattr(session, "_actions_used"):
        session._actions_used = int(actions)


def _attach_open_session() -> Any:
    """Wrap the open practice session. No start and no restart."""
    from sem_hunt.backends.twin import SemTwinSession, load_dotenv, make_client

    load_dotenv()
    client = make_client()
    found = None
    for raw in client.sessions():
        challenge = raw.challenge
        challenge_id = challenge.get("id") if isinstance(challenge, dict) else challenge
        if challenge_id == TASK_ID:
            found = raw
            break
    if found is None:
        client.close()
        raise PracticeBlocked("no open try-hunt-patch-unetched session")
    session = SemTwinSession(client=client, _session=found, mode="challenge")
    actions, _instrument_s = instrument_clock(session)
    _seed_action_counter(session, actions)
    return session


def _resume_status(campaign_dir: Path, *, actions: int, instrument_s: float) -> str:
    try:
        from sem_hunt.operator_status import build_status

        line = str(build_status(campaign_dir).get("line") or "open")
    except Exception:  # noqa: BLE001
        line = "open"
    return (
        f"{line} · actions {int(actions)}/{PRACTICE_BUDGET.actions}"
        f" · instrument {float(instrument_s):.0f} s"
    )


def run_practice_resume(
    campaign_dir: Path,
    *,
    master_seed: int = 1,
    session_factory: Callable[[], Any] | None = None,
    hunt_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Keep hunting the open try until the next hunt would pass the action cap.

    Instrument seconds are the time budget. Wall time is not. No restart.
    Submit only when this resume's cluster has two lengths and one action remains.
    """
    campaign_dir.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    launch = {
        "campaign": "unetched_practice_resume",
        "task": TASK_ID,
        "grid_half": 0,
        "live": session_factory is None,
        "restart": False,
        "clock": "sim_used",
        "budget_time_s": PRACTICE_BUDGET.time_s,
        "budget_actions": PRACTICE_BUDGET.actions,
        "started_utc": started,
        "master_seed": int(master_seed),
    }
    (campaign_dir / "launch.json").write_text(
        json.dumps(launch, indent=2) + "\n",
        encoding="utf-8",
    )
    rows: list[dict[str, Any]] = []
    summary: dict[str, Any] = {
        "campaign_dir": str(campaign_dir),
        "live": session_factory is None,
        "submitted": False,
        "withheld": None,
        "reply": None,
        "cluster": None,
        "issues": [],
    }

    def issue(name: str, what: str, change: str) -> None:
        row = {"kind": "issue", "issue": name, "what": what, "change": change}
        rows.append(row)
        summary["issues"].append(row)
        _write_rows(campaign_dir, rows)
        _emit(campaign_dir, f"issue · {name} · {what} · {change}")

    session: Any = None
    try:
        session = session_factory() if session_factory is not None else _attach_open_session()
        if hunt_fn is not None:
            bound = hunt_fn
        else:
            hold_pose = {"draw": True}

            def bound(session: Any, trial_dir: Path, index: int, _seed: int = master_seed) -> dict[str, Any]:
                actions_now, _instrument_now = instrument_clock(session)
                _seed_action_counter(session, actions_now)
                result = _live_hunt(
                    session,
                    trial_dir,
                    index,
                    seed=_seed + index,
                    pose=hold_pose["draw"],
                )
                hold_pose["draw"] = not framed_square(result)
                return result

        actions, instrument_s = instrument_clock(session)
        _emit(campaign_dir, _resume_status(campaign_dir, actions=actions, instrument_s=instrument_s))
        spent: list[int] = []
        instrument_steps: list[float] = []
        index = 0
        aborted = False
        while True:
            actions, instrument_s = instrument_clock(session)
            hunt_actions = PLAN_HUNT_ACTIONS
            hunt_instrument = PLAN_HUNT_INSTRUMENT_S
            if spent:
                hunt_actions = max(hunt_actions, int(round(float(np.median(np.asarray(spent, dtype=np.float64))))))
            if instrument_steps:
                hunt_instrument = max(
                    hunt_instrument,
                    float(np.median(np.asarray(instrument_steps, dtype=np.float64))),
                )
            if not actions_allow_hunt(
                actions,
                instrument_s,
                hunt_actions=hunt_actions,
                hunt_instrument_s=hunt_instrument,
            ):
                break
            trial_dir = campaign_dir / f"trial-{index:03d}"
            trial_dir.mkdir(parents=True, exist_ok=True)
            before_actions, before_instrument = actions, instrument_s
            try:
                result = bound(session, trial_dir, index)
            except Exception as exc:  # noqa: BLE001 — record and stop; do not write again
                issue(type(exc).__name__, _short(exc), "stop; no further write")
                aborted = True
                break
            if not isinstance(result, dict):
                issue("hunt", "hunt returned no result", "stop; no further write")
                aborted = True
                break
            after_actions, after_instrument = instrument_clock(session)
            spent.append(max(0, after_actions - before_actions))
            instrument_steps.append(max(0.0, after_instrument - before_instrument))
            row = _hunt_row(index, trial_dir, result, after_actions, after_instrument)
            rows.append(row)
            rows = classify_hunt_rows(rows)
            _write_rows(campaign_dir, rows)
            hunts_now = [item for item in rows if item.get("kind") == "hunt"]
            _write_result(trial_dir, result, hunts_now[-1] if hunts_now else row)
            _emit(
                campaign_dir,
                _resume_status(campaign_dir, actions=after_actions, instrument_s=after_instrument),
            )
            index += 1

        actions, instrument_s = instrument_clock(session) if session is not None else (0, 0.0)
        hunts = [row for row in rows if row.get("kind") == "hunt"]
        cluster = accepted_cluster_numbers(hunts)
        summary["cluster"] = cluster
        summary["server_actions"] = actions
        summary["instrument_s"] = instrument_s
        if aborted:
            summary["withheld"] = "stopped after a problem"
        elif not cluster["submit"]:
            summary["withheld"] = "fewer than two lengths in the cluster"
            _emit(campaign_dir, "withheld · fewer than two lengths in the cluster")
        elif actions >= PRACTICE_BUDGET.actions or instrument_s > PRACTICE_BUDGET.time_s:
            summary["withheld"] = "no room left for the submit write"
            _emit(campaign_dir, "withheld · no room left for the submit write")
        else:
            reply = session.submit(value=float(cluster["median_m"]))
            recorded = record_submit(reply if isinstance(reply, Mapping) else {"result": reply})
            summary["submitted"] = True
            summary["reply"] = recorded
            summary["value_m"] = float(cluster["median_m"])
            rows.append({"kind": "submit", **recorded, "value_m": float(cluster["median_m"])})
            _write_rows(campaign_dir, rows)
            judgment = "accepted" if recorded["accepted"] else f"reason {recorded['reason']}"
            _emit(
                campaign_dir,
                (
                    f"submit · {judgment} · value {float(cluster['median_m']):.6e} m "
                    f"· score {recorded['score']} · attempts_left {recorded['attempts_left']} "
                    f"· status {recorded['status']}"
                ),
            )
    except PracticeBlocked as exc:
        issue("practice_start_block", str(exc), "stop; do not restart")
        summary["withheld"] = str(exc)
    except Exception as exc:  # noqa: BLE001
        name = "429" if "429" in str(exc) else type(exc).__name__
        issue(name, _short(exc), "stop; do not open another session")
        summary["withheld"] = _short(exc)
    finally:
        if session is not None:
            close = getattr(session, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass
    summary["rows"] = rows
    report = render_practice_report(summary)
    (campaign_dir / "campaign_report.md").write_text(report, encoding="utf-8")
    summary["report"] = str(campaign_dir / "campaign_report.md")
    return summary


def render_practice_report(summary: Mapping[str, Any]) -> str:
    """Median, error, submit reply, and the issue list."""
    cluster = summary.get("cluster") if isinstance(summary.get("cluster"), Mapping) else {}
    rows = summary.get("rows") if isinstance(summary.get("rows"), list) else []
    hunts = [row for row in rows if isinstance(row, Mapping) and row.get("kind") == "hunt"]
    counts: dict[str, int] = {}
    for row in hunts:
        name = str(row.get("outcome") or "miss")
        counts[name] = counts.get(name, 0) + 1
    lines = [
        "# Unetched practice repeat",
        "",
        f"Task: {TASK_ID}. grid_half 0. Live: {bool(summary.get('live'))}.",
        "",
        f"Hunts: {len(hunts)}.",
        " ".join(f"{name} {counts.get(name, 0)}." for name in (
            "miss",
            "gate_fail",
            "gate_pass",
            "gate_pass_far",
            "gate_pass_cluster",
        )),
        "",
        "## Accepted cluster",
        "",
    ]
    if not cluster or not cluster.get("submit"):
        lines.append("Fewer than two lengths in the cluster. No submit.")
    else:
        lines.append(
            f"Median {float(cluster['median_m']):.6e} m. "
            f"Sample std {float(cluster['sample_std_m']):.3e} m. "
            f"Standard error of the mean {float(cluster['standard_error_m']):.3e} m."
        )
        if cluster.get("spread_m") is not None:
            lines.append(
                f"Sample std of every gate-passing length: {float(cluster['spread_m']):.3e} m. "
                "That is the spread of mistakes."
            )
        kept = ", ".join(f"{float(value):.6e}" for value in cluster.get("kept_m") or [])
        lines.append(f"Kept: {kept}.")
    lines.extend(["", "## Submit", ""])
    if summary.get("submitted"):
        reply = summary.get("reply") if isinstance(summary.get("reply"), Mapping) else {}
        lines.append(
            f"Value {float(summary.get('value_m')):.6e} m. "
            f"correct {reply.get('correct')}. "
            f"reason {reply.get('reason')}. "
            f"score {reply.get('score')}. "
            f"attempts_left {reply.get('attempts_left')}. "
            f"status {reply.get('status')}."
        )
    else:
        lines.append(f"Withheld. {summary.get('withheld') or 'no submit'}.")
    lines.extend(["", "## Issues", ""])
    issues = [row for row in rows if isinstance(row, Mapping) and row.get("kind") == "issue"]
    if not issues:
        lines.append("none")
    else:
        for row in issues:
            lines.append(f"- {row.get('issue')}: {row.get('what')} Change: {row.get('change')}.")
    lines.append("")
    return "\n".join(lines)


def _open_live_session(close_sandboxes: Callable[[], int] | None) -> Any:
    from sem_hunt.backends.twin import SemTwinSession
    from sem_hunt.sandbox_gate import practice_start_block

    blocked = practice_start_block(TASK_ID)
    if blocked:
        raise PracticeBlocked(blocked)
    if close_sandboxes is None:
        close_orphan_sandboxes()
    else:
        close_sandboxes()
    return SemTwinSession.open_challenge(TASK_ID, restart=True)


def _live_hunt(
    session: Any,
    trial_dir: Path,
    index: int,
    *,
    seed: int,
    pose: bool = True,
) -> dict[str, Any]:
    """One adversity pose and one staged hunt. Does not submit and does not close."""
    from sem_hunt.adversity import apply_adversity, sample_start_adversity
    from sem_hunt.staged_hunt import (
        SROT_MEASURE_RAD,
        config_for_task,
        live_claude_vision,
        run_staged_hunt,
    )
    from sem_hunt.trace import TraceLogger

    del index
    schema = None
    getter = getattr(session, "schema", None)
    if callable(getter):
        try:
            schema = getter()
        except Exception:  # noqa: BLE001
            schema = None
    if pose:
        rng = np.random.default_rng(int(seed))
        adversity = sample_start_adversity(rng, schema=schema, mag_range=UNETCHED_MAG_RANGE)
        (trial_dir / "adversity.json").write_text(
            json.dumps(adversity.as_dict(), indent=2, default=str) + "\n",
            encoding="utf-8",
        )
        apply_adversity(session, adversity)
    else:
        (trial_dir / "adversity.json").write_text(
            json.dumps({"held_pose": True}) + "\n",
            encoding="utf-8",
        )
    logger = TraceLogger(trial_dir / "trace.jsonl", also_stdout=False)
    cfg = config_for_task(
        TASK_ID,
        profile="default",
        budget=PRACTICE_BUDGET,
        grid_half=0,
        stack_frames=1,
        out_dir=trial_dir / "staged",
        burn_to_target=False,
        srot_angles=tuple(SROT_MEASURE_RAD),
        coarse_coverage=False,
    )
    return run_staged_hunt(
        session,
        config=cfg,
        vision=live_claude_vision(),
        logger=logger,
        schema=schema,
        submit=False,
    )


def _hunt_row(
    index: int,
    trial_dir: Path,
    result: Mapping[str, Any],
    actions: int,
    time_s: float,
) -> dict[str, Any]:
    answer = result.get("answer") if isinstance(result.get("answer"), Mapping) else None
    estimate = result.get("estimate") if isinstance(result.get("estimate"), Mapping) else None
    sharp = result.get("sharp") if isinstance(result.get("sharp"), Mapping) else {}
    value = None
    if isinstance(answer, Mapping) and answer.get("value") is not None:
        value = float(answer["value"])
    error = None
    if isinstance(estimate, Mapping) and estimate.get("error_m") is not None:
        error = float(estimate["error_m"])
    gate = result.get("gate_ok")
    if gate is None:
        gate = sharp.get("gate_ok")
    reason = gate_reason_text(result)
    span = estimate.get("span_px") if isinstance(estimate, Mapping) else None
    failure = None
    if value is None:
        failure = reason or str(result.get("error") or result.get("note") or "no length")
    return {
        "kind": "hunt",
        "trial": index,
        "trial_dir": str(trial_dir),
        "value_m": value,
        "error_m": error,
        "span_px": None if not isinstance(span, (int, float)) else float(span),
        "gate_ok": None if gate is None else bool(gate),
        "gate_reasons": reason,
        "actions_used": actions,
        "server_s": float(time_s),
        "failure_mode": failure,
    }


def _write_result(trial_dir: Path, result: Mapping[str, Any], row: Mapping[str, Any]) -> None:
    payload = {
        "answer": result.get("answer"),
        "estimate": result.get("estimate"),
        "gate_ok": row.get("gate_ok"),
        "sharp": result.get("sharp"),
        "error": row.get("failure_mode"),
        "actions_used": row.get("actions_used"),
        "instrument_s_used": result.get("instrument_s_used"),
        "outcome": row.get("outcome"),
    }
    (trial_dir / "result.json").write_text(
        json.dumps(payload, indent=2, default=str) + "\n",
        encoding="utf-8",
    )


def _write_rows(campaign_dir: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path = campaign_dir / "series.jsonl"
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), default=str) + "\n")


def _emit(campaign_dir: Path, line: str) -> None:
    print(line, flush=True)
    with (campaign_dir / "status.log").open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def _status_line(campaign_dir: Path, *, server_s: float) -> str:
    try:
        from sem_hunt.operator_status import build_status

        line = str(build_status(campaign_dir).get("line") or "open")
    except Exception:  # noqa: BLE001
        line = "open"
    return f"{line} · server {server_s:.0f} s"


def _state_blocks(session: Any) -> list[Mapping[str, Any]]:
    getter = getattr(session, "twin_state", None)
    payload: Any = None
    if callable(getter):
        try:
            payload = getter()
        except Exception:  # noqa: BLE001
            payload = None
    if not isinstance(payload, Mapping):
        return []
    blocks: list[Mapping[str, Any]] = [payload]
    for key in ("run", "timing", "readouts", "budget"):
        nested = payload.get(key)
        if isinstance(nested, Mapping):
            blocks.append(nested)
    return blocks


def _first_number(blocks: Sequence[Mapping[str, Any]], keys: Sequence[str]) -> float | None:
    for key in keys:
        for block in blocks:
            if key in block and block[key] is not None:
                try:
                    return float(block[key])
                except (TypeError, ValueError):
                    continue
    return None


def _short(exc: BaseException) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    if "SEMTWIN_KEY" in text or "ANTHROPIC" in text:
        text = exc.__class__.__name__
    one = " ".join(text.split())
    return one[:400]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sem_hunt.unetched_practice",
        description=(
            "Unattended try-hunt-patch-unetched practice repeat. "
            "One new run, then one measure Submit."
        ),
    )
    parser.add_argument("--live", action="store_true", help="Open a new practice run and submit.")
    parser.add_argument("--dry-run", action="store_true", help="Clock and median only. No twin.")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Hunt the open try. Actions and instrument time. No restart.",
    )
    parser.add_argument("--campaign-dir", type=Path, default=None)
    parser.add_argument("--master-seed", type=int, default=1)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    chosen = int(bool(args.live)) + int(bool(args.dry_run)) + int(bool(args.resume))
    if chosen != 1:
        print("Pass exactly one of --live, --dry-run, or --resume.", file=sys.stderr)
        return 2
    if (args.live or args.resume) and not TASK_ID.startswith("try-"):
        print("Refusing a scored challenge id.", file=sys.stderr)
        return 1
    campaign = args.campaign_dir
    if campaign is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        name = "unetched-practice-resume" if args.resume else "unetched-practice"
        campaign = Path("traces") / f"{name}-{stamp}"
    try:
        if args.resume:
            summary = run_practice_resume(campaign, master_seed=int(args.master_seed))
        else:
            summary = run_practice_repeat(
                campaign,
                live=bool(args.live),
                master_seed=int(args.master_seed),
            )
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1
    print(json.dumps({key: summary[key] for key in ("submitted", "withheld", "value_m", "reply", "report") if key in summary or key == "withheld"}, default=str), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
