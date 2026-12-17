"""Sandbox sample survey: mosaic, borders, die pitch, anomaly candidates.

Never starts a challenge or submits an answer. Artifacts go under traces/.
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

from sem_hunt.imaging import acquire_stack, save_png16
from sem_hunt.survey_map import (
    DEFAULT_FULL_LADDER_HOTSPOTS,
    DEFAULT_LADDER_HV,
    DEFAULT_LADDER_MAGS,
    DEFAULT_SURVEY_DETECTOR,
    DEFAULT_SURVEY_HV,
    Candidate,
    SurveyMap,
    TileRecord,
    build_overview_montage,
    build_run_metadata,
    estimate_borders,
    estimate_die_pitch,
    ladder_shot_key,
    lattice_centres,
    parse_ladder_hv,
    parse_ladder_mags,
    plan_grid,
    plan_ladder_shots,
    read_initial_pose,
    score_tile_anomalies,
    select_pitch_tile,
    tile_filename,
    tile_texture,
)
from sem_hunt.trace import TraceLogger

# Survey SNR / mag defaults (DC-002 ladder; sandbox only).
_OVERVIEW_MAG = 150.0
_PITCH_MAG = 400.0
# Prefer readable live frames over FakeSEM-speed surveys (Phase 1 mems ~1 µs).
_SURVEY_DWELL_S = 1.0e-6
_FINE_DWELL_S = 5.0e-6
_DEFAULT_MAX_TILES = 80
_DEFAULT_MAX_INSTRUMENT_S = 600.0
_DEFAULT_HALF_CELLS = 3
_DEFAULT_STEP_HFW = 0.75


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-survey",
        description=(
            "Sandbox sample survey: tile the specimen, record frames, "
            "estimate borders / die pitch / anomaly candidates. "
            "Does not start practice or scored challenges."
        ),
    )
    p.add_argument(
        "--specimen",
        default="asic",
        help="Sandbox specimen key (default: asic).",
    )
    p.add_argument(
        "--seed",
        type=int,
        default=1,
        help="Specimen seed 1–999999 (default: 1).",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Artifact directory (default: traces/survey-<specimen>-<seed>-<utc>).",
    )
    p.add_argument(
        "--max-tiles",
        type=int,
        default=_DEFAULT_MAX_TILES,
        help=f"Hard cap on acquired tiles (default {_DEFAULT_MAX_TILES}).",
    )
    p.add_argument(
        "--max-instrument-s",
        type=float,
        default=_DEFAULT_MAX_INSTRUMENT_S,
        help=f"Stop acquiring after this many instrument seconds "
        f"(default {_DEFAULT_MAX_INSTRUMENT_S}).",
    )
    p.add_argument(
        "--overview-mag",
        type=float,
        default=_OVERVIEW_MAG,
        help=f"Magnification for overview mosaic (default {_OVERVIEW_MAG:g}). "
        "Lower → wider FOV; higher → denser extent sampling within ±0.6 mm.",
    )
    p.add_argument(
        "--half-cells",
        type=int,
        default=_DEFAULT_HALF_CELLS,
        help=f"Overview grid half-extent in HFW steps (default {_DEFAULT_HALF_CELLS}).",
    )
    p.add_argument(
        "--step-hfw",
        type=float,
        default=_DEFAULT_STEP_HFW,
        help=f"Grid step as fraction of HFW (default {_DEFAULT_STEP_HFW}). "
        "Ignored when --step-m is set.",
    )
    p.add_argument(
        "--step-m",
        type=float,
        default=None,
        help="Absolute overview grid step in metres (e.g. 1.5e-4). "
        "Preferred for ±stage-limit extent scans.",
    )
    p.add_argument(
        "--overview-only",
        action="store_true",
        help="Skip pitch/ladder phases; only mosaic + border estimate (extent scan).",
    )
    p.add_argument(
        "--frames",
        type=int,
        default=1,
        help="Frames per tile before combine (default 1; use 2–4 on candidate ROIs).",
    )
    p.add_argument(
        "--combine",
        choices=("median", "mean"),
        default="median",
        help="Stack reduce method (default median).",
    )
    p.add_argument(
        "--candidate-frames",
        type=int,
        default=1,
        help="Frames for ladder / candidate acquires (default 1).",
    )
    p.add_argument(
        "--ladder-mags",
        default=",".join(str(int(m)) for m in DEFAULT_LADDER_MAGS),
        help="Comma-separated mags for hotspot ladder (default 150,400,800,1600).",
    )
    p.add_argument(
        "--ladder-hv",
        default="15000:etd,5000:etd,15000:bse",
        help="Comma-separated hv:detector pairs for full ladder "
        "(default 15000:etd,5000:etd,15000:bse).",
    )
    p.add_argument(
        "--full-ladder-hotspots",
        type=int,
        default=DEFAULT_FULL_LADDER_HOTSPOTS,
        help=f"Top-N hotspots get full HV ladder "
        f"(default {DEFAULT_FULL_LADDER_HOTSPOTS}); others mag-only @ 15 kV ETD.",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Use FakeSurveySession offline (no twin / no SEMTWIN_KEY).",
    )
    p.add_argument(
        "--estimate-only",
        action="store_true",
        help="Print budget estimate (actions / instrument_s) and exit; no twin.",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Proceed even when the preflight estimate exceeds soft caps.",
    )
    p.add_argument(
        "--quiet",
        action="store_true",
        help="Do not echo trace lines to stdout.",
    )
    return p


def _default_out(specimen: str, seed: int) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path("traces") / f"survey-{specimen}-{seed}-{stamp}"


def _set_beam(
    session: Any,
    *,
    mag: float,
    hv: float = DEFAULT_SURVEY_HV,
    detector: str = DEFAULT_SURVEY_DETECTOR,
    fine: bool = False,
) -> None:
    """Best-effort mag / HV / detector / dwell; FakeSEM accepts detector as str."""
    dwell = _FINE_DWELL_S if fine else _SURVEY_DWELL_S
    controls: dict[str, Any] = {
        "mag": float(mag),
        "hv": float(hv),
        "dwell": float(dwell),
        "detector": str(detector).lower(),
    }
    try:
        session.set(**controls)
    except TypeError:
        session.set(mag=float(mag), hv=float(hv), dwell=float(dwell))
        set_det = getattr(session, "set_detector", None)
        if callable(set_det):
            set_det(str(detector).lower())


def _budget_ok(session: Any, max_instrument_s: float) -> bool:
    return float(session.time_s_used) < float(max_instrument_s)


def _acquire_tile(
    session: Any,
    *,
    n_frames: int,
    combine: str,
    max_instrument_s: float,
) -> tuple[np.ndarray, Mapping[str, float | str], float]:
    remaining = max(0.1, max_instrument_s - float(session.time_s_used))
    if n_frames <= 1:
        image, readouts = session.acquire()
        ft = float(readouts.get("frameTime", 0.1) or 0.1)
        return np.asarray(image), readouts, ft
    stack = acquire_stack(
        session,
        n_frames,
        method=combine,  # type: ignore[arg-type]
        frame_time_hint_s=1.0,
        max_instrument_s=remaining,
    )
    return stack.combined, stack.readouts, stack.frame_time_s


def _readout_hv_detector(
    readouts: Mapping[str, Any],
    session: Any,
    *,
    default_hv: float,
    default_detector: str,
) -> tuple[float, str]:
    hv = readouts.get("hv", default_hv)
    try:
        hv_f = float(hv)
    except (TypeError, ValueError):
        hv_f = float(default_hv)
    det = readouts.get("detector")
    if det is None:
        det = getattr(session, "detector", None)
    if det is None:
        det = default_detector
    return hv_f, str(det).lower()


def run_survey(
    session: Any,
    out_dir: Path,
    *,
    specimen: str | None,
    seed: int | None,
    max_tiles: int = _DEFAULT_MAX_TILES,
    max_instrument_s: float = _DEFAULT_MAX_INSTRUMENT_S,
    overview_mag: float = _OVERVIEW_MAG,
    half_cells: int = _DEFAULT_HALF_CELLS,
    step_hfw: float = _DEFAULT_STEP_HFW,
    step_m: float | None = None,
    frames: int = 1,
    combine: str = "median",
    candidate_frames: int = 1,
    ladder_mags: tuple[float, ...] = DEFAULT_LADDER_MAGS,
    ladder_hv: tuple[tuple[float, str], ...] = DEFAULT_LADDER_HV,
    full_ladder_hotspots: int = DEFAULT_FULL_LADDER_HOTSPOTS,
    overview_only: bool = False,
    focus_first: bool = False,
    budget_estimate: Mapping[str, Any] | None = None,
    logger: TraceLogger | None = None,
) -> SurveyMap:
    """Execute phases A–D; write tiles + map.json + report.md under ``out_dir``."""
    out_dir = Path(out_dir)
    tiles_dir = out_dir / "tiles"
    tiles_dir.mkdir(parents=True, exist_ok=True)
    log = logger or TraceLogger(out_dir / "survey.jsonl", also_stdout=False)

    wall0 = time.perf_counter()
    t_instrument0 = float(getattr(session, "time_s_used", 0.0) or 0.0)
    a_instrument0 = int(getattr(session, "actions_used", 0) or 0)
    initial_pose = read_initial_pose(session)
    timing: dict[str, float] = {}
    stage_move_wall_s = 0.0
    acquire_wall_s = 0.0

    survey = SurveyMap(specimen=specimen, seed=seed)
    tile_index = 0
    focus_best: float | None = None
    overview_images: list[np.ndarray] = []
    overview_positions: list[tuple[float, float]] = []
    overview_tile_indices: list[int] = []
    shot_keys: set[tuple[float, float, float, float, str]] = set()

    def _attach_run(*, kind: str = "extent") -> None:
        hires_like = [t for t in survey.tiles if t.phase == "overview"]
        hfw0 = float(hires_like[0].hfw) if hires_like else 0.0
        pixel0 = float(hires_like[0].pixel) if hires_like else 0.0
        shape0 = list(hires_like[0].shape) if hires_like else None
        timing_out = {
            **{k: round(v, 6) for k, v in timing.items()},
            "stage_move_wall_s": round(stage_move_wall_s, 6),
            "acquire_wall_s": round(acquire_wall_s, 6),
            "total_wall_s": round(time.perf_counter() - wall0, 6),
            "instrument_s": round(
                float(getattr(session, "time_s_used", 0.0) or 0.0) - t_instrument0, 6
            ),
            "actions": int(getattr(session, "actions_used", 0) or 0) - a_instrument0,
        }
        survey.run = build_run_metadata(
            kind=kind,
            specimen=specimen,
            seed=seed,
            instrument={
                "hv": DEFAULT_SURVEY_HV,
                "detector": DEFAULT_SURVEY_DETECTOR,
                "dwell_s": _SURVEY_DWELL_S,
                "mag": float(overview_mag),
                "frames": int(frames),
                "combine": combine,
                "overview_only": bool(overview_only),
                "focus_first": bool(focus_first),
                "focus_m": focus_best,
            },
            initial_pose=initial_pose,
            borders=survey.borders,
            lattice=survey.lattice,
            zoom={
                "mag": float(overview_mag),
                "hfw_m": hfw0,
                "pixel_m": pixel0,
                "step_hfw": float(step_hfw),
                "step_m": step_m,
                "half_cells": int(half_cells),
                "tile_shape": shape0,
            },
            timing=timing_out,
            extra={"budget_estimate": dict(budget_estimate)}
            if budget_estimate
            else None,
        )

    def record_tile(
        image: np.ndarray,
        readouts: Mapping[str, Any],
        *,
        phase: str,
        score: float | None = None,
        labels: list[str] | None = None,
        hv: float | None = None,
        detector: str | None = None,
    ) -> TileRecord:
        nonlocal tile_index
        sx = float(readouts.get("stageX", 0.0))
        sy = float(readouts.get("stageY", 0.0))
        mag = float(readouts.get("mag", 0.0))
        hfw = float(readouts.get("hfw") or 0.0)
        pixel = float(readouts.get("pixel") or (hfw / max(image.shape[1], 1)))
        if hfw <= 0 and pixel > 0:
            hfw = pixel * image.shape[1]
        if hv is None or detector is None:
            hv_r, det_r = _readout_hv_detector(
                readouts,
                session,
                default_hv=DEFAULT_SURVEY_HV,
                default_detector=DEFAULT_SURVEY_DETECTOR,
            )
            hv = hv if hv is not None else hv_r
            detector = detector if detector is not None else det_r
        name = tile_filename(
            tile_index,
            mag=mag,
            stage_x=sx,
            stage_y=sy,
            phase=phase,
            hv=hv,
            detector=detector,
        )
        path = tiles_dir / name
        save_png16(path, image)
        tex = tile_texture(image)
        rec = TileRecord(
            index=tile_index,
            path=str(path.relative_to(out_dir)),
            stage_x=sx,
            stage_y=sy,
            mag=mag,
            hfw=hfw,
            pixel=pixel,
            shape=[int(image.shape[0]), int(image.shape[1])],
            phase=phase,
            dwell=float(readouts["dwell"]) if "dwell" in readouts else None,
            hv=float(hv) if hv is not None else None,
            detector=str(detector).lower() if detector else None,
            texture=tex,
            score=score,
            labels=list(labels or []),
        )
        survey.tiles.append(rec)
        if rec.hv is not None and rec.detector:
            shot_keys.add(
                ladder_shot_key(rec.stage_x, rec.stage_y, rec.mag, rec.hv, rec.detector)
            )
        log.event(
            "tile",
            rec.as_dict(),
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        tile_index += 1
        return rec

    # --- Phase A: overview mosaic ---
    overview_mag = float(overview_mag)
    log.event("phase", {"name": "overview", "mag": overview_mag})
    t_phase = time.perf_counter()
    _set_beam(
        session,
        mag=overview_mag,
        hv=DEFAULT_SURVEY_HV,
        detector=DEFAULT_SURVEY_DETECTOR,
        fine=False,
    )
    t_move = time.perf_counter()
    session.set(stageX=0.0, stageY=0.0, mag=overview_mag)
    stage_move_wall_s += time.perf_counter() - t_move
    if focus_first:
        from sem_hunt.manual_focus import ManualFocusConfig, ManualFocusSweep

        log.event("phase", {"name": "focus", "where": "stage_origin"})
        t_focus = time.perf_counter()
        focus_result = ManualFocusSweep(
            config=ManualFocusConfig(
                coarse_abs=0.8e-3,
                coarse_steps=7,
                fine_abs=0.15e-3,
                fine_steps=5,
                do_stig=False,
                metric="cross_grad",
                dwell_s=_SURVEY_DWELL_S,
            ),
            logger=log,
        ).run(session)
        timing["focus_wall_s"] = time.perf_counter() - t_focus
        focus_best = float(focus_result.best_focus)
        log.event(
            "focus_parked",
            {
                "focus": focus_best,
                "start_focus": float(focus_result.start_focus),
                "moved": bool(focus_result.moved),
                "best_score": float(focus_result.best_score),
                "n_steps": len(focus_result.steps),
            },
        )
    t_acq = time.perf_counter()
    probe_img, probe_ro = session.acquire()
    acquire_wall_s += time.perf_counter() - t_acq
    rec0 = record_tile(np.asarray(probe_img), probe_ro, phase="overview")
    overview_images.append(np.asarray(probe_img))
    overview_positions.append(
        (float(probe_ro.get("stageX", 0.0)), float(probe_ro.get("stageY", 0.0)))
    )
    overview_tile_indices.append(rec0.index)
    hfw = float(probe_ro.get("hfw") or 0.0)
    if hfw <= 0:
        pixel = float(probe_ro.get("pixel") or 1e-7)
        hfw = pixel * int(probe_img.shape[1])
    origin_x = float(probe_ro.get("stageX", 0.0))
    origin_y = float(probe_ro.get("stageY", 0.0))
    grid = plan_grid(
        origin_x,
        origin_y,
        hfw,
        half_extent_cells=half_cells,
        step_hfw=step_hfw,
        step_m=step_m,
    )
    log.event(
        "overview_grid",
        {
            "n_points": len(grid) + 1,  # include origin already acquired
            "half_cells": half_cells,
            "step_hfw": step_hfw,
            "step_m": step_m,
            "hfw": hfw,
            "mag": overview_mag,
        },
    )
    grid = [
        p
        for p in grid
        if abs(p[0] - origin_x) > 1e-15 or abs(p[1] - origin_y) > 1e-15
    ]

    for gx, gy in grid:
        if tile_index >= max_tiles or not _budget_ok(session, max_instrument_s):
            survey.notes.append(
                "stopped early on max-tiles or instrument budget (overview)"
            )
            break
        t_move = time.perf_counter()
        session.set(stageX=gx, stageY=gy)
        stage_move_wall_s += time.perf_counter() - t_move
        t_acq = time.perf_counter()
        image, readouts, _ft = _acquire_tile(
            session,
            n_frames=max(1, frames),
            combine=combine,
            max_instrument_s=max_instrument_s,
        )
        acquire_wall_s += time.perf_counter() - t_acq
        ro = dict(readouts)
        ro.setdefault("stageX", gx)
        ro.setdefault("stageY", gy)
        ro.setdefault("mag", overview_mag)
        ro.setdefault("hv", DEFAULT_SURVEY_HV)
        ro.setdefault("detector", DEFAULT_SURVEY_DETECTOR)
        rec = record_tile(image, ro, phase="overview")
        overview_images.append(image)
        overview_positions.append((gx, gy))
        overview_tile_indices.append(rec.index)
    timing["overview_wall_s"] = time.perf_counter() - t_phase

    # --- Phase B: borders ---
    log.event("phase", {"name": "borders"})
    t_phase = time.perf_counter()
    samples = [
        (t.stage_x, t.stage_y, float(t.texture or 0.0))
        for t in survey.tiles
        if t.phase == "overview"
    ]
    overview_hfws = [
        t.hfw for t in survey.tiles if t.phase == "overview" and t.hfw > 0
    ]
    expand = 0.5 * float(np.median(overview_hfws)) if overview_hfws else 0.0
    borders = estimate_borders(samples, expand_m=expand)
    survey.borders = borders
    timing["borders_wall_s"] = time.perf_counter() - t_phase
    log.event(
        "borders",
        borders.as_dict() if borders else {"ok": False},
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )
    if borders is None:
        survey.notes.append(
            "borders uncertain — insufficient patterned overview tiles"
        )
    elif borders is not None:
        survey.notes.append(
            "borders_um: "
            f"x=[{borders.x_min * 1e6:.1f}, {borders.x_max * 1e6:.1f}] "
            f"y=[{borders.y_min * 1e6:.1f}, {borders.y_max * 1e6:.1f}]"
        )

    if overview_only:
        survey.notes.append("overview-only — skipped pitch/ladder")
        t_phase = time.perf_counter()
        montage, overview_meta = build_overview_montage(
            overview_images,
            overview_positions,
            tile_indices=overview_tile_indices,
        )
        survey.overview_meta = overview_meta
        if montage is not None:
            try:
                save_png16(out_dir / "overview.png", montage)
                log.event(
                    "overview_montage",
                    {"path": "overview.png", "meta": overview_meta},
                )
            except Exception as exc:  # noqa: BLE001
                survey.notes.append(f"overview montage skipped: {exc}")
        timing["overview_rebuild_wall_s"] = time.perf_counter() - t_phase
        _attach_run(kind="extent")
        survey.write_json(out_dir / "map.json")
        try:
            from sem_hunt.report import write_survey_report

            report_path = write_survey_report(out_dir)
            log.event("report_md", {"path": str(report_path.name)})
        except Exception as exc:  # noqa: BLE001
            survey.notes.append(f"report.md skipped: {exc}")
            survey.write_json(out_dir / "map.json")
        log.event(
            "survey_done",
            {
                "n_tiles": len(survey.tiles),
                "n_candidates": 0,
                "borders": survey.borders.as_dict() if survey.borders else None,
                "overview_only": True,
                "timing": survey.run.get("timing") if survey.run else None,
            },
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        return survey

    # --- Phase C: die pitch ---
    log.event("phase", {"name": "die_pitch"})
    t_phase = time.perf_counter()
    lattice = None
    pitch_target = select_pitch_tile(survey.tiles, borders)
    if (
        pitch_target is not None
        and tile_index < max_tiles
        and _budget_ok(session, max_instrument_s)
    ):
        cx = pitch_target.stage_x
        cy = pitch_target.stage_y
        if borders is not None:
            cx = 0.5 * (borders.x_min + borders.x_max)
            cy = 0.5 * (borders.y_min + borders.y_max)
        _set_beam(
            session,
            mag=_PITCH_MAG,
            hv=DEFAULT_SURVEY_HV,
            detector=DEFAULT_SURVEY_DETECTOR,
            fine=False,
        )
        t_move = time.perf_counter()
        session.set(stageX=cx, stageY=cy, mag=_PITCH_MAG)
        stage_move_wall_s += time.perf_counter() - t_move
        t_acq = time.perf_counter()
        image, readouts, _ft = _acquire_tile(
            session,
            n_frames=max(1, frames),
            combine=combine,
            max_instrument_s=max_instrument_s,
        )
        acquire_wall_s += time.perf_counter() - t_acq
        ro = dict(readouts)
        ro.setdefault("stageX", cx)
        ro.setdefault("stageY", cy)
        ro.setdefault("mag", _PITCH_MAG)
        ro.setdefault("hv", DEFAULT_SURVEY_HV)
        ro.setdefault("detector", DEFAULT_SURVEY_DETECTOR)
        rec = record_tile(image, ro, phase="pitch")
        pixel = rec.pixel if rec.pixel > 0 else 1e-7
        lattice = estimate_die_pitch(image, pixel)
        if lattice.confident:
            lattice = type(lattice)(
                pitch_x_m=lattice.pitch_x_m,
                pitch_y_m=lattice.pitch_y_m,
                origin_x_m=cx,
                origin_y_m=cy,
                confident=True,
                note=lattice.note,
            )
        survey.lattice = lattice
        log.event(
            "lattice",
            lattice.as_dict(),
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
    else:
        survey.notes.append("skipped die-pitch acquire")
        survey.lattice = None
    timing["pitch_wall_s"] = time.perf_counter() - t_phase

    # --- Phase D: hotspot ladder (mag × HV) ---
    log.event("phase", {"name": "ladder"})
    t_phase = time.perf_counter()
    hotspot_scores: list[tuple[float, float, float, str]] = []
    overview_recs = [t for t in survey.tiles if t.phase == "overview"]
    for img, (sx, sy), t in zip(
        overview_images, overview_positions, overview_recs
    ):
        score, labels, _detail = score_tile_anomalies(img)
        if score > 0 and labels:
            hotspot_scores.append(
                (score, sx, sy, labels[-1] if labels else "anomaly")
            )
            t.score = score
            t.labels = labels
    hotspot_scores.sort(reverse=True)
    # Include a few lattice cells as low-priority mag-only sites.
    extra: list[tuple[float, float, float, str]] = list(hotspot_scores[:8])
    if survey.lattice is not None and survey.borders is not None:
        for lx, ly in lattice_centres(
            survey.borders, survey.lattice, max_points=6
        ):
            extra.append((0.0, lx, ly, "lattice_cell"))

    shots = plan_ladder_shots(
        extra,
        mags=ladder_mags,
        hv_sets=ladder_hv,
        full_ladder_n=full_ladder_hotspots,
        survey_hv=DEFAULT_SURVEY_HV,
        survey_detector=DEFAULT_SURVEY_DETECTOR,
        already=shot_keys,
    )
    log.event("ladder_plan", {"n_shots": len(shots), "n_hotspots": len(extra)})

    for shot in shots:
        if tile_index >= max_tiles or not _budget_ok(session, max_instrument_s):
            survey.notes.append(
                "stopped early on max-tiles or instrument budget (ladder)"
            )
            break
        fine = shot.mag >= 800.0
        _set_beam(
            session,
            mag=shot.mag,
            hv=shot.hv,
            detector=shot.detector,
            fine=fine,
        )
        t_move = time.perf_counter()
        session.set(stageX=shot.stage_x, stageY=shot.stage_y, mag=shot.mag)
        stage_move_wall_s += time.perf_counter() - t_move
        n = max(1, candidate_frames)
        t_acq = time.perf_counter()
        image, readouts, _ft = _acquire_tile(
            session,
            n_frames=n,
            combine=combine,
            max_instrument_s=max_instrument_s,
        )
        acquire_wall_s += time.perf_counter() - t_acq
        ro = dict(readouts)
        ro.setdefault("stageX", shot.stage_x)
        ro.setdefault("stageY", shot.stage_y)
        ro.setdefault("mag", shot.mag)
        ro["hv"] = shot.hv
        ro["detector"] = shot.detector
        score, labels, detail = score_tile_anomalies(image)
        if shot.tag == "lattice_cell" and not labels:
            labels = ["lattice_cell"]
        elif shot.tag and shot.tag not in labels and score > 0:
            labels = list(labels) + [shot.tag]
        phase = "ladder" if shot.full_hv else "candidate"
        rec = record_tile(
            image,
            ro,
            phase=phase,
            score=score,
            labels=labels,
            hv=shot.hv,
            detector=shot.detector,
        )
        if score > 0 or shot.tag != "lattice_cell":
            # One candidate entry per unique stage (first/highest score wins).
            if not any(
                abs(c.stage_x - shot.stage_x) < 1e-9
                and abs(c.stage_y - shot.stage_y) < 1e-9
                for c in survey.candidates
            ):
                survey.candidates.append(
                    Candidate(
                        stage_x=shot.stage_x,
                        stage_y=shot.stage_y,
                        score=float(score),
                        label=labels[-1] if labels else shot.tag or "anomaly",
                        tile_index=rec.index,
                        tile_path=rec.path,
                        note=json.dumps(detail, default=str)[:200],
                    )
                )

    survey.candidates.sort(key=lambda c: c.score, reverse=True)
    timing["ladder_wall_s"] = time.perf_counter() - t_phase

    # Overview montage + click meta.
    t_phase = time.perf_counter()
    montage, overview_meta = build_overview_montage(
        overview_images,
        overview_positions,
        tile_indices=overview_tile_indices,
    )
    survey.overview_meta = overview_meta
    if montage is not None:
        try:
            save_png16(out_dir / "overview.png", montage)
            log.event(
                "overview_montage",
                {"path": "overview.png", "meta": overview_meta},
            )
        except Exception as exc:  # noqa: BLE001
            survey.notes.append(f"overview montage skipped: {exc}")
    timing["overview_rebuild_wall_s"] = time.perf_counter() - t_phase

    _attach_run(kind="extent")
    survey.write_json(out_dir / "map.json")
    try:
        from sem_hunt.report import write_survey_report

        report_path = write_survey_report(out_dir)
        log.event("report_md", {"path": str(report_path.name)})
    except Exception as exc:  # noqa: BLE001
        survey.notes.append(f"report.md skipped: {exc}")
        survey.write_json(out_dir / "map.json")

    log.event(
        "survey_done",
        {
            "n_tiles": len(survey.tiles),
            "n_candidates": len(survey.candidates),
            "borders": survey.borders.as_dict() if survey.borders else None,
            "lattice_confident": bool(
                survey.lattice.confident if survey.lattice else False
            ),
            "timing": survey.run.get("timing") if survey.run else None,
        },
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )
    return survey


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from sem_hunt.budget_estimate import (
        estimate_extent,
        exceeds_operator_caps,
        format_estimate_report,
        reconcile,
    )

    extent_est = estimate_extent(
        half_cells=int(args.half_cells),
        frames=int(args.frames),
        max_tiles=int(args.max_tiles),
        extra_assumptions={
            "specimen": args.specimen,
            "overview_only": bool(args.overview_only),
        },
    )
    print(format_estimate_report(extent_est, title="survey preflight"), file=sys.stderr)
    cap_warns = exceeds_operator_caps(
        extent_est,
        max_instrument_s=float(args.max_instrument_s),
        max_tiles=int(args.max_tiles),
    )
    for w in cap_warns:
        print(f"budget warn: {w}", file=sys.stderr)
    if args.estimate_only:
        print(json.dumps({"ok": True, "budget_estimate": extent_est.as_dict()}, indent=2))
        return 0
    if cap_warns and not args.force:
        print(
            "estimate exceeds soft caps; re-run with --force to proceed "
            "(or --estimate-only).",
            file=sys.stderr,
        )
        return 1

    out_dir = args.out or _default_out(args.specimen, args.seed)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    logger = TraceLogger(out_dir / "survey.jsonl", also_stdout=not args.quiet)
    summary: dict[str, Any] = {
        "mode": "sandbox-survey",
        "ok": False,
        "out": str(out_dir),
        "dry_run": bool(args.dry_run),
        "budget_estimate": extent_est.as_dict(),
    }

    session = None
    try:
        ladder_mags = parse_ladder_mags(args.ladder_mags)
        ladder_hv = parse_ladder_hv(args.ladder_hv)
        if args.dry_run:
            from sem_hunt.backends.fake import FakeSurveySession

            session = FakeSurveySession(seed=args.seed)
            logger.event(
                "sandbox_open",
                {
                    "mode": "dry-run",
                    "specimen": args.specimen,
                    "seed": args.seed,
                },
            )
        else:
            from sem_hunt.backends.twin import SemTwinSession, load_dotenv, ping_info

            load_dotenv()
            info = ping_info()
            logger.event("ping", {"version": info.get("version"), "ok": True})
            session = SemTwinSession.open_sandbox(
                specimen=args.specimen,
                seed=args.seed,
            )
            logger.event(
                "sandbox_open",
                {
                    "mode": session.mode,
                    "specimen": args.specimen,
                    "seed": args.seed,
                },
            )

        survey = run_survey(
            session,
            out_dir,
            specimen=args.specimen,
            seed=args.seed,
            max_tiles=args.max_tiles,
            max_instrument_s=args.max_instrument_s,
            overview_mag=args.overview_mag,
            half_cells=args.half_cells,
            step_hfw=args.step_hfw,
            step_m=args.step_m,
            frames=args.frames,
            combine=args.combine,
            candidate_frames=args.candidate_frames,
            ladder_mags=ladder_mags,
            ladder_hv=ladder_hv,
            full_ladder_hotspots=args.full_ladder_hotspots,
            overview_only=bool(args.overview_only),
            budget_estimate=extent_est.as_dict(),
            logger=logger,
        )
        summary["ok"] = True
        summary["n_tiles"] = len(survey.tiles)
        summary["n_candidates"] = len(survey.candidates)
        summary["borders"] = (
            survey.borders.as_dict() if survey.borders else None
        )
        summary["lattice"] = (
            survey.lattice.as_dict() if survey.lattice else None
        )
        summary["map"] = str(out_dir / "map.json")
        timing = (survey.run or {}).get("timing") or {}
        if "actions" in timing and "instrument_s" in timing:
            delta = reconcile(
                extent_est,
                actual_actions=int(timing["actions"]),
                actual_instrument_s=float(timing["instrument_s"]),
            )
            summary["budget_delta"] = delta.as_dict()
            if survey.run is not None:
                survey.run["budget_delta"] = delta.as_dict()
                survey.write_json(out_dir / "map.json")
        report = out_dir / "report.md"
        if report.is_file():
            summary["report"] = str(report)
    except Exception as exc:  # noqa: BLE001
        logger.event("error", {"error": str(exc)})
        summary["error"] = str(exc)
        print(json.dumps(summary, indent=2, default=str), file=sys.stderr)
        print(
            "Hint: for live twin export SEMTWIN_KEY and `uv sync --group live`. "
            "Or pass --dry-run. This command never starts a challenge.",
            file=sys.stderr,
        )
        return 1
    finally:
        if session is not None:
            try:
                session.close()
                logger.event("sandbox_close")
            except Exception:  # noqa: BLE001
                pass

    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
