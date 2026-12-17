"""Practice-challenge entrypoint: dry-run Fake SEM (default) or live SemTwin session."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sem_hunt.agent import run_scripted_hunt
from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.focus import AutoFocusStub
from sem_hunt.policy import ScriptedCoarseFine, VisionHuntPolicy
from sem_hunt.budget_governor import make_governor
from sem_hunt.sandbox_gate import practice_start_block
from sem_hunt.operator_log import OperatorLog
from sem_hunt.staged_hunt import (
    DEFAULT_MODEL,
    StagedHuntConfig,
    config_for_task,
    live_claude_vision,
    mock_planted_vision,
    run_staged_hunt,
)
from sem_hunt.tasks import DEFAULT_PRACTICE_TASK, get_task
from sem_hunt.trace import TraceLogger

# Shared planted particle for FakeSEM dry-run grading.
_PLANT_XY = (12e-6, -35e-6)

_ENGINES = ("staged-vision", "vision")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-practice",
        description=(
            "Run a practice challenge (Fake SEM dry-run by default, or live twin)."
        ),
    )
    p.add_argument(
        "--task",
        default=DEFAULT_PRACTICE_TASK,
        help=f"Practice challenge id (default: {DEFAULT_PRACTICE_TASK})",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Use FakeSEM (no SEMTWIN_KEY). Implied unless --live.",
    )
    p.add_argument(
        "--live",
        action="store_true",
        help="Connect with SEMTWIN_KEY via semtwin (uv sync --group live).",
    )
    p.add_argument(
        "--engine",
        choices=_ENGINES,
        default="staged-vision",
        help=(
            "Hunt engine: staged-vision (recover→Claude locate→submit; default) "
            "or vision (AutoFocus + VisionHuntPolicy; Claude locate each frame, "
            "mock projection on dry-run)."
        ),
    )
    p.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Anthropic model for live vision engines (default: {DEFAULT_MODEL}).",
    )
    p.add_argument(
        "--ping",
        action="store_true",
        help="GET /v1/info only (no key) and exit.",
    )
    p.add_argument(
        "--planted",
        action="store_true",
        help="Use planted-coord ScriptedCoarseFine (dry-run --engine vision only).",
    )
    p.add_argument(
        "--trace",
        type=Path,
        default=None,
        help="Write JSONL action trace to this path (default: traces/practice.jsonl).",
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Optional directory for staged-vision coarse/refine PNGs + raw JSON.",
    )
    p.add_argument(
        "--coarse-mag",
        type=float,
        default=None,
        help="Override staged-vision coarse magnification (default engine preset).",
    )
    p.add_argument(
        "--refine-mag",
        type=float,
        default=None,
        help="Override staged-vision refine magnification.",
    )
    p.add_argument(
        "--grid-half",
        type=int,
        default=None,
        help="Override staged-vision coarse grid half-width (1 → 3×3).",
    )
    p.add_argument(
        "--profile",
        choices=("default", "deep"),
        default="default",
        help=(
            "staged-vision profile: default or deep (wide survey, manual focus, "
            "sharpness gate). The measure loop stops when the estimate is inside tolerance."
        ),
    )
    p.add_argument(
        "--operator",
        action="store_true",
        help=(
            "Operator in the loop: plain-language log, confirm before and after "
            "every vision call, and never submit. Refuses --restart."
        ),
    )
    p.add_argument(
        "--restart",
        action="store_true",
        help=(
            "Practice only: POST restart for a new sample before start "
            "(fresh 1200s/420/3). Do not use on scored hunt-*."
        ),
    )
    p.add_argument(
        "--no-burn",
        action="store_true",
        help="Ignored. The measure loop does not spend actions after the estimate.",
    )
    p.add_argument(
        "--quiet",
        action="store_true",
        help="Do not echo trace lines to stdout.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    from sem_hunt.trace import configure_stdio_line_buffering

    configure_stdio_line_buffering()
    args = build_parser().parse_args(argv)

    from sem_hunt.backends.twin import load_dotenv

    load_dotenv()

    if args.ping:
        from sem_hunt.backends.twin import ping_info

        try:
            info = ping_info()
        except Exception as exc:  # noqa: BLE001
            print(f"ping failed: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(info, indent=2, default=str))
        return 0

    get_task(args.task)
    if args.live and not args.task.startswith("try-"):
        print(
            "Refusing scored challenge id during practice entrypoint; "
            "use try-hunt-* practice IDs only.",
            file=sys.stderr,
        )
        return 1
    if args.live:
        blocked = practice_start_block(args.task)
        if blocked:
            print(blocked, file=sys.stderr)
            return 1

    if args.planted and args.engine != "vision":
        print(
            "--planted applies only with --engine vision (dry-run).",
            file=sys.stderr,
        )
        return 1
    if args.operator and args.engine != "staged-vision":
        print("--operator is staged-vision only.", file=sys.stderr)
        return 1
    if args.operator and args.restart:
        print(
            "--operator refuses --restart. Resume the open session.",
            file=sys.stderr,
        )
        return 1

    trace_path = args.trace or Path("traces/practice.jsonl")
    logger = TraceLogger(trace_path, also_stdout=not args.quiet)

    staged_kw = {
        "coarse_mag": args.coarse_mag,
        "refine_mag": args.refine_mag,
        "grid_half": args.grid_half,
        "profile": args.profile,
        "burn_to_target": False if args.no_burn else None,
    }

    operator = None
    if args.operator:
        log_dir = args.out_dir or trace_path.parent
        operator = OperatorLog(log_dir / "operator.log", model=args.model)

    if args.live:
        return _run_live(
            args.task,
            logger,
            engine=args.engine,
            model=args.model,
            out_dir=args.out_dir,
            restart=bool(args.restart),
            operator=operator,
            **staged_kw,
        )

    return _run_dry(
        args.task,
        logger,
        engine=args.engine,
        planted=args.planted,
        out_dir=args.out_dir,
        operator=operator,
        **staged_kw,
    )


def _briefing_for_task(task_id: str) -> str:
    """Best-effort load of challenge briefing markdown (empty if missing)."""
    root = Path(__file__).resolve().parents[2]
    path = root / "docs" / "campaigns" / "challenges" / f"{task_id}.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")[:4000]
    return ""


def _staged_config(
    task_id: str,
    *,
    out_dir: Path | None,
    model: str = DEFAULT_MODEL,
    coarse_mag: float | None = None,
    refine_mag: float | None = None,
    grid_half: int | None = None,
    profile: str = "default",
    use_phase2_prior: bool = True,
    twin_state: dict | None = None,
    burn_to_target: bool | None = None,
    operator: OperatorLog | None = None,
) -> StagedHuntConfig:
    cfg = config_for_task(
        task_id,
        profile=profile,
        briefing=_briefing_for_task(task_id),
        out_dir=out_dir,
        model=model,
        operator=operator,
        governor=(
            make_governor(
                use_phase2_prior=use_phase2_prior,
                twin_state=twin_state,
            )
            if profile == "deep"
            else None
        ),
    )
    if coarse_mag is not None:
        cfg.coarse_mag = float(coarse_mag)
    if refine_mag is not None:
        cfg.refine_mag = float(refine_mag)
    if grid_half is not None:
        cfg.grid_half = int(grid_half)
    # The measurement loop never burns. The flag is accepted so old CLIs still parse.
    cfg.burn_to_target = False
    del burn_to_target
    return cfg


def _run_dry(
    task_id: str,
    logger: TraceLogger,
    *,
    engine: str,
    planted: bool,
    out_dir: Path | None,
    coarse_mag: float | None = None,
    refine_mag: float | None = None,
    grid_half: int | None = None,
    profile: str = "default",
    burn_to_target: bool | None = None,
    operator: OperatorLog | None = None,
) -> int:
    session = FakeSEMSession(task_id, particle_xy=_PLANT_XY)
    result: dict = {}
    try:
        if engine == "staged-vision":
            # Mild adversity so recover path is exercised offline.
            session.set(tilt=0.2, rot=0.3, srot=-0.1, focus=0.010, wd=0.0112)
            session.set(stageX=_PLANT_XY[0], stageY=_PLANT_XY[1])
            # Dry-run: no phase-2 prior; shrink deep grid for FakeSEM action budget.
            dry_grid = grid_half
            if profile == "deep" and dry_grid is None:
                dry_grid = 1
            result = run_staged_hunt(
                session,
                config=_staged_config(
                    task_id,
                    out_dir=out_dir,
                    coarse_mag=coarse_mag,
                    refine_mag=refine_mag,
                    grid_half=dry_grid,
                    profile=profile,
                    use_phase2_prior=False,
                    burn_to_target=burn_to_target,
                    operator=operator,
                ),
                vision=mock_planted_vision(_PLANT_XY, operator=operator),
                logger=logger,
                submit=operator is None,
            )
            if operator is not None:
                if result.get("error") == "operator-refused":
                    print(
                        json.dumps(
                            {"mode": "dry-run", "engine": engine, "result": result},
                            indent=2,
                            default=str,
                        )
                    )
                    return 3
                print(
                    json.dumps(
                        {"mode": "dry-run", "engine": engine, "result": result},
                        indent=2,
                        default=str,
                    )
                )
                return 0 if result.get("error") is None else 1
            ok = bool(result.get("ok")) and (
                bool(result.get("submitted")) or result.get("error") is not None
            )
            # Deep may refuse submit on gate; still success if ok path completed.
            if profile == "deep":
                ok = bool(result.get("ok")) or result.get("answer") is not None
        else:
            focus = AutoFocusStub(logger=logger)
            if planted:
                policy = ScriptedCoarseFine(target_xy=_PLANT_XY, logger=logger)
            else:
                policy = VisionHuntPolicy(
                    mock_planted_vision(_PLANT_XY),
                    logger=logger,
                    task_id=task_id,
                )
            result = run_scripted_hunt(
                session, focus=focus, policy=policy, logger=logger
            )
            ok = bool(result.get("ok"))
    finally:
        session.close()
    print(json.dumps({"mode": "dry-run", "engine": engine, "result": result}, indent=2, default=str))
    return 0 if ok else 2


def _run_live(
    task_id: str,
    logger: TraceLogger,
    *,
    engine: str,
    model: str,
    out_dir: Path | None,
    coarse_mag: float | None = None,
    refine_mag: float | None = None,
    grid_half: int | None = None,
    profile: str = "default",
    restart: bool = False,
    burn_to_target: bool | None = None,
    operator: OperatorLog | None = None,
) -> int:
    from sem_hunt.backends.twin import SemTwinSession

    try:
        # Fresh restart already consumed via CLI earlier may leave an open
        # session; start() resumes it. Only POST restart when asked.
        session = SemTwinSession.open_challenge(task_id, restart=restart)
    except (ImportError, RuntimeError) as exc:
        print(f"live connect failed: {exc}", file=sys.stderr)
        print(
            "Hint: export SEMTWIN_KEY and run `uv sync --group live`. "
            "Use --dry-run without a key.",
            file=sys.stderr,
        )
        return 1

    result: dict = {}
    try:
        if engine == "staged-vision":
            schema = None
            twin_state = None
            try:
                schema = session.schema()
            except Exception:  # noqa: BLE001
                schema = None
            try:
                twin_state = session.twin_state()
            except Exception:  # noqa: BLE001
                twin_state = None
            # Fresh restart → no phase-2 prior; resumed exhausted-run path used prior.
            use_prior = not restart
            result = run_staged_hunt(
                session,
                config=_staged_config(
                    task_id,
                    out_dir=out_dir,
                    model=model,
                    coarse_mag=coarse_mag,
                    refine_mag=refine_mag,
                    grid_half=grid_half,
                    profile=profile,
                    use_phase2_prior=use_prior,
                    twin_state=dict(twin_state) if twin_state else None,
                    burn_to_target=burn_to_target,
                    operator=operator,
                ),
                vision=live_claude_vision(model=model, operator=operator),
                logger=logger,
                schema=schema,
                submit=operator is None,
            )
        else:
            focus = AutoFocusStub(logger=logger)
            policy = VisionHuntPolicy(
                live_claude_vision(model=model),
                logger=logger,
                task_id=task_id,
            )
            result = run_scripted_hunt(
                session, focus=focus, policy=policy, logger=logger
            )
    except RuntimeError as exc:
        # Twin refusal after retries (TwinError) or an unreadable stage. The
        # challenge session stays open on the twin; nothing was submitted here.
        run_error = f"{type(exc).__name__}: {exc}"
        logger.event("run_error", {"error": run_error, "submitted": False})
        print(f"live run stopped: {run_error}", file=sys.stderr)
        print(
            "No answer was submitted by this step. The challenge session is "
            "still open; rerun without --restart to resume it.",
            file=sys.stderr,
        )
        result = {"ok": False, "submitted": False, "error": run_error}
    finally:
        try:
            session.close()
        except Exception as exc:  # noqa: BLE001
            print(f"session close warning: {exc}", file=sys.stderr)
    print(
        json.dumps(
            {"mode": "live", "engine": engine, "result": dict(result)},
            indent=2,
            default=str,
        )
    )
    submit_result = result.get("submit_result") if isinstance(result, dict) else None
    if operator is not None and result.get("error") == "operator-refused":
        return 3
    if operator is not None and not result.get("submitted"):
        return 0 if result.get("error") is None else 1
    if isinstance(submit_result, dict) and submit_result.get("correct") is True:
        return 0
    if result.get("submitted"):
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
