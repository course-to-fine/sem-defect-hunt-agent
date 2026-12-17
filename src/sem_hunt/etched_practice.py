"""Etched locate campaign: sandbox agreement, then one practice submit.

Practice exploration stops at half the wall clock and half the actions.
The other half is one correction when the locate gate has not passed.
The clock is twin ``wall_used`` / ``time_used``. ``sim_used`` is not the cap.
Never opens scored ``hunt-*``.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from sem_hunt.budget import PRACTICE_BUDGET

TASK_ID = "try-hunt-patch-etched"
WALL_CAP_S = 1200.0
ACTION_CAP = 420
EXPLORE_WALL_S = 0.5 * WALL_CAP_S
EXPLORE_ACTIONS = int(0.5 * ACTION_CAP)
PLAN_HUNT_WALL_S = 113.0
PLAN_HUNT_ACTIONS = 35
WELL_INSIDE_M = 1.5e-6
_SEARCH_MISS = "search did not put the target class in frame"


class PracticeBlocked(RuntimeError):
    """A practice start the sandbox gate refused."""


def server_clock(session: Any) -> tuple[int, float | None]:
    """Actions and wall seconds. ``sim_used`` is never this clock."""
    blocks = _state_blocks(session)
    actions = _first_number(blocks, ("actions_used", "actionsUsed", "actions"))
    wall = _first_number(blocks, ("wall_used", "time_used"))
    if actions is None:
        actions = getattr(session, "actions_used", 0)
    return int(actions or 0), wall


def authorize_write(session: Any) -> bool:
    """False once wall is spent, and false when the only clock is ``sim_used``."""
    actions, wall = server_clock(session)
    if wall is None or float(wall) >= WALL_CAP_S:
        return False
    if int(actions) >= ACTION_CAP:
        return False
    return True


def hunt_cost(walls_s: Sequence[float], actions: Sequence[int]) -> tuple[int, float]:
    wall = PLAN_HUNT_WALL_S
    acts = PLAN_HUNT_ACTIONS
    if walls_s:
        wall = max(wall, float(np.median(np.asarray(list(walls_s), dtype=np.float64))))
    if actions:
        acts = max(acts, int(round(float(np.median(np.asarray(list(actions), dtype=np.float64))))))
    return acts, wall


def explore_allows(
    actions: int,
    wall_s: float | None,
    *,
    hunt_actions: int,
    hunt_wall_s: float,
) -> bool:
    """True when this hunt would finish inside half the wall and half the actions."""
    if wall_s is None or float(wall_s) >= WALL_CAP_S:
        return False
    if int(actions) + int(hunt_actions) > EXPLORE_ACTIONS:
        return False
    if float(wall_s) + float(hunt_wall_s) > EXPLORE_WALL_S:
        return False
    return True


def correction_allows(
    actions: int,
    wall_s: float | None,
    *,
    hunt_actions: int,
    hunt_wall_s: float,
) -> bool:
    """True when one more hunt fits under the full cap and leaves a submit write."""
    if wall_s is None or float(wall_s) >= WALL_CAP_S:
        return False
    if float(wall_s) + float(hunt_wall_s) > WALL_CAP_S:
        return False
    if int(actions) + int(hunt_actions) + 1 > ACTION_CAP:
        return False
    return True


def gate_reason_text(result: Mapping[str, Any]) -> str:
    sharp = result.get("sharp") if isinstance(result.get("sharp"), Mapping) else {}
    reasons = sharp.get("gate_reasons") if isinstance(sharp, Mapping) else None
    if not isinstance(reasons, list):
        reasons = result.get("gate_reasons")
    if not isinstance(reasons, list):
        return ""
    parts = [str(reason) for reason in reasons if str(reason).strip()]
    return "; ".join(parts)


def locate_xy(result: Mapping[str, Any]) -> tuple[float, float] | None:
    answer = result.get("answer") if isinstance(result.get("answer"), Mapping) else None
    if not isinstance(answer, Mapping):
        return None
    if "x" not in answer or "y" not in answer:
        return None
    try:
        return float(answer["x"]), float(answer["y"])
    except (TypeError, ValueError):
        return None


def gate_passed(result: Mapping[str, Any]) -> bool:
    if locate_xy(result) is None:
        return False
    sharp = result.get("sharp") if isinstance(result.get("sharp"), Mapping) else {}
    gate = result.get("gate_ok")
    if gate is None and isinstance(sharp, Mapping):
        gate = sharp.get("gate_ok")
    return gate is True


def framed_hole(result: Mapping[str, Any]) -> bool:
    """True when the hunt put the square in frame, even if the gate refused it."""
    text = gate_reason_text(result)
    if _SEARCH_MISS in text:
        return False
    estimate = result.get("estimate") if isinstance(result.get("estimate"), Mapping) else {}
    if isinstance(estimate, Mapping) and (
        estimate.get("estimator") == "etched_square" or estimate.get("framed") is True
    ):
        return True
    return locate_xy(result) is not None and _SEARCH_MISS not in text


def draws_new_pose(result: Mapping[str, Any]) -> bool:
    """A search miss draws the next cell. A framed hole stays on that stage."""
    return not framed_hole(result)


def centres_agree(
    points: Sequence[tuple[float, float]],
    *,
    limit_m: float = WELL_INSIDE_M,
) -> bool:
    """Two gate-pass centres whose separation is well inside 3 µm."""
    if len(points) < 2:
        return False
    ax, ay = points[-2]
    bx, by = points[-1]
    return math.hypot(float(ax) - float(bx), float(ay) - float(by)) <= float(limit_m)


def fresh_outcome_ok(outcome: str) -> bool:
    return outcome in ("gate_pass", "miss")


def campaign_is_go(
    same_seed: Sequence[tuple[float, float]],
    fresh_outcome: str,
) -> bool:
    return centres_agree(same_seed) and fresh_outcome_ok(fresh_outcome)


def outcome_of(result: Mapping[str, Any]) -> str:
    if gate_passed(result):
        return "gate_pass"
    text = gate_reason_text(result)
    if _SEARCH_MISS in text or (locate_xy(result) is None and not framed_hole(result)):
        return "miss"
    return "gate_fail"


class WallSession:
    """Wall clock stand-in. ``sim_used`` moves and does not authorize a write."""

    def __init__(self, *, time_used: float = 0.0, actions: int = 0, sim_used: float = 0.0) -> None:
        self.actions_used = int(actions)
        self.time_used = float(time_used)
        self.sim_used = float(sim_used)
        self.submitted: dict[str, float] | None = None
        self.closed = False

    def twin_state(self) -> dict[str, float]:
        return {
            "actions_used": float(self.actions_used),
            "sim_used": float(self.sim_used),
            "time_used": float(self.time_used),
            "wall_used": float(self.time_used),
        }

    def submit(self, **answer: float) -> dict[str, Any]:
        self.actions_used += 1
        self.submitted = {key: float(value) for key, value in answer.items()}
        return {
            "correct": True,
            "reason": None,
            "score": 0,
            "attempts_left": 2,
            "status": "open",
        }

    def close(self) -> None:
        self.closed = True


def find_sandbox_go(traces_root: Path | None = None) -> Path | None:
    root = traces_root if traces_root is not None else Path("traces")
    if not root.is_dir():
        return None
    for campaign in sorted(root.glob("etched-sandbox-*")):
        path = campaign / "go.json"
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and payload.get("go") is True and payload.get("dry_run") is not True:
            return path
    return None


def run_etched_practice(
    campaign_dir: Path,
    *,
    live: bool,
    master_seed: int = 1,
    session_factory: Callable[[], Any] | None = None,
    hunt_fn: Callable[..., dict[str, Any]] | None = None,
    traces_root: Path | None = None,
    require_go: bool = True,
) -> dict[str, Any]:
    """One practice start. Submit ``(x, y)`` once, only after the locate gate."""
    if live and require_go and session_factory is None and find_sandbox_go(traces_root) is None:
        raise PracticeBlocked(
            "Refusing to start try-hunt-patch-etched: no etched sandbox GO "
            "(two same-seed centres and one fresh seed) under traces/."
        )
    if not TASK_ID.startswith("try-"):
        raise PracticeBlocked("refusing a scored challenge id")
    campaign_dir.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    launch = {
        "campaign": "etched_practice",
        "task": TASK_ID,
        "live": bool(live),
        "restart": False,
        "clock": "wall_used",
        "explore_wall_s": EXPLORE_WALL_S,
        "explore_actions": EXPLORE_ACTIONS,
        "budget_time_s": PRACTICE_BUDGET.time_s,
        "budget_actions": PRACTICE_BUDGET.actions,
        "started_utc": started,
        "master_seed": int(master_seed),
    }
    (campaign_dir / "launch.json").write_text(json.dumps(launch, indent=2) + "\n", encoding="utf-8")
    summary: dict[str, Any] = {
        "campaign_dir": str(campaign_dir),
        "live": bool(live),
        "submitted": False,
        "withheld": None,
        "reply": None,
        "answer": None,
        "explore_hunts": 0,
        "correction_hunts": 0,
    }
    rows: list[dict[str, Any]] = []
    session: Any = None
    try:
        if session_factory is not None:
            session = session_factory()
        elif live:
            session = _open_live_session()
        else:
            session = WallSession()
        draw = True
        saw_frame = False
        saw_miss = False
        correction_used = False
        walls: list[float] = []
        deltas: list[int] = []
        index = 0
        if hunt_fn is not None:
            bound = hunt_fn
        elif live:
            bound = _live_hunt
        else:
            bound = _dry_hunt
        while True:
            if not authorize_write(session):
                summary["withheld"] = "time budget spent"
                break
            actions, wall = server_clock(session)
            cost_actions, cost_wall = hunt_cost(walls, deltas)
            correction = False
            if explore_allows(actions, wall, hunt_actions=cost_actions, hunt_wall_s=cost_wall):
                pass
            elif (
                not correction_used
                and (saw_frame or saw_miss)
                and correction_allows(actions, wall, hunt_actions=cost_actions, hunt_wall_s=cost_wall)
            ):
                correction = True
                correction_used = True
            else:
                if summary["withheld"] is None and not summary["submitted"]:
                    summary["withheld"] = "explore half spent"
                break
            trial_dir = campaign_dir / f"trial-{index:03d}"
            trial_dir.mkdir(parents=True, exist_ok=True)
            before_actions, before_wall = actions, float(wall or 0.0)
            result = bound(session, trial_dir, index, pose=draw, seed=int(master_seed) + index)
            if not isinstance(result, dict):
                summary["withheld"] = "hunt returned no result"
                break
            after_actions, after_wall = server_clock(session)
            walls.append(max(0.0, float(after_wall or before_wall) - before_wall))
            deltas.append(max(0, after_actions - before_actions))
            kind = outcome_of(result)
            if correction:
                summary["correction_hunts"] = int(summary["correction_hunts"]) + 1
            else:
                summary["explore_hunts"] = int(summary["explore_hunts"]) + 1
            row = {
                "kind": "hunt",
                "trial": index,
                "outcome": kind,
                "pose": bool(draw),
                "correction": correction,
                "gate_reasons": gate_reason_text(result),
                "answer": result.get("answer"),
                "actions_used": after_actions,
                "wall_s": after_wall,
            }
            rows.append(row)
            _write_rows(campaign_dir, rows)
            _emit(campaign_dir, _status_line(row))
            if framed_hole(result):
                saw_frame = True
                draw = False
            else:
                saw_miss = True
                draw = True
            if gate_passed(result):
                if not authorize_write(session):
                    summary["withheld"] = "time budget spent"
                    break
                xy = locate_xy(result)
                assert xy is not None
                reply = session.submit(x=float(xy[0]), y=float(xy[1]))
                summary["submitted"] = True
                summary["withheld"] = None
                summary["answer"] = {"x": xy[0], "y": xy[1]}
                summary["reply"] = dict(reply) if isinstance(reply, Mapping) else {"result": reply}
                break
            index += 1
            if correction:
                summary["withheld"] = "correction did not pass the locate gate"
                break
        if summary["withheld"] is None and not summary["submitted"]:
            summary["withheld"] = "locate gate did not pass"
    finally:
        actions, wall = server_clock(session) if session is not None else (0, None)
        summary["server_actions"] = actions
        summary["server_s"] = wall
        report = _render_practice(summary, rows)
        (campaign_dir / "campaign_report.md").write_text(report, encoding="utf-8")
        summary["report"] = str(campaign_dir / "campaign_report.md")
    return summary


def run_sandbox_campaign(
    campaign_dir: Path,
    *,
    live: bool,
    same_seed: int,
    fresh_seed: int,
    max_same: int = 6,
    session_factory: Callable[[], Any] | None = None,
    hunt_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Propose-only. Two agreeing centres on one seed, then one fresh seed."""
    campaign_dir.mkdir(parents=True, exist_ok=True)
    centres: list[tuple[float, float]] = []
    rows: list[dict[str, Any]] = []
    fresh_outcome = "miss"
    session: Any = None
    try:
        if session_factory is not None:
            session = session_factory()
        elif live:
            from sem_hunt.backends.twin import SemTwinSession
            from sem_hunt.task_profile import specimen_for
            from sem_hunt.unetched_series import close_orphan_sandboxes

            close_orphan_sandboxes()
            session = SemTwinSession.open_sandbox(specimen=specimen_for(TASK_ID), seed=int(same_seed))
        else:
            session = WallSession()
        if hunt_fn is None and not live:
            raise PracticeBlocked("sandbox dry-run needs hunt_fn")
        bound = hunt_fn if hunt_fn is not None else _live_hunt
        index = 0
        while index < int(max_same) and not centres_agree(centres):
            trial_dir = campaign_dir / f"trial-{index:03d}-seed{int(same_seed)}"
            trial_dir.mkdir(parents=True, exist_ok=True)
            result = bound(session, trial_dir, index, pose=True, seed=int(same_seed))
            kind = outcome_of(result)
            xy = locate_xy(result) if kind == "gate_pass" else None
            if xy is not None:
                centres.append(xy)
            rows.append({"seed": int(same_seed), "outcome": kind, "answer": result.get("answer")})
            index += 1
        fresh_dir = campaign_dir / f"trial-fresh-seed{int(fresh_seed)}"
        fresh_dir.mkdir(parents=True, exist_ok=True)
        if live and session_factory is None:
            session.close()
            from sem_hunt.backends.twin import SemTwinSession
            from sem_hunt.task_profile import specimen_for

            session = SemTwinSession.open_sandbox(specimen=specimen_for(TASK_ID), seed=int(fresh_seed))
        fresh = bound(session, fresh_dir, index, pose=True, seed=int(fresh_seed))
        fresh_outcome = outcome_of(fresh)
        rows.append({"seed": int(fresh_seed), "outcome": fresh_outcome, "answer": fresh.get("answer"), "fresh": True})
    finally:
        if session is not None and live:
            closer = getattr(session, "close", None)
            if callable(closer):
                closer()
    go = campaign_is_go(centres, fresh_outcome)
    payload = {
        "go": go,
        "dry_run": not live,
        "task": TASK_ID,
        "same_seed": int(same_seed),
        "n_centres": len(centres),
        "fresh_seed": int(fresh_seed),
        "fresh_outcome": fresh_outcome,
        "well_inside_m": WELL_INSIDE_M,
    }
    (campaign_dir / "go.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (campaign_dir / "campaign_report.md").write_text(_render_sandbox(payload, rows), encoding="utf-8")
    payload["campaign_dir"] = str(campaign_dir)
    payload["report"] = str(campaign_dir / "campaign_report.md")
    return payload


def _dry_hunt(session: WallSession, trial_dir: Path, index: int, *, pose: bool, seed: int) -> dict[str, Any]:
    del trial_dir, pose, seed
    session.actions_used += PLAN_HUNT_ACTIONS
    session.time_used += PLAN_HUNT_WALL_S
    session.sim_used += 50.0
    return {
        "answer": {"x": 1.0e-4, "y": -2.0e-4},
        "estimate": {"estimator": "etched_square", "framed": True, "error_m": 7.0e-8, "extent_px": 80.0},
        "sharp": {"gate_ok": True, "gate_reasons": []},
    }


def _live_hunt(session: Any, trial_dir: Path, index: int, *, pose: bool, seed: int) -> dict[str, Any]:
    from sem_hunt.adversity import apply_adversity, sample_start_adversity
    from sem_hunt.staged_hunt import config_for_task, live_claude_vision, run_staged_hunt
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
        adversity = sample_start_adversity(rng, schema=schema)
        apply_adversity(session, adversity)
        (trial_dir / "adversity.json").write_text(
            json.dumps(adversity.as_dict(), indent=2, default=str) + "\n",
            encoding="utf-8",
        )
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
        grid_half=1,
        stack_frames=1,
        out_dir=trial_dir / "staged",
        burn_to_target=False,
        coarse_coverage=False,
        manual_focus=False,
    )
    return run_staged_hunt(
        session,
        config=cfg,
        vision=live_claude_vision(),
        logger=logger,
        schema=schema,
        submit=False,
    )


