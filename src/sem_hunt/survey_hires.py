"""Post-extent hi-res / denoised captures (DC-001 median stack + DC-002 long dwell).

Reads an existing survey ``map.json`` (borders + blob hotspots), opens a sandbox
session, and writes ``phase=hires`` tiles into an output run directory.
Never starts a challenge.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from sem_hunt.imaging import acquire_stack, save_png16
from sem_hunt.survey import _set_beam, _budget_ok
from sem_hunt.survey_map import (
    DEFAULT_SURVEY_DETECTOR,
    DEFAULT_SURVEY_HV,
    Candidate,
    SurveyMap,
    TileRecord,
    StageAABB,
    build_run_metadata,
    ladder_shot_key,
    plan_aabb_grid,
    plan_grid,
    read_initial_pose,
    score_tile_anomalies,
    tile_filename,
    tile_texture,
)
from sem_hunt.survey_review import build_review_html
from sem_hunt.trace import TraceLogger

_DEFAULT_HIRES_MAG = 1200.0
_DEFAULT_MOSAIC_MAG = 500.0
_DEFAULT_HIRES_FRAMES = 4
_DEFAULT_MOSAIC_FRAMES = 2
_DEFAULT_HIRES_DWELL_S = 5.0e-6
_DEFAULT_MAX_HOTSPOTS = 8
_DEFAULT_GRID_HALF = 1
_DEFAULT_MOSAIC_STEP_HFW = 0.7
_DEFAULT_HFW_AT_MAG1 = 0.127  # twin schema: hfw ≈ 0.127 / mag


def _load_map(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _hotspots_from_map(
    data: dict[str, Any],
    *,
    max_hotspots: int,
    run_dir: Path | None = None,
) -> list[tuple[float, float, float, str]]:
    """Return ``(score, x, y, tag)`` from candidates and bright overview tiles."""
    found: dict[tuple[float, float], tuple[float, float, float, str]] = {}

    def _add(score: float, x: float, y: float, tag: str) -> None:
        key = (round(x / 1e-6) * 1e-6, round(y / 1e-6) * 1e-6)
        prev = found.get(key)
        if prev is None or score > prev[0]:
            found[key] = (float(score), float(x), float(y), tag)

    for c in data.get("candidates") or []:
        _add(
            float(c.get("score") or 0.0),
            float(c["stage_x"]),
            float(c["stage_y"]),
            str(c.get("label") or "bead"),
        )
    for t in data.get("tiles") or []:
        labels = t.get("labels") or []
        if "bright_blob" in labels or "anomaly" in labels:
            _add(
                float(t.get("score") or t.get("texture") or 0.0),
                float(t["stage_x"]),
                float(t["stage_y"]),
                "bright_blob",
            )

    # Extent-only maps often lack labels — re-score overview PNGs for beads.
    if run_dir is not None and len(found) < max_hotspots:
        try:
            from PIL import Image
        except ImportError:
            Image = None  # type: ignore[assignment,misc]
        if Image is not None:
            for t in data.get("tiles") or []:
                if t.get("phase") not in (None, "overview"):
                    continue
                path = run_dir / str(t.get("path") or "")
                if not path.is_file():
                    continue
                arr = np.asarray(Image.open(path))
                score, labels, _detail = score_tile_anomalies(arr)
                if score > 0 and labels:
                    _add(
                        float(score),
                        float(t["stage_x"]),
                        float(t["stage_y"]),
                        "bright_blob",
                    )

    ranked = sorted(found.values(), key=lambda r: r[0], reverse=True)
    return ranked[: max(0, int(max_hotspots))]


def _borders_from_map(data: dict[str, Any]) -> StageAABB | None:
    b = data.get("borders")
    if not b:
        return None
    return StageAABB(
        x_min=float(b["x_min"]),
        x_max=float(b["x_max"]),
        y_min=float(b["y_min"]),
        y_max=float(b["y_max"]),
    )


def _tile_from_dict(t: dict[str, Any], *, fallback_index: int = 0) -> TileRecord | None:
    try:
        idx = int(t["index"]) if t.get("index") is not None else int(fallback_index)
        return TileRecord(
            index=idx,
            path=str(t["path"]),
            stage_x=float(t["stage_x"]),
            stage_y=float(t["stage_y"]),
            mag=float(t.get("mag") or 0.0),
            hfw=float(t.get("hfw") or 0.0),
            pixel=float(t.get("pixel") or 0.0),
            shape=list(t.get("shape") or [768, 1024]),
            phase=str(t.get("phase") or "overview"),
            res=t.get("res"),
            dwell=float(t["dwell"]) if t.get("dwell") is not None else None,
            hv=float(t["hv"]) if t.get("hv") is not None else None,
            detector=str(t["detector"]) if t.get("detector") is not None else None,
            texture=float(t["texture"]) if t.get("texture") is not None else None,
            score=float(t["score"]) if t.get("score") is not None else None,
            labels=list(t.get("labels") or []),
        )
    except (KeyError, TypeError, ValueError):
        return None


def _carry_overview_tiles(
    survey: SurveyMap,
    source_map: dict[str, Any],
    *,
    src_dir: Path,
    out_dir: Path,
) -> None:
    """Copy overview (and other non-hires) tiles into out map + tiles/ for review."""
    tiles_dir = out_dir / "tiles"
    tiles_dir.mkdir(parents=True, exist_ok=True)
    for i, raw in enumerate(source_map.get("tiles") or []):
        phase = str(raw.get("phase") or "overview")
        if phase == "hires":
            continue
        rec = _tile_from_dict(raw, fallback_index=i)
        if rec is None:
            continue
        src_path = src_dir / rec.path
        dst_path = out_dir / rec.path
        if src_path.is_file():
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            if not dst_path.is_file():
                dst_path.write_bytes(src_path.read_bytes())
        survey.tiles.append(rec)


def _plan_mosaic_targets(
    borders: StageAABB,
    *,
    mag: float,
    step_hfw: float,
    step_m: float | None,
) -> list[tuple[float, float, float, str]]:
    hfw_est = _DEFAULT_HFW_AT_MAG1 / max(mag, 1.0)
    pts = plan_aabb_grid(
        borders,
        hfw_est,
        step_hfw=step_hfw,
        step_m=step_m,
    )
    return [(0.0, x, y, "mosaic") for x, y in pts]


def run_hires_pass(
    session: Any,
    out_dir: Path,
    *,
    source_map: dict[str, Any],
    specimen: str | None,
    seed: int | None,
    hires_mag: float = _DEFAULT_HIRES_MAG,
    frames: int = _DEFAULT_HIRES_FRAMES,
    combine: str = "median",
    dwell_s: float = _DEFAULT_HIRES_DWELL_S,
    max_hotspots: int = _DEFAULT_MAX_HOTSPOTS,
    grid_half: int = _DEFAULT_GRID_HALF,
    mosaic: bool = False,
    mosaic_step_hfw: float = _DEFAULT_MOSAIC_STEP_HFW,
    mosaic_step_m: float | None = None,
    autofocus_every: int = 1,
    hv: float = DEFAULT_SURVEY_HV,
    detector: str = DEFAULT_SURVEY_DETECTOR,
    max_tiles: int = 40,
    max_instrument_s: float = 600.0,
    preset_id: str | None = None,
    initial_pose: dict[str, Any] | None = None,
    budget_estimate: Mapping[str, Any] | None = None,
    logger: TraceLogger | None = None,
) -> SurveyMap:
    """Acquire denoised hi-res frames at hotspots, or a full-extent mosaic."""
    out_dir = Path(out_dir)
    tiles_dir = out_dir / "tiles"
    tiles_dir.mkdir(parents=True, exist_ok=True)
    log = logger or TraceLogger(out_dir / "survey.jsonl", also_stdout=False)
    src_dir = Path(source_map.get("_run_dir") or out_dir)
    beam_hv = float(hv)
    beam_det = str(detector).lower()

    wall0 = time.perf_counter()
    t_instrument0 = float(getattr(session, "time_s_used", 0.0) or 0.0)
    a_instrument0 = int(getattr(session, "actions_used", 0) or 0)
    pose0 = initial_pose if initial_pose is not None else read_initial_pose(session)
    stage_move_wall_s = 0.0
    acquire_wall_s = 0.0
    timing: dict[str, float] = {}

    # Fresh map seeded from extent survey metadata; hi-res tiles append here.
    survey = SurveyMap(
        specimen=specimen or source_map.get("specimen"),
        seed=seed if seed is not None else source_map.get("seed"),
        borders=_borders_from_map(source_map),
        overview_meta=source_map.get("overview_meta"),
        notes=list(source_map.get("notes") or []),
    )
    # Carry lattice from extent when present (feature dims).
    lat = source_map.get("lattice")
    if isinstance(lat, dict) and lat:
        try:
            from sem_hunt.survey_map import LatticeEstimate

            survey.lattice = LatticeEstimate(
                pitch_x_m=lat.get("pitch_x_m"),
                pitch_y_m=lat.get("pitch_y_m"),
                origin_x_m=float(lat.get("origin_x_m") or 0.0),
                origin_y_m=float(lat.get("origin_y_m") or 0.0),
                confident=bool(lat.get("confident")),
                note=str(lat.get("note") or ""),
            )
        except (TypeError, ValueError):
            pass
    _carry_overview_tiles(survey, source_map, src_dir=src_dir, out_dir=out_dir)

    # Carry candidates from extent map so review can jump to beads.
    for c in source_map.get("candidates") or []:
        try:
            survey.candidates.append(
                Candidate(
                    stage_x=float(c["stage_x"]),
                    stage_y=float(c["stage_y"]),
                    score=float(c.get("score") or 0.0),
                    label=str(c.get("label") or "bead"),
                    tile_index=c.get("tile_index"),
                    tile_path=c.get("tile_path"),
                    note=str(c.get("note") or ""),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue

    mode = "mosaic" if mosaic else "hotspots"
    survey.notes.append(
        f"hires pass ({mode}): mag={hires_mag:g}, frames={frames}, combine={combine}, "
        f"dwell={dwell_s:g}s, hv={beam_hv:g}, detector={beam_det} (DC-001/002)"
    )
    tile_index = max((t.index for t in survey.tiles), default=-1) + 1
    shot_keys = {
        ladder_shot_key(
            t.stage_x,
            t.stage_y,
            t.mag,
            float(t.hv or DEFAULT_SURVEY_HV),
            str(t.detector or DEFAULT_SURVEY_DETECTOR),
        )
        for t in survey.tiles
        if t.hv is not None
    }
    n_new = 0

    def record(
        image: np.ndarray,
        readouts: dict[str, Any],
        *,
        stage_x: float,
        stage_y: float,
        mag: float,
        score: float | None = None,
        labels: list[str] | None = None,
    ) -> TileRecord:
        nonlocal tile_index, n_new
        hv = float(readouts.get("hv", beam_hv))
        det = str(readouts.get("detector", beam_det)).lower()
        hfw = float(readouts.get("hfw") or 0.0)
        pixel = float(readouts.get("pixel") or (hfw / max(image.shape[1], 1)))
        if hfw <= 0 and pixel > 0:
            hfw = pixel * image.shape[1]
        name = tile_filename(
            tile_index,
            mag=mag,
            stage_x=stage_x,
            stage_y=stage_y,
            phase="hires",
            hv=hv,
            detector=det,
        )
        path = tiles_dir / name
        save_png16(path, image)
        rec = TileRecord(
            index=tile_index,
            path=str(path.relative_to(out_dir)),
            stage_x=stage_x,
            stage_y=stage_y,
            mag=mag,
            hfw=hfw,
            pixel=pixel,
            shape=[int(image.shape[0]), int(image.shape[1])],
            phase="hires",
            dwell=float(readouts["dwell"]) if "dwell" in readouts else dwell_s,
            hv=hv,
            detector=det,
            texture=tile_texture(image),
            score=score,
            labels=list(labels or []),
        )
        survey.tiles.append(rec)
        shot_keys.add(ladder_shot_key(stage_x, stage_y, mag, hv, det))
        log.event(
            "tile",
            rec.as_dict(),
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        tile_index += 1
        n_new += 1
        return rec

    borders = survey.borders or _borders_from_map(source_map)
    if mosaic:
        if borders is None:
            raise ValueError("mosaic mode requires borders in source map")
        targets = _plan_mosaic_targets(
            borders,
            mag=hires_mag,
            step_hfw=mosaic_step_hfw,
            step_m=mosaic_step_m,
        )
        survey.notes.append(
            f"mosaic grid: {len(targets)} centres, step_hfw={mosaic_step_hfw:g}"
            + (f", step_m={mosaic_step_m:g}" if mosaic_step_m else "")
        )
    else:
        targets = _hotspots_from_map(
            source_map,
            max_hotspots=max_hotspots,
            run_dir=src_dir,
        )
        # Optional coarse interior grid at same hi-res mag (centers only).
        if borders is not None and grid_half >= 0:
            hfw_est = _DEFAULT_HFW_AT_MAG1 / max(hires_mag, 1.0)
            cx = 0.5 * (borders.x_min + borders.x_max)
            cy = 0.5 * (borders.y_min + borders.y_max)
            for gx, gy in plan_grid(
                cx,
                cy,
                hfw_est,
                half_extent_cells=grid_half,
                step_hfw=0.9,
            ):
                if borders.contains(gx, gy, margin=0.0):
                    targets.append((0.0, gx, gy, "interior"))

    # Dedupe targets by 1 µm stage key.
    uniq: dict[tuple[float, float], tuple[float, float, float, str]] = {}
    for score, x, y, tag in targets:
        key = (round(x / 1e-6) * 1e-6, round(y / 1e-6) * 1e-6)
        prev = uniq.get(key)
        if prev is None or score > prev[0]:
            uniq[key] = (score, x, y, tag)
    # Mosaic: keep row-major order; hotspots: highest score first.
    if mosaic:
        targets = list(uniq.values())
    else:
        targets = sorted(uniq.values(), key=lambda r: r[0], reverse=True)

    log.event(
        "hires_plan",
        {
            "mode": mode,
            "n_targets": len(targets),
            "mag": hires_mag,
            "frames": frames,
            "hv": beam_hv,
            "detector": beam_det,
        },
    )

    focus_every = max(1, int(autofocus_every))
    for i_tgt, (score0, sx, sy, tag) in enumerate(targets):
        if n_new >= max_tiles or not _budget_ok(session, max_instrument_s):
            survey.notes.append("hires stopped early (max-tiles or instrument budget)")
            break
        key = ladder_shot_key(sx, sy, hires_mag, beam_hv, beam_det)
        if key in shot_keys:
            continue

        # DC-002: longer dwell before stack; DC-001: median n frames.
        t_move = time.perf_counter()
        session.set(stageX=sx, stageY=sy)
        stage_move_wall_s += time.perf_counter() - t_move
        _set_beam(
            session,
            mag=hires_mag,
            hv=beam_hv,
            detector=beam_det,
            fine=True,
        )
        try:
            session.set(dwell=float(dwell_s), mag=float(hires_mag), hv=beam_hv)
        except TypeError:
            session.set(mag=float(hires_mag))
        if i_tgt % focus_every == 0:
            try:
                session.act("autoFocus")
                session.wait(0.2)
            except Exception:  # noqa: BLE001
                pass

        remaining = max(0.1, max_instrument_s - float(session.time_s_used))
        t_acq = time.perf_counter()
        stack = acquire_stack(
            session,
            max(1, int(frames)),
            method=combine,  # type: ignore[arg-type]
            frame_time_hint_s=2.0,
            max_instrument_s=remaining,
        )
        acquire_wall_s += time.perf_counter() - t_acq
        ro = dict(stack.readouts)
        ro.setdefault("stageX", sx)
        ro.setdefault("stageY", sy)
        ro.setdefault("mag", hires_mag)
        ro.setdefault("hv", beam_hv)
        ro.setdefault("detector", beam_det)
        ro["dwell"] = dwell_s
        score, labels, detail = score_tile_anomalies(stack.combined)
        if tag not in labels:
            labels = list(labels) + [tag]
        if "hires" not in labels:
            labels = ["hires"] + list(labels)
        rec = record(
            stack.combined,
            ro,
            stage_x=sx,
            stage_y=sy,
            mag=hires_mag,
            score=score if score > 0 else (score0 if score0 > 0 else None),
            labels=labels,
        )
        if score > 0 or tag in {"bright_blob", "bead", "bead / contaminant"}:
            if not any(
                abs(c.stage_x - sx) < 1e-9 and abs(c.stage_y - sy) < 1e-9
                for c in survey.candidates
            ):
                survey.candidates.append(
                    Candidate(
                        stage_x=sx,
                        stage_y=sy,
                        score=float(score or score0),
                        label=labels[-1] if labels else tag,
                        tile_index=rec.index,
                        tile_path=rec.path,
                        note=json.dumps(detail, default=str)[:200],
                    )
                )

    survey.candidates.sort(key=lambda c: c.score, reverse=True)
    timing["mosaic_wall_s"] = time.perf_counter() - wall0

    # Rebuild overview from the tiles we actually navigate (hires mosaic),
    # with SEM-consistent stage placement — not the stale low-mag extent montage.
    t_rebuild = time.perf_counter()
    if n_new > 0:
        try:
            from sem_hunt.survey_map import rebuild_overview_from_run

            _path, meta = rebuild_overview_from_run(
                out_dir, phase="hires" if mosaic else None, thumb=96
            )
            if meta is not None:
                survey.overview_meta = meta
                survey.notes.append(
                    f"overview rebuilt from {'hires' if mosaic else 'tiles'} "
                    f"({meta.get('rows')}×{meta.get('cols')} thumbs)"
                )
        except Exception as exc:  # noqa: BLE001
            survey.notes.append(f"overview rebuild skipped: {exc}")
    timing["overview_rebuild_wall_s"] = time.perf_counter() - t_rebuild

    hires_tiles = [t for t in survey.tiles if t.phase == "hires"]
    hfw0 = float(hires_tiles[0].hfw) if hires_tiles else (
        _DEFAULT_HFW_AT_MAG1 / max(hires_mag, 1.0)
    )
    pixel0 = float(hires_tiles[0].pixel) if hires_tiles else (hfw0 / 1024.0)
    shape0 = list(hires_tiles[0].shape) if hires_tiles else None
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
        kind="mosaic" if mosaic else "hires",
        specimen=survey.specimen,
        seed=survey.seed,
        preset_id=preset_id,
        instrument={
            "hv": beam_hv,
            "detector": beam_det,
            "dwell_s": float(dwell_s),
            "mag": float(hires_mag),
            "frames": int(frames),
            "combine": combine,
            "autofocus_every": int(autofocus_every),
        },
        initial_pose=pose0,
        borders=survey.borders,
        lattice=survey.lattice,
        zoom={
            "mag": float(hires_mag),
            "hfw_m": hfw0,
            "pixel_m": pixel0,
            "mosaic_step_hfw": float(mosaic_step_hfw) if mosaic else None,
            "mosaic_step_m": mosaic_step_m,
            "tile_shape": shape0,
        },
        timing=timing_out,
        extra={"budget_estimate": dict(budget_estimate)}
        if budget_estimate
        else None,
    )
    survey.write_json(out_dir / "map.json")
    try:
        build_review_html(out_dir)
    except Exception as exc:  # noqa: BLE001
        survey.notes.append(f"review.html skipped: {exc}")
        survey.write_json(out_dir / "map.json")
    log.event(
        "hires_done",
        {
            "mode": mode,
            "n_new": n_new,
            "n_tiles": len(survey.tiles),
            "preset_id": preset_id,
            "timing": timing_out,
        },
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )
    return survey


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-survey-hires",
        description=(
            "Hi-res / denoised sandbox captures from an extent map "
            "(median stack + long dwell). Does not start challenges."
        ),
    )
    p.add_argument(
        "--from-map",
        type=Path,
        required=True,
        help="Existing survey map.json (or run dir containing it).",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output run dir (default: <from-map-dir>-hires or -mosaic).",
    )
    p.add_argument("--specimen", default=None, help="Override specimen (default from map).")
    p.add_argument("--seed", type=int, default=None, help="Override seed (default from map).")
    p.add_argument(
        "--mosaic",
        action="store_true",
        help="Full-extent overlapping mosaic (click-anywhere coverage) instead of hotspots.",
    )
    p.add_argument(
        "--hires-mag",
        type=float,
        default=None,
        help=f"Capture mag (default: {_DEFAULT_MOSAIC_MAG:g} mosaic / {_DEFAULT_HIRES_MAG:g} hotspots).",
    )
    p.add_argument("--frames", type=int, default=None, help="Stack frames (default: 2 mosaic / 4 hotspots).")
    p.add_argument("--combine", choices=("median", "mean"), default="median")
    p.add_argument("--dwell", type=float, default=_DEFAULT_HIRES_DWELL_S)
    p.add_argument(
        "--hv",
        type=float,
        default=DEFAULT_SURVEY_HV,
        help=f"Landing voltage in volts (default {DEFAULT_SURVEY_HV:g}).",
    )
    p.add_argument(
        "--detector",
        default=DEFAULT_SURVEY_DETECTOR,
        help=f"Detector channel (default {DEFAULT_SURVEY_DETECTOR}).",
    )
    p.add_argument("--max-hotspots", type=int, default=_DEFAULT_MAX_HOTSPOTS)
    p.add_argument(
        "--grid-half",
        type=int,
        default=_DEFAULT_GRID_HALF,
        help="Hotspot mode: interior grid half-extent in HFW steps (0 = hotspots only).",
    )
    p.add_argument(
        "--mosaic-step-hfw",
        type=float,
        default=_DEFAULT_MOSAIC_STEP_HFW,
        help="Mosaic stage step as fraction of HFW (default 0.7).",
    )
    p.add_argument(
        "--mosaic-step-m",
        type=float,
        default=None,
        help="Absolute mosaic stage step in metres (overrides --mosaic-step-hfw).",
    )
    p.add_argument(
        "--autofocus-every",
        type=int,
        default=1,
        help="Run autoFocus every N mosaic sites (1 = every site).",
    )
    p.add_argument("--max-tiles", type=int, default=None)
    p.add_argument("--max-instrument-s", type=float, default=None)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument(
        "--estimate-only",
        action="store_true",
        help="Print budget estimate and exit; no twin.",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Proceed even when the preflight estimate exceeds soft caps.",
    )
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from sem_hunt.budget_estimate import (
        estimate_mosaic,
        exceeds_operator_caps,
        format_estimate_report,
        mosaic_tile_count_from_borders,
        reconcile,
    )

    src = Path(args.from_map)
    if src.is_dir():
        map_path = src / "map.json"
        src_dir = src
    else:
        map_path = src
        src_dir = src.parent
    if not map_path.is_file():
        print(json.dumps({"ok": False, "error": f"missing {map_path}"}), file=sys.stderr)
        return 1
    source_map = _load_map(map_path)
    source_map["_run_dir"] = str(src_dir)

    hires_mag = float(
        args.hires_mag
        if args.hires_mag is not None
        else (_DEFAULT_MOSAIC_MAG if args.mosaic else _DEFAULT_HIRES_MAG)
    )
    frames = int(
        args.frames
        if args.frames is not None
        else (_DEFAULT_MOSAIC_FRAMES if args.mosaic else _DEFAULT_HIRES_FRAMES)
    )
    max_tiles = int(
        args.max_tiles if args.max_tiles is not None else (120 if args.mosaic else 40)
    )
    max_instrument_s = float(
        args.max_instrument_s
        if args.max_instrument_s is not None
        else (1800.0 if args.mosaic else 600.0)
    )
    autofocus_every = int(args.autofocus_every if args.mosaic else 1)

    n_tiles_est: int | None = None
    if args.mosaic and source_map.get("borders"):
        try:
            n_tiles_est = mosaic_tile_count_from_borders(
                source_map["borders"],
                mag=hires_mag,
                step_hfw=float(args.mosaic_step_hfw),
                step_m=args.mosaic_step_m,
            )
        except (TypeError, ValueError, KeyError):
            n_tiles_est = None
    elif not args.mosaic:
        n_tiles_est = min(int(args.max_hotspots), max_tiles)

    hires_est = estimate_mosaic(
        n_tiles=n_tiles_est,
        frames=frames,
        autofocus_every=autofocus_every if args.mosaic else 1,
        max_tiles=max_tiles,
        extra_assumptions={
            "mode": "mosaic" if args.mosaic else "hotspots",
            "mag": hires_mag,
        },
    )
    print(
        format_estimate_report(hires_est, title="hires/mosaic preflight"),
        file=sys.stderr,
    )
    cap_warns = exceeds_operator_caps(
        hires_est,
        max_instrument_s=max_instrument_s,
        max_tiles=max_tiles,
    )
    for w in cap_warns:
        print(f"budget warn: {w}", file=sys.stderr)
    if args.estimate_only:
        print(json.dumps({"ok": True, "budget_estimate": hires_est.as_dict()}, indent=2))
        return 0
    if cap_warns and not args.force:
        print(
            "estimate exceeds soft caps; re-run with --force to proceed "
            "(or --estimate-only).",
            file=sys.stderr,
        )
        return 1

    suffix = "-mosaic" if args.mosaic else "-hires"
    out_dir = Path(args.out) if args.out else Path(str(src_dir) + suffix)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Carry overview montage into out dir for review if starting fresh.
    for name in ("overview.png",):
        src_f = src_dir / name
        dst_f = out_dir / name
        if src_f.is_file() and not dst_f.is_file():
            dst_f.write_bytes(src_f.read_bytes())

    specimen = args.specimen or source_map.get("specimen") or "mems"
    seed = args.seed if args.seed is not None else source_map.get("seed") or 1
    logger = TraceLogger(out_dir / "survey.jsonl", also_stdout=not args.quiet)
    summary: dict[str, Any] = {
        "mode": "sandbox-mosaic" if args.mosaic else "sandbox-hires",
        "ok": False,
        "out": str(out_dir),
        "from_map": str(map_path),
        "dry_run": bool(args.dry_run),
        "hires_mag": hires_mag,
        "frames": frames,
        "hv": float(args.hv),
        "detector": str(args.detector).lower(),
        "budget_estimate": hires_est.as_dict(),
    }
    session = None
    try:
        if args.dry_run:
            from sem_hunt.backends.fake import FakeSurveySession

            session = FakeSurveySession(seed=int(seed))
            logger.event("sandbox_open", {"mode": "dry-run", "specimen": specimen})
        else:
            from sem_hunt.backends.twin import SemTwinSession, load_dotenv, ping_info

            load_dotenv()
            info = ping_info()
            logger.event("ping", {"version": info.get("version"), "ok": True})
            session = SemTwinSession.open_sandbox(specimen=specimen, seed=int(seed))
            logger.event(
                "sandbox_open",
                {"mode": session.mode, "specimen": specimen, "seed": seed},
            )

        survey = run_hires_pass(
            session,
            out_dir,
            source_map=source_map,
            specimen=specimen,
            seed=int(seed),
            hires_mag=hires_mag,
            frames=frames,
            combine=args.combine,
            dwell_s=args.dwell,
            max_hotspots=args.max_hotspots,
            grid_half=args.grid_half,
            mosaic=bool(args.mosaic),
            mosaic_step_hfw=args.mosaic_step_hfw,
            mosaic_step_m=args.mosaic_step_m,
            autofocus_every=autofocus_every,
            hv=float(args.hv),
            detector=str(args.detector).lower(),
            max_tiles=max_tiles,
            max_instrument_s=max_instrument_s,
            budget_estimate=hires_est.as_dict(),
            logger=logger,
        )
        summary["ok"] = True
        summary["n_tiles"] = len(survey.tiles)
        summary["n_hires"] = sum(1 for t in survey.tiles if t.phase == "hires")
        summary["n_candidates"] = len(survey.candidates)
        summary["review"] = str(out_dir / "review.html")
        timing = (survey.run or {}).get("timing") or {}
        if "actions" in timing and "instrument_s" in timing:
            delta = reconcile(
                hires_est,
                actual_actions=int(timing["actions"]),
                actual_instrument_s=float(timing["instrument_s"]),
            )
            summary["budget_delta"] = delta.as_dict()
            if survey.run is not None:
                survey.run["budget_delta"] = delta.as_dict()
                survey.write_json(out_dir / "map.json")
    except Exception as exc:  # noqa: BLE001
        logger.event("error", {"error": str(exc)})
        summary["error"] = str(exc)
        print(json.dumps(summary, indent=2, default=str), file=sys.stderr)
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
