"""Multi-specimen sandbox mosaic campaign with wall-clock stage timing.

Runs extent (overview + borders) then the full HV/detector preset table for
each loadable specimen. Never starts a challenge. Never calls vision / Anthropic.

Review tip: ``bse_15kv`` mosaics highlight defects well — listed first in the
campaign rollup per specimen.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sem_hunt.survey import run_survey
from sem_hunt.survey_hires import (
    _DEFAULT_MOSAIC_STEP_HFW,
    run_hires_pass,
)
from sem_hunt.survey_map import read_initial_pose
from sem_hunt.survey_mosaic_presets import DEFAULT_PRESETS, preset_by_id
from sem_hunt.trace import TraceLogger

CAMPAIGN_SPECIMENS: tuple[str, ...] = ("mems", "soimems", "asic", "metalens")


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _load_map(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"map must be a JSON object: {path}")
    return data


def _completed(map_path: Path) -> bool:
    return map_path.is_file()


def _specimen_section(results: list[dict[str, Any]], specimen: str) -> dict[str, Any]:
    """Rollup block with BSE paths first for operator review."""
    items = [r for r in results if r.get("specimen") == specimen]
    bse = [r for r in items if r.get("preset_id") == "bse_15kv"]
    rest = [r for r in items if r.get("preset_id") != "bse_15kv"]
    # Extent first, then BSE, then other mosaics.
    extent = [r for r in rest if r.get("kind") == "extent"]
    mosaics = [r for r in rest if r.get("kind") != "extent"]
    ordered = extent + bse + mosaics
    return {
        "specimen": specimen,
        "review_bse_first": [r.get("out") for r in bse if r.get("ok")],
        "runs": ordered,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-survey-campaign",
        description=(
            "Sandbox multi-specimen extent + mosaic presets with wall timing. "
            "No challenges; no vision API."
        ),
    )
    p.add_argument(
        "--out-root",
        type=Path,
        default=Path("traces"),
        help="Parent directory for survey-<specimen>-* runs (default traces/).",
    )
    p.add_argument("--seed", type=int, default=1)
    p.add_argument(
        "--specimens",
        nargs="+",
        default=list(CAMPAIGN_SPECIMENS),
        help=f"Specimen keys (default: {' '.join(CAMPAIGN_SPECIMENS)}).",
    )
    p.add_argument(
        "--only",
        nargs="+",
        default=None,
        help="Subset of mosaic preset ids (default: all four).",
    )
    p.add_argument(
        "--skip-specimen",
        nargs="+",
        default=None,
        help="Specimen keys to skip entirely.",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help=(
            "Re-run even when map.json already exists; also proceed when the "
            "preflight estimate exceeds soft caps."
        ),
    )
    p.add_argument(
        "--estimate-only",
        action="store_true",
        help="Print campaign budget estimate and exit; no twin.",
    )
    p.add_argument("--overview-mag", type=float, default=250.0)
    p.add_argument("--half-cells", type=int, default=3)
    p.add_argument("--step-m", type=float, default=2e-4)
    p.add_argument("--mosaic-step-hfw", type=float, default=_DEFAULT_MOSAIC_STEP_HFW)
    p.add_argument("--mosaic-step-m", type=float, default=None)
    p.add_argument("--autofocus-every", type=int, default=4)
    p.add_argument("--max-tiles", type=int, default=80)
    p.add_argument("--max-instrument-s", type=float, default=1800.0)
    p.add_argument(
        "--max-total-instrument-s",
        type=float,
        default=14400.0,
        help="Stop remaining work after this many twin instrument seconds.",
    )
    p.add_argument(
        "--extent-only",
        action="store_true",
        help="Stage map only. Skip the magnification-500 preset mosaics.",
    )
    p.add_argument(
        "--focus",
        action="store_true",
        help="Park focus at the stage origin before the extent grid.",
    )
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--quiet", action="store_true")
    return p


def _timing_actions(timing: Any) -> int | None:
    if isinstance(timing, dict) and timing.get("actions") is not None:
        try:
            return int(timing["actions"])
        except (TypeError, ValueError):
            return None
    return None


def _timing_instrument_s(timing: Any) -> float | None:
    if isinstance(timing, dict) and timing.get("instrument_s") is not None:
        try:
            return float(timing["instrument_s"])
        except (TypeError, ValueError):
            return None
    return None


def _attach_budget_fields(
    entry: dict[str, Any],
    *,
    estimate: Any,
    timing: Any = None,
    instrument_s: float | None = None,
    actions: int | None = None,
) -> None:
    """Stamp estimate / actual / delta onto a campaign result row."""
    from sem_hunt.budget_estimate import reconcile

    est_dict = estimate.as_dict() if hasattr(estimate, "as_dict") else dict(estimate)
    entry["budget_estimate"] = est_dict
    act_a = actions if actions is not None else _timing_actions(timing)
    act_t = (
        instrument_s
        if instrument_s is not None
        else _timing_instrument_s(timing)
    )
    actual: dict[str, Any] = {}
    if act_a is not None:
        actual["actions"] = act_a
        entry["actions"] = act_a
    if act_t is not None:
        actual["instrument_s"] = act_t
        entry.setdefault("instrument_s", act_t)
    if actual:
        entry["budget_actual"] = actual
    if act_a is not None and act_t is not None:
        entry["budget_delta"] = reconcile(
            est_dict, actual_actions=act_a, actual_instrument_s=act_t
        ).as_dict()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from sem_hunt.budget_estimate import (
        estimate_campaign,
        estimate_extent,
        estimate_mosaic,
        exceeds_operator_caps,
        format_estimate_report,
        mosaic_tile_count_from_borders,
    )

    skip = set(args.skip_specimen or [])
    specimens = [s for s in args.specimens if s not in skip]
    if args.only:
        try:
            presets = [preset_by_id(pid) for pid in args.only]
        except KeyError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
            return 1
    else:
        presets = list(DEFAULT_PRESETS)
    if args.extent_only:
        presets = []

    mosaic_frames = int(presets[0].frames) if presets else 2
    camp_est = estimate_campaign(
        specimens=specimens,
        n_presets=len(presets),
        half_cells=int(args.half_cells),
        extent_frames=1,
        mosaic_frames=mosaic_frames,
        mosaic_n_tiles=None,
        autofocus_every=int(args.autofocus_every),
        max_tiles=int(args.max_tiles),
        extra_assumptions={
            "presets": [p.id for p in presets],
            "max_total_instrument_s": float(args.max_total_instrument_s),
        },
    )
    print(
        format_estimate_report(camp_est, title="campaign preflight"),
        file=sys.stderr,
    )
    cap_warns = exceeds_operator_caps(
        camp_est,
        max_total_instrument_s=float(args.max_total_instrument_s),
        max_tiles=int(args.max_tiles),
    )
    for w in cap_warns:
        print(f"budget warn: {w}", file=sys.stderr)

    if args.estimate_only:
        print(
            json.dumps(
                {"ok": True, "budget_estimate": camp_est.as_dict()},
                indent=2,
                default=str,
            )
        )
        return 0
    if cap_warns and not args.force:
        print(
            "estimate exceeds soft caps; re-run with --force to proceed "
            "(or --estimate-only).",
            file=sys.stderr,
        )
        return 1

    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    stamp = _utc_stamp()
    rollup_path = out_root / f"survey-campaign-{stamp}.json"
    batch_log = TraceLogger(
        out_root / f"survey-campaign-{stamp}.jsonl",
        also_stdout=not args.quiet,
    )
    results: list[dict[str, Any]] = []
    total_instrument_s = 0.0
    total_actions = 0
    campaign_wall0 = time.perf_counter()
    overall_ok = True
    batch_log.event("budget_estimate", camp_est.as_dict())

    for specimen in specimens:
        if total_instrument_s >= float(args.max_total_instrument_s):
            batch_log.event(
                "campaign_budget_exhausted",
                {"total_instrument_s": total_instrument_s},
            )
            overall_ok = False
            break

        session = None
        specimen_wall0 = time.perf_counter()
        try:
            open_wall0 = time.perf_counter()
            if args.dry_run:
                from sem_hunt.backends.fake import FakeSurveySession

                session = FakeSurveySession(seed=int(args.seed))
                batch_log.event(
                    "sandbox_open",
                    {"mode": "dry-run", "specimen": specimen, "seed": args.seed},
                )
            else:
                from sem_hunt.backends.twin import SemTwinSession, load_dotenv, ping_info

                load_dotenv()
                info = ping_info()
                batch_log.event("ping", {"version": info.get("version"), "ok": True})
                session = SemTwinSession.open_sandbox(
                    specimen=specimen, seed=int(args.seed)
                )
                batch_log.event(
                    "sandbox_open",
                    {"mode": session.mode, "specimen": specimen, "seed": args.seed},
                )
            open_wall_s = time.perf_counter() - open_wall0
            initial_pose = read_initial_pose(session)

            # --- Extent ---
            extent_dir = out_root / f"survey-{specimen}-extent"
            extent_map = extent_dir / "map.json"
            extent_est = estimate_extent(
                half_cells=int(args.half_cells),
                frames=1,
                max_tiles=int(args.max_tiles),
                extra_assumptions={"specimen": specimen},
            )
            if _completed(extent_map) and not args.force:
                batch_log.event(
                    "extent_skip",
                    {"specimen": specimen, "out": str(extent_dir), "reason": "exists"},
                )
                source_map = _load_map(extent_map)
                source_map["_run_dir"] = str(extent_dir)
                skip_timing = (source_map.get("run") or {}).get("timing")
                entry = {
                    "kind": "extent",
                    "specimen": specimen,
                    "ok": True,
                    "skipped": True,
                    "out": str(extent_dir),
                    "timing": skip_timing,
                }
                _attach_budget_fields(entry, estimate=extent_est, timing=skip_timing)
                results.append(entry)
            else:
                extent_dir.mkdir(parents=True, exist_ok=True)
                t_inst0 = float(session.time_s_used)
                t_act0 = int(getattr(session, "actions_used", 0) or 0)
                t_wall0 = time.perf_counter()
                survey = run_survey(
                    session,
                    extent_dir,
                    specimen=specimen,
                    seed=int(args.seed),
                    max_tiles=int(args.max_tiles),
                    max_instrument_s=float(args.max_instrument_s),
                    overview_mag=float(args.overview_mag),
                    half_cells=int(args.half_cells),
                    step_m=float(args.step_m) if args.step_m else None,
                    frames=1,
                    overview_only=True,
                    focus_first=bool(args.focus),
                    budget_estimate=extent_est.as_dict(),
                    logger=TraceLogger(
                        extent_dir / "survey.jsonl",
                        also_stdout=not args.quiet,
                    ),
                )
                # Stamp open wall into run timing if present.
                if survey.run and isinstance(survey.run.get("timing"), dict):
                    survey.run["timing"]["sandbox_open_wall_s"] = round(open_wall_s, 6)
                    if not survey.run.get("initial_pose"):
                        survey.run["initial_pose"] = initial_pose
                    survey.write_json(extent_map)
                dt_inst = float(session.time_s_used) - t_inst0
                dt_act = int(getattr(session, "actions_used", 0) or 0) - t_act0
                total_instrument_s += max(0.0, dt_inst)
                total_actions += max(0, dt_act)
                timing = (survey.run or {}).get("timing")
                entry = {
                    "kind": "extent",
                    "specimen": specimen,
                    "ok": True,
                    "out": str(extent_dir),
                    "n_tiles": len(survey.tiles),
                    "instrument_s": dt_inst,
                    "actions": dt_act,
                    "wall_s": time.perf_counter() - t_wall0,
                    "borders": survey.borders.as_dict() if survey.borders else None,
                    "sample": (survey.run or {}).get("sample"),
                    "timing": timing,
                    "report": str(extent_dir / "report.md"),
                }
                _attach_budget_fields(
                    entry,
                    estimate=extent_est,
                    timing=timing,
                    instrument_s=dt_inst,
                    actions=dt_act,
                )
                if survey.run is not None and entry.get("budget_delta"):
                    survey.run["budget_delta"] = entry["budget_delta"]
                    survey.write_json(extent_map)
                results.append(entry)
                batch_log.event("extent_done", entry)
                source_map = survey.as_dict()
                source_map["_run_dir"] = str(extent_dir)

            # Mosaic tile count from measured borders when available.
            mosaic_n_tiles: int | None = None
            borders = source_map.get("borders")
            if borders and presets:
                try:
                    mosaic_n_tiles = mosaic_tile_count_from_borders(
                        borders,
                        mag=float(presets[0].mag),
                        step_hfw=float(args.mosaic_step_hfw),
                        step_m=args.mosaic_step_m,
                    )
                except (TypeError, ValueError, KeyError):
                    mosaic_n_tiles = None

            # --- Mosaic presets ---
            for preset in presets:
                if total_instrument_s >= float(args.max_total_instrument_s):
                    batch_log.event(
                        "campaign_budget_exhausted",
                        {"total_instrument_s": total_instrument_s, "at": preset.id},
                    )
                    overall_ok = False
                    break

                out_dir = out_root / f"survey-{specimen}-mosaic-{preset.id}"
                mosaic_est = estimate_mosaic(
                    n_tiles=mosaic_n_tiles,
                    frames=int(preset.frames),
                    autofocus_every=int(args.autofocus_every),
                    max_tiles=int(args.max_tiles),
                    extra_assumptions={
                        "specimen": specimen,
                        "preset_id": preset.id,
                        "mag": float(preset.mag),
                    },
                )
                if _completed(out_dir / "map.json") and not args.force:
                    batch_log.event(
                        "preset_skip",
                        {
                            "specimen": specimen,
                            "id": preset.id,
                            "out": str(out_dir),
                            "reason": "exists",
                        },
                    )
                    skip_map = _load_map(out_dir / "map.json")
                    skip_timing = (skip_map.get("run") or {}).get("timing")
                    entry = {
                        "kind": "mosaic",
                        "specimen": specimen,
                        "preset_id": preset.id,
                        "ok": True,
                        "skipped": True,
                        "out": str(out_dir),
                        "timing": skip_timing,
                    }
                    _attach_budget_fields(
                        entry, estimate=mosaic_est, timing=skip_timing
                    )
                    results.append(entry)
                    continue

                out_dir.mkdir(parents=True, exist_ok=True)
                for name in ("overview.png",):
                    src_f = extent_dir / name
                    dst_f = out_dir / name
                    if src_f.is_file() and not dst_f.is_file():
                        dst_f.write_bytes(src_f.read_bytes())

                t_inst0 = float(session.time_s_used)
                t_act0 = int(getattr(session, "actions_used", 0) or 0)
                t_wall0 = time.perf_counter()
                batch_log.event(
                    "preset_start",
                    {
                        "specimen": specimen,
                        "id": preset.id,
                        "hv": preset.hv,
                        "detector": preset.detector,
                        "out": str(out_dir),
                        "budget_estimate": mosaic_est.as_dict(),
                    },
                )
                try:
                    survey = run_hires_pass(
                        session,
                        out_dir,
                        source_map=source_map,
                        specimen=specimen,
                        seed=int(args.seed),
                        hires_mag=float(preset.mag),
                        frames=int(preset.frames),
                        combine="median",
                        dwell_s=float(preset.dwell_s),
                        mosaic=True,
                        mosaic_step_hfw=float(args.mosaic_step_hfw),
                        mosaic_step_m=args.mosaic_step_m,
                        autofocus_every=int(args.autofocus_every),
                        hv=float(preset.hv),
                        detector=str(preset.detector),
                        max_tiles=int(args.max_tiles),
                        max_instrument_s=float(args.max_instrument_s),
                        preset_id=preset.id,
                        initial_pose=initial_pose,
                        budget_estimate=mosaic_est.as_dict(),
                        logger=TraceLogger(
                            out_dir / "survey.jsonl",
                            also_stdout=not args.quiet,
                        ),
                    )
                    dt_inst = float(session.time_s_used) - t_inst0
                    dt_act = int(getattr(session, "actions_used", 0) or 0) - t_act0
                    total_instrument_s += max(0.0, dt_inst)
                    total_actions += max(0, dt_act)
                    timing = (survey.run or {}).get("timing")
                    entry = {
                        "kind": "mosaic",
                        "specimen": specimen,
                        "preset_id": preset.id,
                        "ok": True,
                        "out": str(out_dir),
                        "n_tiles": len(survey.tiles),
                        "n_hires": sum(1 for t in survey.tiles if t.phase == "hires"),
                        "instrument_s": dt_inst,
                        "actions": dt_act,
                        "wall_s": time.perf_counter() - t_wall0,
                        "hv": preset.hv,
                        "detector": preset.detector,
                        "dwell_s": preset.dwell_s,
                        "mag": preset.mag,
                        "sample": (survey.run or {}).get("sample"),
                        "timing": timing,
                        "report": str(out_dir / "report.md"),
                    }
                    _attach_budget_fields(
                        entry,
                        estimate=mosaic_est,
                        timing=timing,
                        instrument_s=dt_inst,
                        actions=dt_act,
                    )
                    if survey.run is not None and entry.get("budget_delta"):
                        survey.run["budget_delta"] = entry["budget_delta"]
                        survey.write_json(out_dir / "map.json")
                    results.append(entry)
                    batch_log.event("preset_done", entry)
                except Exception as exc:  # noqa: BLE001
                    overall_ok = False
                    entry = {
                        "kind": "mosaic",
                        "specimen": specimen,
                        "preset_id": preset.id,
                        "ok": False,
                        "out": str(out_dir),
                        "error": str(exc),
                        "budget_estimate": mosaic_est.as_dict(),
                    }
                    results.append(entry)
                    batch_log.event("preset_error", entry)
                    continue

            batch_log.event(
                "specimen_done",
                {
                    "specimen": specimen,
                    "wall_s": time.perf_counter() - specimen_wall0,
                },
            )
        except Exception as exc:  # noqa: BLE001
            overall_ok = False
            batch_log.event(
                "specimen_error",
                {"specimen": specimen, "error": str(exc)},
            )
            results.append(
                {
                    "kind": "specimen",
                    "specimen": specimen,
                    "ok": False,
                    "error": str(exc),
                }
            )
        finally:
            if session is not None:
                try:
                    t_close = time.perf_counter()
                    session.close()
                    batch_log.event(
                        "sandbox_close",
                        {
                            "specimen": specimen,
                            "close_wall_s": time.perf_counter() - t_close,
                        },
                    )
                except Exception:  # noqa: BLE001
                    pass

    by_specimen = [_specimen_section(results, s) for s in specimens]
    from sem_hunt.budget_estimate import reconcile as _reconcile_camp

    camp_actual = {
        "actions": total_actions,
        "instrument_s": total_instrument_s,
    }
    summary: dict[str, Any] = {
        "ok": overall_ok and all(r.get("ok", False) for r in results if "ok" in r),
        "dry_run": bool(args.dry_run),
        "seed": int(args.seed),
        "specimens": specimens,
        "presets": [p.id for p in presets],
        "total_instrument_s": total_instrument_s,
        "total_actions": total_actions,
        "total_wall_s": time.perf_counter() - campaign_wall0,
        "budget_estimate": camp_est.as_dict(),
        "budget_actual": camp_actual,
        "budget_delta": _reconcile_camp(
            camp_est,
            actual_actions=total_actions,
            actual_instrument_s=total_instrument_s,
        ).as_dict(),
        "review_note": (
            "Prefer bse_15kv mosaics for defect highlighting; "
            "see review_bse_first under each specimen."
        ),
        "by_specimen": by_specimen,
        "results": results,
        "rollup": str(rollup_path),
    }
    rollup_path.write_text(
        json.dumps(summary, indent=2, default=str), encoding="utf-8"
    )
    batch_log.event("campaign_done", {"ok": summary["ok"], "rollup": str(rollup_path)})
    print(json.dumps(summary, indent=2, default=str))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