def _open_live_session() -> Any:
    from sem_hunt.backends.twin import SemTwinSession
    from sem_hunt.unetched_series import close_orphan_sandboxes

    close_orphan_sandboxes()
    return SemTwinSession.open_challenge(TASK_ID, restart=False)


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


def _write_rows(campaign_dir: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path = campaign_dir / "series.jsonl"
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), default=str) + "\n")


def _emit(campaign_dir: Path, line: str) -> None:
    print(line, flush=True)
    with (campaign_dir / "status.log").open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def _status_line(row: Mapping[str, Any]) -> str:
    reason = str(row.get("gate_reasons") or "").strip()
    outcome = str(row.get("outcome") or "")
    wall = row.get("wall_s")
    wall_s = "na" if wall is None else f"{float(wall):.0f}"
    text = (
        f"{outcome} · trial {row.get('trial')} · "
        f"actions {row.get('actions_used')}/{ACTION_CAP} · wall {wall_s} s"
    )
    if reason and outcome != "gate_pass":
        text = f"{text} · {reason}"
    return text


def _render_practice(summary: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> str:
    counts = {"miss": 0, "gate_fail": 0, "gate_pass": 0}
    for row in rows:
        name = str(row.get("outcome") or "")
        if name in counts:
            counts[name] += 1
    lines = [
        "# Etched practice",
        "",
        f"Task: {TASK_ID}. Clock: wall. Explore cap: ${EXPLORE_WALL_S:.0f}\\,\\mathrm{{s}}$ and {EXPLORE_ACTIONS} actions.",
        "",
        f"Miss {counts['miss']}. Gate fail {counts['gate_fail']}. Gate pass {counts['gate_pass']}.",
        "",
    ]
    if summary.get("submitted"):
        answer = summary.get("answer") or {}
        lines.append(
            f"Submitted $x={answer.get('x')}$, $y={answer.get('y')}$. Practice score stays 0."
        )
    else:
        lines.append(f"Withheld. {summary.get('withheld') or 'no submit'}.")
    lines.append("")
    return "\n".join(lines)


def _render_sandbox(payload: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> str:
    lines = [
        "# Etched sandbox",
        "",
        "Propose only. Nothing was submitted. Scored `hunt-patch-etched` was not opened.",
        "",
        f"GO: {payload.get('go')}. Same seed {payload.get('same_seed')}: {payload.get('n_centres')} gate-pass centres.",
        f"Fresh seed {payload.get('fresh_seed')}: {payload.get('fresh_outcome')}.",
        "",
        "A pass is not a twin grade. Centres from different seeds are not pooled.",
        "",
    ]
    for row in rows:
        lines.append(f"- seed {row.get('seed')}: {row.get('outcome')}")
    lines.append("")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sem_hunt.etched_practice",
        description=(
            "try-hunt-patch-etched. Sandbox proposes only. "
            "Practice submits one (x, y) after the locate gate, "
            "with half the wall and half the actions held for one correction."
        ),
    )
    parser.add_argument("--sandbox", action="store_true", help="Propose-only sandbox campaign.")
    parser.add_argument("--practice", action="store_true", help="One practice start. No restart.")
    parser.add_argument("--live", action="store_true", help="Use the twin. Omit for the dry clock.")
    parser.add_argument("--campaign-dir", type=Path, default=None)
    parser.add_argument("--master-seed", type=int, default=1)
    parser.add_argument("--same-seed", type=int, default=1)
    parser.add_argument("--fresh-seed", type=int, default=2)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if int(bool(args.sandbox)) + int(bool(args.practice)) != 1:
        print("Pass exactly one of --sandbox or --practice.", file=sys.stderr)
        return 2
    if not TASK_ID.startswith("try-"):
        print("Refusing a scored challenge id.", file=sys.stderr)
        return 1
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    campaign = args.campaign_dir
    try:
        if args.sandbox:
            if campaign is None:
                campaign = Path("traces") / f"etched-sandbox-{stamp}"
            summary = run_sandbox_campaign(
                campaign,
                live=bool(args.live),
                same_seed=int(args.same_seed),
                fresh_seed=int(args.fresh_seed),
            )
        else:
            if campaign is None:
                campaign = Path("traces") / f"etched-practice-{stamp}"
            summary = run_etched_practice(
                campaign,
                live=bool(args.live),
                master_seed=int(args.master_seed),
            )
    except PracticeBlocked as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception:
        traceback.print_exc()
        return 1
    print(json.dumps({k: summary.get(k) for k in ("go", "submitted", "withheld", "answer", "report")}, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
