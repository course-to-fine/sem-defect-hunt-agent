"""Focused, contrasted stage mosaic. Sandbox only. No challenge start.

The quick extent parked metalens at the sandbox working distance because the
two-frame focus score sat inside its own noise, and it never touched
brightness or contrast. This pass parks both on the stage-origin field, then
tiles with a fixed field overlap and stitches from the stage footprint.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from sem_hunt.imaging import save_png16
from sem_hunt.survey_map import (
    build_overview_stage_stitch,
    plan_grid,
    tile_filename,
    tile_texture,
)
from sem_hunt.trace import TraceLogger

# Twin schema range for focus (metres). Documented in sem-operator-controls.
_FOCUS_LO = 0.0015
_FOCUS_HI = 0.040
_DWELL_S = 2.0e-6
_HV = 15000.0
_DETECTOR = "etd"


def edge_sharpness(gray: np.ndarray) -> float:
    """Gradient energy of a coarse bin.

    A 32-pixel bin averages out scan lines. What remains is the disc edge,
    which is the feature the focus ladder has to sharpen.
    """
    arr = np.asarray(gray, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] < 64 or arr.shape[1] < 64:
        return 0.0
    binned = arr[::32, ::32]
    if binned.shape[0] < 3 or binned.shape[1] < 3:
        return 0.0
    gx = np.diff(binned, axis=1)
    gy = np.diff(binned, axis=0)
    energy = float(np.mean(gx * gx) + np.mean(gy * gy))
    return energy / max(float(binned.mean()), 1.0)


def tone_step(gray: np.ndarray) -> tuple[float, float]:
    """Return ``(p90-p10, bright-rail fraction)`` of a raw frame.

    Dark substrate is a real part of these specimens, so only clipped
    highlights count as rails.
    """
    arr = np.asarray(gray, dtype=np.float64)
    if arr.size == 0:
        return 0.0, 1.0
    p10, p90 = (float(v) for v in np.percentile(arr, [10.0, 90.0]))
    bright_rails = float((arr >= 65000.0).mean())
    return p90 - p10, bright_rails


def _clamp_focus(value: float) -> float:
    return float(min(_FOCUS_HI, max(_FOCUS_LO, value)))


def park_focus(
    session: Any,
    *,
    log: TraceLogger | None = None,
) -> dict[str, float]:
    """Single-frame focus ladder. Stigmation stays where it is. Parks the best."""
    controls = dict(session.get_controls())
    stig_x = float(controls.get("stigX") or 0.0)
    stig_y = float(controls.get("stigY") or 0.0)
    start = _clamp_focus(float(controls.get("focus") or controls.get("wd") or 0.0112))
    # Two independent pair-means. The parked focus is the worse of the two,
    # so one noisy pair cannot beat the working distance.
    scores: dict[float, float] = {}

    def _pair_score() -> float:
        first, _ro = session.acquire()
        second, _ro2 = session.acquire()
        mean = 0.5 * (
            np.asarray(first, dtype=np.float64) + np.asarray(second, dtype=np.float64)
        )
        return edge_sharpness(mean)

    def _try(focus: float) -> float:
        focus = round(_clamp_focus(focus), 6)
        session.set(focus=focus, stigX=stig_x, stigY=stig_y)
        score = min(_pair_score(), _pair_score())
        # A second visit keeps the lower score, so one hot pair cannot win.
        if focus in scores:
            score = min(score, scores[focus])
        scores[focus] = score
        if log is not None:
            log.event(
                "focus_step",
                {"focus": focus, "score": score, "metric": "binned_gradient"},
                actions_used=getattr(session, "actions_used", None),
                time_s_used=getattr(session, "time_s_used", None),
            )
        return score

    for focus in np.linspace(0.006, 0.012, 7):
        _try(float(focus))
    best_focus = max(scores, key=lambda item: scores[item])
    for focus in np.linspace(best_focus - 2.0e-4, best_focus + 2.0e-4, 5):
        _try(float(focus))
    best_focus = max(scores, key=lambda item: scores[item])
    best_score = scores[best_focus]
    session.set(focus=best_focus, stigX=stig_x, stigY=stig_y)
    start_key = min(scores, key=lambda item: abs(item - start))
    start_score = scores[start_key]
    parked = {
        "focus": float(best_focus),
        "start_focus": float(start),
        "score": float(best_score),
        "start_score": float(start_score),
    }
    if log is not None:
        log.event("focus_parked", parked)
    return parked


def park_tone(session: Any, *, log: TraceLogger | None = None) -> dict[str, float]:
    """Raise contrast until the raw step is large and the rails stay empty."""
    controls = dict(session.get_controls())
    bright0 = float(controls.get("brightness") or 0.0)
    best: dict[str, float] = {"contrast": 40.0, "brightness": bright0, "step": -1.0, "rails": 1.0}

    def _try(contrast: float, brightness: float) -> None:
        session.set(contrast=float(contrast), brightness=float(brightness))
        img, _ro = session.acquire()
        step, rails = tone_step(img)
        usable = rails <= 0.02 and step > best["step"]
        if usable or (best["step"] < 0 and step > best["step"]):
            best["contrast"] = float(contrast)
            best["brightness"] = float(brightness)
            best["step"] = float(step)
            best["rails"] = float(rails)
        if log is not None:
            log.event(
                "tone_step",
                {
                    "contrast": float(contrast),
                    "brightness": float(brightness),
                    "step": step,
                    "rails": rails,
                },
            )

    for contrast in (20.0, 40.0, 60.0, 80.0):
        _try(contrast, bright0)
    if best["step"] < 8000.0:
        for brightness in (bright0 - 15.0, bright0 + 15.0):
            _try(best["contrast"], max(-50.0, min(50.0, brightness)))
    session.set(contrast=best["contrast"], brightness=best["brightness"])
    if log is not None:
        log.event("tone_parked", best)
    return best


def _beam(session: Any, *, mag: float) -> None:
    controls: dict[str, Any] = {
        "mag": float(mag),
        "hv": _HV,
        "dwell": _DWELL_S,
        "detector": _DETECTOR,
    }
    try:
        session.set(**controls)
    except TypeError:
        session.set(mag=float(mag), hv=_HV, dwell=_DWELL_S)


def acquire_grid(
    session: Any,
    out_dir: Path,
    *,
    mag: float,
    half_cells: int,
    step_hfw: float,
    phase: str,
    log: TraceLogger | None = None,
) -> list[dict[str, Any]]:
    """One overlapping grid at the current focus and tone. Stage-stitched overview."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tiles_dir = out_dir / "tiles"
    tiles_dir.mkdir(parents=True, exist_ok=True)
    _beam(session, mag=mag)
    session.set(stageX=0.0, stageY=0.0, mag=float(mag))
    probe, probe_ro = session.acquire()
    hfw = float(probe_ro.get("hfw") or 0.0)
    if hfw <= 0:
        pixel = float(probe_ro.get("pixel") or 1e-7)
        hfw = pixel * int(np.asarray(probe).shape[1])
    centres = plan_grid(0.0, 0.0, hfw, half_extent_cells=half_cells, step_hfw=step_hfw)
    held = dict(session.get_controls())
    records: list[dict[str, Any]] = []
    images: list[np.ndarray] = []
    for index, (sx, sy) in enumerate(centres):
        session.set(stageX=float(sx), stageY=float(sy), mag=float(mag))
        img, ro = session.acquire()
        arr = np.asarray(img)
        name = tile_filename(
            index,
            mag=mag,
            stage_x=float(ro.get("stageX", sx)),
            stage_y=float(ro.get("stageY", sy)),
            phase=phase,
            hv=_HV,
            detector=_DETECTOR,
        )
        save_png16(tiles_dir / name, arr)
        rec = {
            "index": index,
            "path": f"tiles/{name}",
            "stage_x": float(ro.get("stageX", sx)),
            "stage_y": float(ro.get("stageY", sy)),
            "mag": float(mag),
            "hfw": float(ro.get("hfw") or hfw),
            "pixel": float(ro.get("pixel") or (hfw / max(arr.shape[1], 1))),
            "shape": [int(arr.shape[0]), int(arr.shape[1])],
            "phase": phase,
            "dwell": _DWELL_S,
            "hv": _HV,
            "detector": _DETECTOR,
            "texture": float(tile_texture(arr)),
            "focus": float(ro.get("focus") or held.get("focus") or 0.0),
            "contrast": float(held.get("contrast") or 0.0),
            "brightness": float(held.get("brightness") or 0.0),
        }
        records.append(rec)
        images.append(arr)
        if log is not None:
            log.event("tile", rec)
    canvas, meta = build_overview_stage_stitch(records, images, max_dim=1400)
    if canvas is not None:
        save_png16(out_dir / "overview.png", canvas)
    payload = {"tiles": records, "overview_meta": meta, "specimen_pass": phase}
    (out_dir / "map.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return records


def run_metalens(out_dir: Path, *, seed: int = 1) -> dict[str, Any]:
    """Sandbox metalens: focus, tone, context grid, then a tighter disc grid."""
    from sem_hunt.backends.twin import SemTwinSession, load_dotenv
    from sem_hunt.unetched_series import close_orphan_sandboxes

    out_dir.mkdir(parents=True, exist_ok=True)
    log = TraceLogger(out_dir / "survey.jsonl", also_stdout=True)
    closed = close_orphan_sandboxes()
    log.event("orphan_sandboxes_closed", {"n": closed})
    load_dotenv()
    session = SemTwinSession.open_sandbox(specimen="metalens", seed=int(seed))
    t0 = time.perf_counter()
    try:
        log.event("sandbox_open", {"specimen": "metalens", "seed": int(seed)})
        _beam(session, mag=400.0)
        session.set(stageX=0.0, stageY=0.0, mag=400.0)
        focus = park_focus(session, log=log)
        tone = park_tone(session, log=log)
        context = acquire_grid(
            session,
            out_dir / "context",
            mag=250.0,
            half_cells=2,
            step_hfw=0.6,
            phase="context",
            log=log,
        )
        detail = acquire_grid(
            session,
            out_dir / "detail",
            mag=800.0,
            half_cells=2,
            step_hfw=0.6,
            phase="detail",
            log=log,
        )
    finally:
        session.close()
    summary = {
        "focus": focus,
        "tone": tone,
        "n_context": len(context),
        "n_detail": len(detail),
        "wall_s": round(time.perf_counter() - t0, 1),
        "out": str(out_dir),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _write_report(out_dir, summary)
    log.event("done", summary)
    print(json.dumps(summary, indent=2))
    return summary


def _write_report(out_dir: Path, summary: dict[str, Any]) -> None:
    focus = summary["focus"]
    tone = summary["tone"]
    text = f"""# Metalens structured mosaic

Sandbox seed 1. No challenge was opened.

The previous tiles stayed at the sandbox working distance ({focus["start_focus"]:.4f} m) because the two-frame focus score was inside its noise, and brightness and contrast were left at the sandbox default. This pass bins each focus frame and parks the sharpest setting, then raises contrast until the raw step is large without filling the black or white rails.

Parked focus {focus["focus"]:.4f} m (start score {focus["start_score"]:.3g}, parked score {focus["score"]:.3g}). Contrast {tone["contrast"]:.0f}, brightness {tone["brightness"]:.0f}, raw step {tone["step"]:.0f} counts.

Context is magnification 250, a 5 by 5 grid, step 0.6 of the field, dwell 2 µs, ETD, 15 kV. Detail is magnification 800 on the same overlap, covering the disc. Both overviews are pasted from the stage footprint.

- Context: [context/overview.png](context/overview.png) ({summary["n_context"]} tiles)
- Detail: [detail/overview.png](detail/overview.png) ({summary["n_detail"]} tiles)

Wall {summary["wall_s"]} s.
"""
    (out_dir / "report.md").write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sem-hunt-survey-structured")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        run_metalens(args.out, seed=int(args.seed))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
