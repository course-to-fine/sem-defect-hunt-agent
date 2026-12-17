"""Sandbox adversity campaign: challenge-like starts without Client.start / submit.

Default rehearsal target is ``try-hunt-gap-particle`` (specimen ``soimems``,
practice budget, locate ``(x, y)``). Default engine is vision-led staged hunt.
``--engine vision`` is frame-by-frame Claude locate (``VisionHuntPolicy``);
dry-run uses the planted mock instead of the Messages API.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from sem_hunt.adversity import apply_adversity, sample_start_adversity
from sem_hunt.agent import run_scripted_hunt
from sem_hunt.budget import PRACTICE_BUDGET, Budget
from sem_hunt.budget_estimate import estimate_vision_hunt, format_estimate_report, reconcile
from sem_hunt.focus import NullFocus
from sem_hunt.imaging import save_png16
from sem_hunt.operator_log import OperatorLog, OperatorStop
from sem_hunt.policy import VisionHuntPolicy
from sem_hunt.staged_hunt import (
    live_claude_vision,
    mock_planted_vision,
    run_staged_hunt,
)
from sem_hunt.report import (
    write_adversity_campaign_report,
    write_adversity_trial_report,
)
from sem_hunt.tasks import get_task
from sem_hunt.trace import TraceLogger
from sem_hunt.vision_detect import load_challenge_briefing

# Challenge index specimen for electrode-gap (practice + scored).
TASK_SPECIMEN: Mapping[str, str] = {
    "try-hunt-particle-find": "mems",
    "try-hunt-gap-particle": "soimems",
    "try-hunt-pad-crack": "soimems",
    "try-hunt-track-crack": "asic",
    "try-hunt-track-short": "asic",
    "try-hunt-patch-etched": "metalens",
    "try-hunt-patch-unetched": "metalens",
    "try-hunt-cone-angle": "metalens",
}

DEFAULT_TASK = "try-hunt-gap-particle"
DEFAULT_ENGINE = "staged-vision"
_TWIN_SEED_MIN = 1
_TWIN_SEED_MAX = 999_999


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def resolve_specimen(task_id: str, override: str | None) -> str:
    if override:
        return override
    try:
        from sem_hunt.task_profile import specimen_for

        return specimen_for(task_id)
    except KeyError:
        if task_id in TASK_SPECIMEN:
            return TASK_SPECIMEN[task_id]
        return "soimems"


def draw_twin_seed(rng: np.random.Generator) -> int:
    return int(rng.integers(_TWIN_SEED_MIN, _TWIN_SEED_MAX + 1))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-sandbox-adversity",
        description=(
            "Sandbox adversity rehearsal for try-hunt-gap-particle "
            "(default). No Client.start; no submit."
        ),
    )
    p.add_argument(
        "--task",
        default=DEFAULT_TASK,
        help=f"Practice task id (default: {DEFAULT_TASK}).",
    )
    p.add_argument(
        "--specimen",
        default=None,
        help="Override specimen (default: from task map, gap-particle → soimems).",
    )
    p.add_argument(
        "--engine",
        choices=("staged-vision", "vision"),
        default=DEFAULT_ENGINE,
        help=(
            "Hunt engine (default: staged-vision). "
            "vision = VisionHuntPolicy (live Claude; dry-run mock projection)."
        ),
    )
    p.add_argument(
        "--trials",
        type=int,
        default=1,
        help="Number of sandbox trials (default: 1).",
    )
    p.add_argument(
        "--master-seed",
        type=int,
        default=1,
        help="RNG seed for twin seeds + adversity draws (default: 1).",
    )
    p.add_argument(
        "--seed",
        type=int,
        nargs="+",
        default=None,
        help="Explicit twin seed(s); length must match --trials when set.",
    )
    p.add_argument(
        "--max-proposals",
        type=int,
        default=1,
        help="Proposed answers per trial before stop (vision engine; default: 1).",
    )
    p.add_argument(
        "--profile",
        choices=("default", "deep"),
        default="default",
        help="staged-vision profile (deep = manual focus + wide survey; submit still off).",
    )
    p.add_argument(
        "--grid-half",
        type=int,
        default=None,
        help="Coarse grid half-width (staged-vision; default 2 for deep, else 1).",
    )
    p.add_argument(
        "--stack-frames",
        type=int,
        default=2,
        help="Median stack frames per vision site (default: 2).",
    )
    p.add_argument(
        "--model",
        default="claude-sonnet-5-5",
        help="Anthropic model id for live vision engines.",
    )
    p.add_argument(
        "--out-root",
        type=Path,
        default=Path("traces"),
        help="Parent directory for trial artifacts (default: traces/).",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Use FakeSEM; staged-vision uses mock planted projection (not Claude).",
    )
    p.add_argument(
        "--estimate-only",
        action="store_true",
        help="Print staged-vision budget estimate and exit.",
    )
    p.add_argument(
        "--quiet",
        action="store_true",
        help="Do not echo JSONL to stdout.",
    )
    p.add_argument(
        "--operator",
        action="store_true",
        help=(
            "Operator in the loop on a sandbox trial: plain-language log, "
            "confirm before and after every vision call. No Client.start, no submit. "
            "Staged-vision only."
        ),
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Proceed even if a trial out dir already has result.json.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    from sem_hunt.trace import configure_stdio_line_buffering

    configure_stdio_line_buffering()
    args = build_parser().parse_args(argv)
    from sem_hunt.backends.twin import load_dotenv

    load_dotenv()

    grid_half = args.grid_half
    if grid_half is None:
        # Deep: $5\times5$ coverage; other profiles stay lean $3\times3$.
        grid_half = 2 if str(args.profile) == "deep" else 1

    if args.estimate_only:
        est = estimate_vision_hunt(
            grid_half=grid_half,
            stack_frames=args.stack_frames,
        )
        print(format_estimate_report(est, title="staged vision hunt estimate"))
        print(json.dumps(est.as_dict(), indent=2, default=str))
        return 0

    if args.trials < 1:
        print("--trials must be >= 1", file=sys.stderr)
        return 1
    if not (1 <= args.max_proposals <= PRACTICE_BUDGET.attempts):
        print(
            f"--max-proposals must be in 1..{PRACTICE_BUDGET.attempts}",
            file=sys.stderr,
        )
        return 1
    if args.seed is not None and len(args.seed) != args.trials:
        print("--seed count must equal --trials", file=sys.stderr)
        return 1
    if args.operator and args.engine != "staged-vision":
        print("--operator is staged-vision only.", file=sys.stderr)
        return 1

    task = get_task(args.task)
    if not args.task.startswith("try-"):
        print("Refusing scored challenge id; use try-hunt-* only.", file=sys.stderr)
        return 1
    specimen = resolve_specimen(args.task, args.specimen)
    budget = PRACTICE_BUDGET
    master = np.random.default_rng(args.master_seed)
    stamp = _utc_stamp()
    started_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    campaign_dir = args.out_root / f"adversity-{task.practice_id}-{stamp}"
    campaign_dir.mkdir(parents=True, exist_ok=True)

    budget_estimate = estimate_vision_hunt(
        grid_half=grid_half,
        stack_frames=args.stack_frames,
    ).as_dict()

    launch = {
        "campaign": "sandbox_adversity",
        "task": task.practice_id,
        "specimen": specimen,
        "engine": args.engine,
        "profile": args.profile,
        "model": args.model,
        "trials": args.trials,
        "grid_half": grid_half,
        "stack_frames": args.stack_frames,
        "master_seed": args.master_seed,
        "max_proposals": args.max_proposals,
        "dry_run": args.dry_run,
        "started_utc": started_utc,
        "created_utc": stamp,
        "budget_estimate": budget_estimate,
    }
    (campaign_dir / "launch.json").write_text(
        json.dumps(launch, indent=2, default=str) + "\n",
        encoding="utf-8",
    )

    trials_out: list[dict[str, Any]] = []
    for i in range(args.trials):
        twin_seed = (
            int(args.seed[i]) if args.seed is not None else draw_twin_seed(master)
        )
        trial_dir = campaign_dir / f"trial-{i:03d}-seed{twin_seed}"
        if (trial_dir / "result.json").is_file() and not args.force:
            print(f"skip existing {trial_dir}", file=sys.stderr)
            trials_out.append(
                {
                    "trial": i,
                    "seed": twin_seed,
                    "out": str(trial_dir),
                    "skipped": True,
                }
            )
            continue
        try:
            result = run_trial(
                task_id=task.practice_id,
                specimen=specimen,
                twin_seed=twin_seed,
                master_rng=master,
                budget=budget,
                max_proposals=args.max_proposals,
                trial_dir=trial_dir,
                dry_run=args.dry_run,
                quiet=args.quiet,
                engine=args.engine,
                grid_half=grid_half,
                stack_frames=args.stack_frames,
                model=args.model,
                budget_estimate=budget_estimate,
                profile=args.profile,
                operator_enabled=bool(args.operator),
            )
            trials_out.append(result)
        except Exception as exc:  # noqa: BLE001 — continue campaign
            err = {
                "trial": i,
                "seed": twin_seed,
                "out": str(trial_dir),
                "ok": False,
                "error": str(exc),
            }
            trials_out.append(err)
            trial_dir.mkdir(parents=True, exist_ok=True)
            (trial_dir / "result.json").write_text(
                json.dumps(err, indent=2, default=str) + "\n",
                encoding="utf-8",
            )
            print(f"trial {i} failed: {exc}", file=sys.stderr)

    rollup = {
        "campaign": "sandbox_adversity",
        "engine": args.engine,
        "task": task.practice_id,
        "specimen": specimen,
        "master_seed": args.master_seed,
        "budget": {
            "time_s": budget.time_s,
            "actions": budget.actions,
            "attempts": budget.attempts,
        },
        "budget_estimate": budget_estimate,
        "tolerance_m": task.max_error,
        "answer_fields": list(task.answer_fields),
        "max_proposals": args.max_proposals,
        "dry_run": args.dry_run,
        "created_utc": stamp,
        "trials": trials_out,
    }
    rollup_path = campaign_dir / "campaign.json"
    rollup_path.write_text(
        json.dumps(rollup, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    campaign_report = None
    try:
        campaign_report = str(write_adversity_campaign_report(campaign_dir))
    except Exception as exc:  # noqa: BLE001
        print(f"campaign_report skipped: {exc}", file=sys.stderr)
    print(
        json.dumps(
            {
                "rollup": str(rollup_path),
                "campaign_report": campaign_report,
                "trials": len(trials_out),
            },
            indent=2,
        )
    )
    failed = sum(1 for t in trials_out if t.get("ok") is False and not t.get("skipped"))
    return 1 if failed else 0


def run_trial(
    *,
    task_id: str,
    specimen: str,
    twin_seed: int,
    master_rng: np.random.Generator,
    budget: Budget,
    max_proposals: int,
    trial_dir: Path,
    dry_run: bool,
    quiet: bool,
    engine: str = DEFAULT_ENGINE,
    grid_half: int = 1,
    stack_frames: int = 2,
    model: str = "claude-sonnet-5-5",
    budget_estimate: Mapping[str, Any] | None = None,
    profile: str = "default",
    operator: OperatorLog | None = None,
    operator_enabled: bool = False,
    mag_choices: tuple[int, ...] | None = None,
    mag_range: tuple[float, float] | None = None,
    srot_angles: tuple[float, ...] = (),
    coarse_coverage: bool | None = None,
) -> dict[str, Any]:
    trial_dir.mkdir(parents=True, exist_ok=True)
    if operator_enabled and operator is None:
        operator = OperatorLog(trial_dir / "operator.log", model=model)
    logger = TraceLogger(trial_dir / "trace.jsonl", also_stdout=not quiet)

    session: Any
    schema: Mapping[str, Any] | None = None
    planted_xy: tuple[float, float] | None = None
    if dry_run:
        from sem_hunt.backends.fake import FakeSEMSession

        session = FakeSEMSession(task=task_id, seed=twin_seed)
        planted_xy = (float(session.truth.x or 0.0), float(session.truth.y or 0.0))
    else:
        from sem_hunt.backends.twin import SemTwinSession

        session = SemTwinSession.open_sandbox(specimen=specimen, seed=twin_seed)
        try:
            schema = session.schema()
        except Exception:  # noqa: BLE001
            schema = None

    adversity = sample_start_adversity(
        master_rng,
        schema=schema,
        mag_choices=mag_choices,
        mag_range=mag_range,
    )
    (trial_dir / "adversity.json").write_text(
        json.dumps(adversity.as_dict(), indent=2, default=str) + "\n",
        encoding="utf-8",
    )

    est = budget_estimate or estimate_vision_hunt(
        grid_half=grid_half, stack_frames=stack_frames
    ).as_dict()

    t0 = time.perf_counter()
    result: dict[str, Any] | None = None
    logger.event(
        "sandbox_open",
        {
            "mode": "sandbox" if not dry_run else "fake",
            "specimen": specimen,
            "seed": twin_seed,
            "task": task_id,
            "engine": engine,
        },
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )

    try:
        apply_adversity(session, adversity)
        logger.event(
            "adversity_applied",
            adversity.as_dict(),
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        pose = _snapshot_pose(session)
        (trial_dir / "initial_pose.json").write_text(
            json.dumps(pose, indent=2, default=str) + "\n",
            encoding="utf-8",
        )

        attach_trace = getattr(session, "attach_trace", None)
        if callable(attach_trace):
            attach_trace(logger)
        image, readouts = session.acquire()
        save_png16(trial_dir / "start_frame.png", image)
        logger.event(
            "start_frame",
            {"shape": list(getattr(image, "shape", [])), "readout_keys": sorted(readouts)},
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )

        try:
            if operator is not None:
                operator.arm("adversity", "start_frame.png")
                getter = getattr(session, "get_controls", None)
                controls = dict(getter()) if callable(getter) else {}
                operator.log_acquire(
                    np.asarray(image),
                    dict(readouts),
                    controls,
                    trial_dir / "start_frame.png",
                )
            if engine == "staged-vision":
                hunt = _run_staged(
                    session,
                    task_id=task_id,
                    budget=budget,
                    trial_dir=trial_dir,
                    logger=logger,
                    dry_run=dry_run,
                    planted_xy=planted_xy,
                    grid_half=grid_half,
                    stack_frames=stack_frames,
                    model=model,
                    schema=schema,
                    profile=profile,
                    operator=operator,
                    srot_angles=srot_angles,
                    coarse_coverage=coarse_coverage,
                )
            else:
                if dry_run:
                    vision = mock_planted_vision(planted_xy or (12e-6, -35e-6))
                else:
                    vision = live_claude_vision(model=model)
                hunt = _run_vision(
                    session,
                    vision=vision,
                    task_id=task_id,
                    budget=budget,
                    logger=logger,
                    max_proposals=max_proposals,
                )
        except OperatorStop:
            if operator is not None:
                operator.write(
                    "stop",
                    operator.phase,
                    "operator-refused submit was not called",
                )
            hunt = {"ok": False, "error": "operator-refused", "answer": None}

        if hunt.get("error") == "operator-refused":
            end_pose = {}
        else:
            try:
                end_image, end_readouts = session.acquire()
                save_png16(trial_dir / "end_frame.png", end_image)
                end_pose = dict(end_readouts)
            except Exception as exc:  # noqa: BLE001
                end_pose = {"error": str(exc)}

        wall_s = time.perf_counter() - t0
        delta = reconcile(
            est,
            actual_actions=session.actions_used,
            actual_instrument_s=session.time_s_used,
        ).as_dict()
        sharp = hunt.get("sharp") if isinstance(hunt.get("sharp"), dict) else {}
        result = {
            "trial_dir": str(trial_dir),
            "task": task_id,
            "specimen": specimen,
            "seed": twin_seed,
            "engine": engine,
            "ok": bool(hunt.get("ok", True)) and hunt.get("answer") is not None,
            "proposed": True,
            "answer": hunt.get("answer"),
            "proposals": hunt.get("proposals", [hunt.get("answer")] if hunt.get("answer") else []),
            "note": hunt.get("note") or hunt.get("error"),
            "error": hunt.get("error"),
            "gate_ok": sharp.get("gate_ok"),
            "sharp": sharp,
            "stage_limits": hunt.get("stage_limits"),
            "actions_used": session.actions_used,
            "instrument_s_used": session.time_s_used,
            "wall_s": wall_s,
            "budget": {
                "time_s": budget.time_s,
                "actions": budget.actions,
                "attempts": budget.attempts,
            },
            "budget_estimate": est,
            "budget_delta": delta,
            "stages": hunt.get("stages"),
            "estimate": hunt.get("estimate"),
            "budget_split": hunt.get("budget_split"),
            "vision_usage": hunt.get("vision_usage"),
            "conversions": hunt.get("conversions"),
            "prompt_version": hunt.get("prompt_version"),
            "adversity": adversity.as_dict(),
            "initial_pose": pose,
            "end_readouts": end_pose,
            "dry_run": dry_run,
        }
        (trial_dir / "result.json").write_text(
            json.dumps(result, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
        try:
            report_path = write_adversity_trial_report(trial_dir)
            result["report"] = str(report_path)
            (trial_dir / "result.json").write_text(
                json.dumps(result, indent=2, default=str) + "\n",
                encoding="utf-8",
            )
        except Exception as exc:  # noqa: BLE001
            result["report_error"] = str(exc)
        logger.event(
            "trial_done",
            {
                "answer": result.get("answer"),
                "actions_used": result["actions_used"],
                "instrument_s_used": result["instrument_s_used"],
                "engine": engine,
            },
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        return result
    finally:
        session.close()
        if isinstance(result, dict):
            result["session_closed"] = True
            (trial_dir / "result.json").write_text(
                json.dumps(result, indent=2, default=str) + "\n",
                encoding="utf-8",
            )


def _run_vision(
    session: Any,
    *,
    vision: Any,
    task_id: str,
    budget: Budget,
    logger: TraceLogger,
    max_proposals: int,
) -> dict[str, Any]:
    def _make_policy() -> VisionHuntPolicy:
        return VisionHuntPolicy(vision, logger=logger, task_id=task_id)

    return dict(
        run_scripted_hunt(
            session,
            focus=NullFocus(logger=logger),
            policy=_make_policy(),
            logger=logger,
            budget=budget,
            submit=False,
            max_proposals=max_proposals,
            policy_factory=_make_policy,
        )
    )


def _run_staged(
    session: Any,
    *,
    task_id: str,
    budget: Budget,
    trial_dir: Path,
    logger: TraceLogger,
    dry_run: bool,
    planted_xy: tuple[float, float] | None,
    grid_half: int,
    stack_frames: int,
    model: str,
    schema: Mapping[str, Any] | None,
    profile: str = "default",
    operator: OperatorLog | None = None,
    srot_angles: tuple[float, ...] = (),
    coarse_coverage: bool | None = None,
) -> dict[str, Any]:
    from sem_hunt.budget_governor import make_governor
    from sem_hunt.staged_hunt import config_for_task

    briefing = ""
    try:
        briefing = load_challenge_briefing(task_id)
    except Exception:  # noqa: BLE001
        briefing = ""

    if dry_run:
        if planted_xy is None:
            planted_xy = (12e-6, -35e-6)
        # Adversity parks stage far away; FakeSEM mock vision only sees the
        # plant when the coarse grid covers it. Re-centre near the plant for
        # offline geometry/metering tests (not a live twin claim).
        session.set(stageX=float(planted_xy[0]), stageY=float(planted_xy[1]))
        vision = mock_planted_vision(planted_xy, operator=operator)
    else:
        vision = live_claude_vision(model=model, operator=operator)

    cfg = config_for_task(
        task_id,
        profile=profile,
        budget=budget,
        grid_half=grid_half if profile != "deep" or not dry_run else min(grid_half, 1),
        stack_frames=stack_frames,
        model=model,
        briefing=briefing,
        out_dir=trial_dir / "staged",
        governor=make_governor(use_phase2_prior=False) if profile == "deep" else None,
        burn_to_target=False,
        operator=operator,
        srot_angles=tuple(srot_angles),
        coarse_coverage=coarse_coverage,
    )
    return run_staged_hunt(
        session,
        config=cfg,
        vision=vision,
        logger=logger,
        schema=schema,
        submit=False,
    )


def _snapshot_pose(session: Any) -> dict[str, Any]:
    getter = getattr(session, "get_controls", None)
    if callable(getter):
        try:
            return dict(getter())
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}
    controls = getattr(session, "_controls", None)
    if isinstance(controls, dict):
        return dict(controls)
    return {}


if __name__ == "__main__":
    raise SystemExit(main())
