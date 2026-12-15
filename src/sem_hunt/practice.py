"""Practice-challenge entrypoint: dry-run Fake SEM (default) or live SemTwin session."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sem_hunt.agent import run_scripted_hunt
from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.focus import AutoFocusStub
from sem_hunt.policy import BlobHuntPolicy, ScriptedCoarseFine
from sem_hunt.tasks import DEFAULT_PRACTICE_TASK, get_task
from sem_hunt.trace import TraceLogger

# Shared planted particle for FakeSEM dry-run grading.
_PLANT_XY = (12e-6, -35e-6)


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
        "--ping",
        action="store_true",
        help="GET /v1/info only (no key) and exit.",
    )
    p.add_argument(
        "--planted",
        action="store_true",
        help="Use planted-coord ScriptedCoarseFine (dry-run only; default is BlobHunt).",
    )
    p.add_argument(
        "--trace",
        type=Path,
        default=None,
        help="Write JSONL action trace to this path (default: traces/practice.jsonl).",
    )
    p.add_argument(
        "--quiet",
        action="store_true",
        help="Do not echo trace lines to stdout.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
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

    trace_path = args.trace or Path("traces/practice.jsonl")
    logger = TraceLogger(trace_path, also_stdout=not args.quiet)

    if args.live:
        return _run_live(args.task, logger)

    return _run_dry(args.task, logger, planted=args.planted)


def _run_dry(task_id: str, logger: TraceLogger, *, planted: bool) -> int:
    session = FakeSEMSession(task_id, particle_xy=_PLANT_XY)
    focus = AutoFocusStub(logger=logger)
    if planted:
        policy = ScriptedCoarseFine(target_xy=_PLANT_XY, logger=logger)
    else:
        policy = BlobHuntPolicy(logger=logger)
    try:
        result = run_scripted_hunt(
            session, focus=focus, policy=policy, logger=logger
        )
    finally:
        session.close()
    print(json.dumps({"mode": "dry-run", "result": result}, indent=2, default=str))
    return 0 if result.get("ok") else 2


def _run_live(task_id: str, logger: TraceLogger) -> int:
    from sem_hunt.backends.twin import SemTwinSession

    try:
        session = SemTwinSession.open_challenge(task_id)
    except (ImportError, RuntimeError) as exc:
        print(f"live connect failed: {exc}", file=sys.stderr)
        print(
            "Hint: export SEMTWIN_KEY and run `uv sync --group live`. "
            "Use --dry-run without a key.",
            file=sys.stderr,
        )
        return 1

    focus = AutoFocusStub(logger=logger)
    policy = BlobHuntPolicy(logger=logger)
    try:
        result = run_scripted_hunt(
            session, focus=focus, policy=policy, logger=logger
        )
    finally:
        session.close()
    print(json.dumps({"mode": "live", "result": dict(result)}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
