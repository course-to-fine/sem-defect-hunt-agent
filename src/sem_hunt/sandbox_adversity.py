"""Sandbox adversity campaign: challenge-like starts without Client.start / submit.

Default rehearsal target is ``try-hunt-gap-particle`` (specimen ``soimems``,
practice budget, locate ``(x, y)``). Applies randomized start adversity, runs
BlobHunt with ``NullFocus`` (autos off), and records proposed answers only.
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
from sem_hunt.focus import NullFocus
from sem_hunt.imaging import save_png16
from sem_hunt.policy import BlobHuntPolicy
from sem_hunt.tasks import get_task
from sem_hunt.trace import TraceLogger

# Challenge index specimen for electrode-gap (practice + scored).
TASK_SPECIMEN: Mapping[str, str] = {
    "try-hunt-gap-particle": "soimems",
    "try-hunt-pad-crack": "soimems",
    "try-hunt-track-crack": "asic",
    "try-hunt-track-short": "asic",
    "try-hunt-patch-etched": "metalens",
    "try-hunt-patch-unetched": "metalens",
    "try-hunt-cone-angle": "metalens",
}

DEFAULT_TASK = "try-hunt-gap-particle"
_TWIN_SEED_MIN = 1
_TWIN_SEED_MAX = 999_999


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def resolve_specimen(task_id: str, override: str | None) -> str:
    if override:
        return override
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
        help="Proposed answers per trial before stop (default: 1; max 3).",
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
        help="Use FakeSEM (planted blob); no SEMTWIN_KEY.",
    )
    p.add_argument(
        "--quiet",
        action="store_true",
        help="Do not echo JSONL to stdout.",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Proceed even if a trial out dir already has result.json.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from sem_hunt.backends.twin import load_dotenv

    load_dotenv()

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

    task = get_task(args.task)
    if not args.task.startswith("try-"):
        print("Refusing scored challenge id; use try-hunt-* only.", file=sys.stderr)
        return 1
    specimen = resolve_specimen(args.task, args.specimen)
    budget = PRACTICE_BUDGET
    master = np.random.default_rng(args.master_seed)
    stamp = _utc_stamp()
    campaign_dir = args.out_root / f"adversity-{task.practice_id}-{stamp}"
    campaign_dir.mkdir(parents=True, exist_ok=True)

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
        "task": task.practice_id,
        "specimen": specimen,
        "master_seed": args.master_seed,
        "budget": {
            "time_s": budget.time_s,
            "actions": budget.actions,
            "attempts": budget.attempts,
        },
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
    print(json.dumps({"rollup": str(rollup_path), "trials": len(trials_out)}, indent=2))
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
) -> dict[str, Any]:
    trial_dir.mkdir(parents=True, exist_ok=True)
    logger = TraceLogger(trial_dir / "trace.jsonl", also_stdout=not quiet)

    session: Any
    schema: Mapping[str, Any] | None = None
    if dry_run:
        from sem_hunt.backends.fake import FakeSEMSession

        session = FakeSEMSession(task=task_id, seed=twin_seed)
    else:
        from sem_hunt.backends.twin import SemTwinSession

        session = SemTwinSession.open_sandbox(specimen=specimen, seed=twin_seed)
        try:
            schema = session.schema()
        except Exception:  # noqa: BLE001
            schema = None

    adversity = sample_start_adversity(master_rng, schema=schema)
    (trial_dir / "adversity.json").write_text(
        json.dumps(adversity.as_dict(), indent=2, default=str) + "\n",
        encoding="utf-8",
    )

    t0 = time.perf_counter()
    logger.event(
        "sandbox_open",
        {
            "mode": "sandbox" if not dry_run else "fake",
            "specimen": specimen,
            "seed": twin_seed,
            "task": task_id,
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

        # Baseline frame after adversity (before hunt).
        image, readouts = session.acquire()
        save_png16(trial_dir / "start_frame.png", image)
        logger.event(
            "start_frame",
            {"shape": list(getattr(image, "shape", [])), "readout_keys": sorted(readouts)},
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )

        def _make_policy() -> BlobHuntPolicy:
            return BlobHuntPolicy(logger=logger)

        hunt = run_scripted_hunt(
            session,
            focus=NullFocus(logger=logger),
            policy=_make_policy(),
            logger=logger,
            budget=budget,
            submit=False,
            max_proposals=max_proposals,
            policy_factory=_make_policy,
        )

        # Final FOV for operator review.
        try:
            end_image, end_readouts = session.acquire()
            save_png16(trial_dir / "end_frame.png", end_image)
            end_pose = dict(end_readouts)
        except Exception as exc:  # noqa: BLE001
            end_pose = {"error": str(exc)}

        wall_s = time.perf_counter() - t0
        result = {
            "trial_dir": str(trial_dir),
            "task": task_id,
            "specimen": specimen,
            "seed": twin_seed,
            "ok": True,
            "proposed": True,
            "answer": hunt.get("answer"),
            "proposals": hunt.get("proposals", []),
            "note": hunt.get("note"),
            "actions_used": session.actions_used,
            "instrument_s_used": session.time_s_used,
            "wall_s": wall_s,
            "budget": {
                "time_s": budget.time_s,
                "actions": budget.actions,
                "attempts": budget.attempts,
            },
            "adversity": adversity.as_dict(),
            "initial_pose": pose,
            "end_readouts": end_pose,
            "dry_run": dry_run,
        }
        (trial_dir / "result.json").write_text(
            json.dumps(result, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
        logger.event(
            "trial_done",
            {
                "answer": result.get("answer"),
                "actions_used": result["actions_used"],
                "instrument_s_used": result["instrument_s_used"],
            },
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        return result
    finally:
        session.close()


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
