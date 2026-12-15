"""Phase 1: live twin sandbox validation (no challenge start / submit)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from sem_hunt.trace import TraceLogger

# Default image geometry from official twin docs / semtwin Session.acquire.
_EXPECTED_H = 768
_EXPECTED_W = 1024
_STAGE_NUDGE_M = 1e-6


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-validate",
        description=(
            "Validate SEMTWIN_KEY + sandbox instrument control. "
            "Does not start practice or scored challenges."
        ),
    )
    p.add_argument(
        "--specimen",
        default=None,
        help="Optional specimen key for the sandbox session.",
    )
    p.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional specimen seed (1-999999).",
    )
    p.add_argument(
        "--trace",
        type=Path,
        default=Path("traces/phase1-sandbox.jsonl"),
        help="JSONL action trace path (default: traces/phase1-sandbox.jsonl).",
    )
    p.add_argument(
        "--save-frame",
        type=Path,
        default=None,
        help="Write combined 16-bit PNG (gitignored traces/ recommended).",
    )
    p.add_argument(
        "--frames",
        type=int,
        default=1,
        help="Full frames to acquire before combine (default 1). Use 4–8 for denoise.",
    )
    p.add_argument(
        "--combine",
        choices=("median", "mean"),
        default="median",
        help="Stack reduce: median (impulse) or mean (shot noise). Default median.",
    )
    p.add_argument(
        "--max-stack-s",
        type=float,
        default=None,
        help=(
            "Refuse stack if n*frameTime hint exceeds this many seconds "
            "(default: 5%% of scoring 600 s ≈ 30 s)."
        ),
    )
    p.add_argument(
        "--probe-challenge",
        default=None,
        metavar="ID",
        help=(
            "Read-only GET challenge metadata (specimen hint). "
            "Never starts the challenge. Example: try-hunt-particle-find"
        ),
    )
    p.add_argument(
        "--quiet",
        action="store_true",
        help="Do not echo trace lines to stdout.",
    )
    return p


def _save_png16(path: Path, image: Any) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(image).save(path)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    from sem_hunt.backends.twin import (
        SemTwinSession,
        auth_me,
        load_dotenv,
        make_client,
        ping_info,
    )

    load_dotenv()
    logger = TraceLogger(args.trace, also_stdout=not args.quiet)
    summary: dict[str, Any] = {"mode": "sandbox-validate", "ok": False}

    try:
        info = ping_info()
        logger.event("ping", {"version": info.get("version"), "ok": True})
        summary["ping"] = {"version": info.get("version")}

        me = auth_me()
        logger.event(
            "me",
            {
                "operator": me.get("operator") or me.get("name"),
                "team": me.get("team"),
                "ok": True,
            },
        )
        summary["me"] = {
            k: me.get(k)
            for k in ("operator", "name", "team", "kind", "competition")
            if k in me
        } or me

        specimen = args.specimen
        seed = args.seed
        if args.probe_challenge:
            client = make_client()
            try:
                ch = client.challenge(args.probe_challenge)
            finally:
                close = getattr(client, "close", None)
                if callable(close):
                    close()
            logger.event(
                "probe_challenge",
                {
                    "id": args.probe_challenge,
                    "title": ch.get("title"),
                    "specimen": ch.get("specimen"),
                    "started": False,
                },
            )
            summary["probe_challenge"] = {
                "id": args.probe_challenge,
                "title": ch.get("title"),
                "specimen": ch.get("specimen"),
                "brief": ch.get("brief"),
            }
            hinted = ch.get("specimen")
            # Some challenges report specimen "varies" — not a loadable sandbox key.
            if (
                specimen is None
                and isinstance(hinted, str)
                and hinted
                and hinted.lower() not in {"varies", "any", "none"}
            ):
                specimen = hinted

        session = SemTwinSession.open_sandbox(
            specimen=specimen,
            seed=seed,
        )
        assert session.mode == "sandbox"
        logger.event(
            "sandbox_open",
            {
                "mode": session.mode,
                "specimen": specimen,
                "seed": seed,
            },
        )

        try:
            schema = session.schema()
            n_controls = len(schema.get("controls", []))
            n_actions = len(schema.get("actions", []))
            logger.event(
                "schema",
                {
                    "n_controls": n_controls,
                    "n_actions": n_actions,
                },
            )
            summary["schema"] = {
                "n_controls": n_controls,
                "n_actions": n_actions,
            }

            controls = dict(session.get_controls())
            stage_x = float(controls.get("stageX", 0.0))
            new_x = stage_x + _STAGE_NUDGE_M
            session.set(stageX=new_x)
            logger.event(
                "set",
                {
                    "stageX_before": stage_x,
                    "stageX_after": new_x,
                },
                actions_used=session.actions_used,
            )

            from sem_hunt.budget import SCORED_BUDGET
            from sem_hunt.imaging import (
                DEFAULT_STACK_BUDGET_FRACTION,
                acquire_stack,
                noise_reduction_ratio,
            )

            n_frames = max(1, int(args.frames))
            max_stack_s = args.max_stack_s
            if max_stack_s is None:
                max_stack_s = SCORED_BUDGET.time_s * DEFAULT_STACK_BUDGET_FRACTION

            # Preflight with a conservative hint; measured frameTime comes from the stack.
            ft_hint = 1.0
            stack = acquire_stack(
                session,
                n_frames,
                method=args.combine,  # type: ignore[arg-type]
                frame_time_hint_s=ft_hint,
                max_instrument_s=max_stack_s,
            )
            image = stack.combined
            readouts = stack.readouts
            h, w = int(image.shape[0]), int(image.shape[1])
            snr_proxy = (
                noise_reduction_ratio(stack.frames) if n_frames > 1 else 1.0
            )
            logger.event(
                "acquire_stack",
                {
                    "n_frames": n_frames,
                    "combine": args.combine,
                    "shape": [h, w],
                    "dtype": str(image.dtype),
                    "hfw": readouts.get("hfw"),
                    "pixel": readouts.get("pixel"),
                    "frameTime": stack.frame_time_s,
                    "estimated_instrument_s": stack.estimated_instrument_s,
                    "snr_proxy": snr_proxy,
                    "scored_budget_s": SCORED_BUDGET.time_s,
                },
                time_s_used=session.time_s_used,
            )
            if (h, w) != (_EXPECTED_H, _EXPECTED_W):
                raise RuntimeError(
                    f"unexpected image shape {(h, w)}; "
                    f"expected ({_EXPECTED_H}, {_EXPECTED_W})"
                )
            summary["acquire"] = {
                "n_frames": n_frames,
                "combine": args.combine,
                "shape": [h, w],
                "dtype": str(image.dtype),
                "hfw": readouts.get("hfw"),
                "pixel": readouts.get("pixel"),
                "frameTime": stack.frame_time_s,
                "estimated_instrument_s": stack.estimated_instrument_s,
                "snr_proxy": snr_proxy,
            }
            if args.save_frame is not None:
                _save_png16(args.save_frame, image)
                logger.event("save_frame", {"path": str(args.save_frame)})
                summary["save_frame"] = str(args.save_frame)
                if n_frames > 1:
                    single_path = args.save_frame.with_name(
                        args.save_frame.stem + "-single" + args.save_frame.suffix
                    )
                    _save_png16(single_path, stack.frames[0].astype("uint16"))
                    summary["save_frame_single"] = str(single_path)
            summary["ok"] = True
        finally:
            session.close()
            logger.event("sandbox_close")
    except Exception as exc:  # noqa: BLE001
        logger.event("error", {"error": str(exc)})
        summary["error"] = str(exc)
        print(json.dumps(summary, indent=2, default=str), file=sys.stderr)
        print(
            "Hint: export SEMTWIN_KEY and run `uv sync --group live`. "
            "This command never starts a challenge.",
            file=sys.stderr,
        )
        return 1

    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
