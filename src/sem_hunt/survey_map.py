"""Pure helpers for sandbox sample survey: grid, borders, die pitch, candidates."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

from sem_hunt.imaging import highpass_std

# Stage travel from twin schema (±0.6 mm).
DEFAULT_STAGE_LIMIT_M = 6.0e-4


@dataclass(frozen=True)
class StageAABB:
    """Axis-aligned sample extent in stage metres."""

    x_min: float
    x_max: float
    y_min: float
    y_max: float

    def contains(self, x: float, y: float, *, margin: float = 0.0) -> bool:
        return (
            self.x_min - margin <= x <= self.x_max + margin
            and self.y_min - margin <= y <= self.y_max + margin
        )

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


@dataclass(frozen=True)
class LatticeEstimate:
    """Die-repeat pitch in metres (stage), or uncertain."""

    pitch_x_m: float | None
    pitch_y_m: float | None
    origin_x_m: float
    origin_y_m: float
    confident: bool
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if not self.confident:
            d["pitch_uncertain"] = True
        return d


@dataclass
class TileRecord:
    """One acquired FOV with pose + optional anomaly labels."""

    index: int
    path: str
    stage_x: float
    stage_y: float
    mag: float
    hfw: float
    pixel: float
    shape: list[int]
    phase: str
    res: str | None = None
    dwell: float | None = None
    hv: float | None = None
    detector: str | None = None
    texture: float | None = None
    score: float | None = None
    labels: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


# Default review ladder (DC-002 mags × DC-003 HV/detector).
DEFAULT_LADDER_MAGS: tuple[float, ...] = (150.0, 400.0, 800.0, 1600.0)
DEFAULT_LADDER_HV: tuple[tuple[float, str], ...] = (
    (15000.0, "etd"),
    (5000.0, "etd"),
    (15000.0, "bse"),
)
DEFAULT_SURVEY_HV = 15000.0
DEFAULT_SURVEY_DETECTOR = "etd"
DEFAULT_FULL_LADDER_HOTSPOTS = 3
STAGE_KEY_ROUND_M = 1.0e-6


@dataclass(frozen=True)
class LadderShot:
    """One planned acquire in a mag × HV ladder."""

    stage_x: float
    stage_y: float
    mag: float
    hv: float
    detector: str
    full_hv: bool
    tag: str = ""

    def key(self) -> tuple[float, float, float, float, str]:
        return ladder_shot_key(
            self.stage_x, self.stage_y, self.mag, self.hv, self.detector
        )


@dataclass
class Candidate:
    """Provisional defect / contaminant hit for human review."""

    stage_x: float
    stage_y: float
    score: float
    label: str
    tile_index: int | None = None
    tile_path: str | None = None
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SurveyMap:
    """Aggregated survey product written to map.json."""

    specimen: str | None
    seed: int | None
    borders: StageAABB | None = None
    lattice: LatticeEstimate | None = None
    tiles: list[TileRecord] = field(default_factory=list)
    candidates: list[Candidate] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    overview_meta: dict[str, Any] | None = None
    run: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "specimen": self.specimen,
            "seed": self.seed,
            "borders": self.borders.as_dict() if self.borders else None,
            "lattice": self.lattice.as_dict() if self.lattice else None,
            "tiles": [t.as_dict() for t in self.tiles],
            "candidates": [c.as_dict() for c in self.candidates],
            "notes": list(self.notes),
            "overview_meta": self.overview_meta,
            "run": self.run,
        }

    def write_json(self, path: Path | str) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(self.as_dict(), indent=2, default=str), encoding="utf-8")
        return out


def sample_dims_from_borders(borders: StageAABB | None) -> dict[str, float] | None:
    """Derived sample width/height in metres from a stage AABB."""
    if borders is None:
        return None
    return {
        "width_m": float(borders.x_max - borders.x_min),
        "height_m": float(borders.y_max - borders.y_min),
        "x_min": float(borders.x_min),
        "x_max": float(borders.x_max),
        "y_min": float(borders.y_min),
        "y_max": float(borders.y_max),
    }


def feature_from_lattice(lattice: LatticeEstimate | None) -> dict[str, Any]:
    """Feature / die-repeat summary for run metadata."""
    if lattice is None:
        return {"pitch_uncertain": True, "note": "lattice not measured"}
    out: dict[str, Any] = {
        "pitch_x_m": lattice.pitch_x_m,
        "pitch_y_m": lattice.pitch_y_m,
        "origin_x_m": lattice.origin_x_m,
        "origin_y_m": lattice.origin_y_m,
        "confident": bool(lattice.confident),
        "note": lattice.note,
    }
    if not lattice.confident:
        out["pitch_uncertain"] = True
    return out


def read_initial_pose(session: Any) -> dict[str, Any]:
    """Best-effort stage / column pose right after sandbox open."""
    pose: dict[str, Any] = {}
    getter = getattr(session, "get_controls", None)
    controls: dict[str, Any] = {}
    if callable(getter):
        try:
            controls = dict(getter())
        except Exception:  # noqa: BLE001
            controls = {}
    for key in (
        "stageX",
        "stageY",
        "stageZ",
        "tilt",
        "rotation",
        "mag",
        "hv",
        "dwell",
        "focus",
    ):
        if key in controls:
            try:
                pose[key] = float(controls[key])
            except (TypeError, ValueError):
                pose[key] = controls[key]
    det = controls.get("detector")
    if det is None:
        det = getattr(session, "detector", None)
    if det is not None:
        pose["detector"] = str(det).lower()
    return pose


def build_run_metadata(
    *,
    kind: str,
    specimen: str | None,
    seed: int | None,
    instrument: dict[str, Any] | None = None,
    initial_pose: dict[str, Any] | None = None,
    borders: StageAABB | None = None,
    lattice: LatticeEstimate | None = None,
    zoom: dict[str, Any] | None = None,
    timing: dict[str, Any] | None = None,
    preset_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the top-level ``run`` object for map.json."""
    sample = sample_dims_from_borders(borders)
    run: dict[str, Any] = {
        "kind": kind,
        "specimen": specimen,
        "seed": seed,
        "instrument": dict(instrument or {}),
        "initial_pose": dict(initial_pose or {}),
        "sample": sample,
        "feature": feature_from_lattice(lattice),
        "zoom": dict(zoom or {}),
        "timing": dict(timing or {}),
    }
    if preset_id is not None:
        run["preset_id"] = preset_id
    if extra:
        run.update(extra)
    return run

    def write_json(self, path: Path | str) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(self.as_dict(), indent=2, default=str), encoding="utf-8")
        return out


def plan_grid(
    origin_x: float,
    origin_y: float,
    hfw: float,
    *,
    half_extent_cells: int = 4,
    step_hfw: float = 0.75,
    step_m: float | None = None,
    stage_limit_m: float = DEFAULT_STAGE_LIMIT_M,
) -> list[tuple[float, float]]:
    """Stage centres for an overview mosaic.

    By default steps ``step_hfw * hfw``. If ``step_m`` is set, use that absolute
    stage step instead (better for extent scans toward ±stage limits).
    Returns points in row-major order over ``[-half, +half]`` cells, clipped
    to ±``stage_limit_m``.
    """
    if half_extent_cells < 0:
        raise ValueError("half_extent_cells must be >= 0")
    if step_m is not None:
        step = float(step_m)
        if step <= 0:
            raise ValueError("step_m must be positive")
    else:
        if hfw <= 0:
            raise ValueError("hfw must be positive")
        step = float(hfw) * float(step_hfw)
    pts: list[tuple[float, float]] = []
    # Clamp tiny float overshoot at ±stage_limit (e.g. 3*2e-4 vs 6e-4).
    lim = float(stage_limit_m)
    eps = 1e-12
    for gy in range(-half_extent_cells, half_extent_cells + 1):
        for gx in range(-half_extent_cells, half_extent_cells + 1):
            x = origin_x + gx * step
            y = origin_y + gy * step
            if abs(x) <= lim + eps and abs(y) <= lim + eps:
                x = max(-lim, min(lim, float(x)))
                y = max(-lim, min(lim, float(y)))
                pts.append((x, y))
    return pts


def plan_aabb_grid(
    aabb: StageAABB,
    hfw: float,
    *,
    step_hfw: float = 0.7,
    step_m: float | None = None,
    stage_limit_m: float = DEFAULT_STAGE_LIMIT_M,
) -> list[tuple[float, float]]:
    """Stage centres that tile an AABB with overlapping FOVs.

    Endpoints of each axis are included so mapped borders stay covered.
    Centres are clipped to ±``stage_limit_m``.
    """
    if step_m is not None:
        step = float(step_m)
        if step <= 0:
            raise ValueError("step_m must be positive")
    else:
        if hfw <= 0:
            raise ValueError("hfw must be positive")
        if step_hfw <= 0:
            raise ValueError("step_hfw must be positive")
        step = float(hfw) * float(step_hfw)

    lim = float(stage_limit_m)
    eps = 1e-12

    def _axis(lo: float, hi: float) -> list[float]:
        lo_c = max(-lim, min(lim, float(lo)))
        hi_c = max(-lim, min(lim, float(hi)))
        if hi_c < lo_c:
            lo_c, hi_c = hi_c, lo_c
        span = hi_c - lo_c
        if span <= eps:
            return [0.5 * (lo_c + hi_c)]
        n_intervals = max(1, int(math.ceil(span / step - eps)))
        return [lo_c + i * (span / n_intervals) for i in range(n_intervals + 1)]

    xs = _axis(aabb.x_min, aabb.x_max)
    ys = _axis(aabb.y_min, aabb.y_max)
    return [(x, y) for y in ys for x in xs]


def tile_texture(image: np.ndarray) -> float:
    """Patternedness proxy: highpass grain/structure std (higher → more content)."""
    return highpass_std(image)


def estimate_borders(
    samples: Sequence[tuple[float, float, float]],
    *,
    texture_frac: float = 0.35,
    min_patterned: int = 1,
    expand_m: float = 0.0,
) -> StageAABB | None:
    """Estimate sample AABB from ``(stage_x, stage_y, texture)`` overview samples.

    Patterned tiles are those with texture ≥ ``texture_frac`` of the max texture
    among samples (relative threshold — works across SNR settings).

    ``expand_m`` grows the AABB (e.g. half-HFW when a small die sits in one FOV).
    """
    if not samples:
        return None
    textures = np.asarray([t for _, _, t in samples], dtype=np.float64)
    peak = float(np.max(textures))
    if peak <= 0:
        return None
    thr = peak * float(texture_frac)
    patterned = [(x, y) for x, y, t in samples if t >= thr]
    if len(patterned) < min_patterned:
        return None
    xs = [p[0] for p in patterned]
    ys = [p[1] for p in patterned]
    pad = float(expand_m)
    return StageAABB(
        x_min=float(min(xs)) - pad,
        x_max=float(max(xs)) + pad,
        y_min=float(min(ys)) - pad,
        y_max=float(max(ys)) + pad,
    )


def estimate_die_pitch(
    image: np.ndarray,
    pixel_m: float,
    *,
    min_pitch_m: float = 2.0e-6,
    max_pitch_m: float = 200.0e-6,
    min_peak_ratio: float = 0.08,
) -> LatticeEstimate:
    """Estimate die-repeat pitch via 2D autocorrelation (FFT) on a mid-mag tile.

    Returns ``confident=False`` / null pitches when no clear off-origin peak.
    """
    if pixel_m <= 0:
        raise ValueError("pixel_m must be positive")
    img = np.asarray(image, dtype=np.float64)
    if img.ndim != 2 or min(img.shape) < 16:
        return LatticeEstimate(
            None,
            None,
            0.0,
            0.0,
            False,
            note="image too small for pitch",
        )

    # Contrast-normalize; zero-mean for autocorrelation.
    med = float(np.median(img))
    work = img - med
    std = float(np.std(work))
    if std < 1e-9:
        return LatticeEstimate(
            None, None, 0.0, 0.0, False, note="flat tile — pitch_uncertain"
        )
    work = work / std

    # Autocorrelation via FFT (Wiener–Khinchin).
    f = np.fft.rfft2(work)
    ac = np.fft.irfft2(f * np.conjugate(f), s=work.shape)
    ac = np.fft.fftshift(ac)
    ac = ac / (float(np.max(ac)) + 1e-12)

    h, w = ac.shape
    cy, cx = h // 2, w // 2
    # Suppress origin neighbourhood so we find the first lattice peak.
    min_px = max(2, int(round(min_pitch_m / pixel_m)))
    max_px_x = min(w // 2 - 1, int(round(max_pitch_m / pixel_m)))
    max_px_y = min(h // 2 - 1, int(round(max_pitch_m / pixel_m)))
    masked = ac.copy()
    y0, y1 = max(0, cy - min_px + 1), min(h, cy + min_px)
    x0, x1 = max(0, cx - min_px + 1), min(w, cx + min_px)
    masked[y0:y1, x0:x1] = 0.0

    px_x, ratio_x = _axis_peak_with_ratio(
        masked, cy, cx, axis="x", max_px=max_px_x, min_px=min_px
    )
    px_y, ratio_y = _axis_peak_with_ratio(
        masked, cy, cx, axis="y", max_px=max_px_y, min_px=min_px
    )

    pitch_x_m = float(px_x) * pixel_m if px_x is not None else None
    pitch_y_m = float(px_y) * pixel_m if px_y is not None else None
    confident = (
        pitch_x_m is not None
        and pitch_y_m is not None
        and ratio_x >= min_peak_ratio
        and ratio_y >= min_peak_ratio
    )
    note = ""
    if not confident:
        note = "pitch_uncertain"
        if pitch_x_m is None and pitch_y_m is None:
            note = "no autocorrelation peak — pitch_uncertain"
    return LatticeEstimate(
        pitch_x_m=pitch_x_m,
        pitch_y_m=pitch_y_m,
        origin_x_m=0.0,
        origin_y_m=0.0,
        confident=confident,
        note=note,
    )


def _axis_peak_with_ratio(
    ac: np.ndarray,
    cy: int,
    cx: int,
    *,
    axis: str,
    max_px: int,
    min_px: int,
) -> tuple[int | None, float]:
    """Return the strongest lag peak (local max) along one axis."""
    if max_px < min_px:
        return None, 0.0
    values: list[tuple[int, float]] = []
    if axis == "x":
        for i in range(min_px, max_px + 1):
            if cx + i >= ac.shape[1]:
                break
            values.append((i, float(ac[cy, cx + i])))
    else:
        for i in range(min_px, max_px + 1):
            if cy + i >= ac.shape[0]:
                break
            values.append((i, float(ac[cy + i, cx])))
    if not values:
        return None, 0.0
    # Score local maxima only (avoids picking a shoulder of the origin lobe).
    peaks: list[tuple[int, float]] = []
    for idx, (i, v) in enumerate(values):
        left = values[idx - 1][1] if idx > 0 else -1.0
        right = values[idx + 1][1] if idx + 1 < len(values) else -1.0
        if v >= left and v >= right and v > 0:
            peaks.append((i, v))
    if not peaks:
        return None, 0.0
    best_i, best_v = max(peaks, key=lambda t: t[1])
    return best_i, best_v


def score_tile_anomalies(
    image: np.ndarray,
    *,
    bright_z: float = 4.0,
    dark_z: float = 4.0,
) -> tuple[float, list[str], dict[str, Any]]:
    """Classical bright/dark outlier score vs tile median (MAD z).

    Returns ``(score, labels, detail)``. Score is max |z| of the strongest
    outlier class present; 0 if none.
    """
    img = np.asarray(image, dtype=np.float64)
    med = float(np.median(img))
    mad = float(np.median(np.abs(img - med))) + 1e-6
    scale = 1.4826 * mad
    zmap = (img - med) / scale
    z_hi = float(np.max(zmap))
    z_lo = float(np.min(zmap))
    labels: list[str] = []
    score = 0.0
    detail: dict[str, Any] = {"z_hi": z_hi, "z_lo": z_lo, "median": med}
    if z_hi >= bright_z:
        labels.append("bright_blob")
        score = max(score, z_hi)
        ys, xs = np.where(zmap >= bright_z)
        detail["bright_centroid"] = [float(ys.mean()), float(xs.mean())]
        detail["bright_n"] = int(ys.size)
    if z_lo <= -dark_z:
        labels.append("dark_void")
        score = max(score, abs(z_lo))
        ys, xs = np.where(zmap <= -dark_z)
        detail["dark_centroid"] = [float(ys.mean()), float(xs.mean())]
        detail["dark_n"] = int(ys.size)
    if labels:
        labels.insert(0, "anomaly")
    return score, labels, detail


def lattice_centres(
    borders: StageAABB,
    lattice: LatticeEstimate,
    *,
    max_points: int = 64,
) -> list[tuple[float, float]]:
    """Stage centres on the estimated die lattice inside ``borders``."""
    if (
        not lattice.confident
        or lattice.pitch_x_m is None
        or lattice.pitch_y_m is None
        or lattice.pitch_x_m <= 0
        or lattice.pitch_y_m <= 0
    ):
        return []
    px, py = lattice.pitch_x_m, lattice.pitch_y_m
    ox, oy = lattice.origin_x_m, lattice.origin_y_m
    # Snap origin into AABB then walk.
    x0 = borders.x_min + ((ox - borders.x_min) % px)
    y0 = borders.y_min + ((oy - borders.y_min) % py)
    pts: list[tuple[float, float]] = []
    y = y0
    while y <= borders.y_max + 1e-15:
        x = x0
        while x <= borders.x_max + 1e-15:
            if borders.contains(x, y):
                pts.append((float(x), float(y)))
                if len(pts) >= max_points:
                    return pts
            x += px
        y += py
    return pts


def tile_filename(
    index: int,
    *,
    mag: float,
    stage_x: float,
    stage_y: float,
    phase: str,
    hv: float | None = None,
    detector: str | None = None,
) -> str:
    """Stable PNG name for a tile."""
    parts = [
        f"t{index:04d}_{phase}_mag{int(round(mag))}",
    ]
    if hv is not None:
        parts.append(f"hv{int(round(hv))}")
    if detector:
        parts.append(str(detector))
    parts.append(f"x{stage_x:+.6e}_y{stage_y:+.6e}")
    return "_".join(parts) + ".png"


def ladder_shot_key(
    stage_x: float,
    stage_y: float,
    mag: float,
    hv: float,
    detector: str,
    *,
    round_m: float = STAGE_KEY_ROUND_M,
) -> tuple[float, float, float, float, str]:
    """Dedup key: stage rounded to 1 µm, mag, hv, detector."""
    return (
        round(float(stage_x) / round_m) * round_m,
        round(float(stage_y) / round_m) * round_m,
        float(mag),
        float(hv),
        str(detector).lower(),
    )


def parse_ladder_mags(csv: str | Sequence[float]) -> tuple[float, ...]:
    if isinstance(csv, str):
        vals = [float(x.strip()) for x in csv.split(",") if x.strip()]
    else:
        vals = [float(x) for x in csv]
    if not vals:
        raise ValueError("ladder mags must be non-empty")
    return tuple(vals)


def parse_ladder_hv(csv: str | Sequence[tuple[float, str]]) -> tuple[tuple[float, str], ...]:
    """Parse ``15000:etd,5000:etd,15000:bse`` or a sequence of pairs."""
    if isinstance(csv, str):
        out: list[tuple[float, str]] = []
        for part in csv.split(","):
            part = part.strip()
            if not part:
                continue
            if ":" not in part:
                raise ValueError(f"ladder HV entry needs hv:detector, got {part!r}")
            hv_s, det = part.split(":", 1)
            out.append((float(hv_s), det.strip().lower()))
        if not out:
            raise ValueError("ladder HV must be non-empty")
        return tuple(out)
    return tuple((float(h), str(d).lower()) for h, d in csv)


def plan_ladder_shots(
    hotspots: Sequence[tuple[float, float, float, str]],
    *,
    mags: Sequence[float] = DEFAULT_LADDER_MAGS,
    hv_sets: Sequence[tuple[float, str]] = DEFAULT_LADDER_HV,
    full_ladder_n: int = DEFAULT_FULL_LADDER_HOTSPOTS,
    survey_hv: float = DEFAULT_SURVEY_HV,
    survey_detector: str = DEFAULT_SURVEY_DETECTOR,
    already: Iterable[tuple[float, float, float, float, str]] | None = None,
) -> list[LadderShot]:
    """Plan mag×HV acquires for scored hotspots ``(score, x, y, tag)``.

    Top ``full_ladder_n`` by score get the full HV set; others get mag-only
    at survey HV/detector. Skips keys present in ``already``.
    """
    have = set(already or ())
    ranked = sorted(hotspots, key=lambda t: t[0], reverse=True)
    shots: list[LadderShot] = []
    for i, (_score, sx, sy, tag) in enumerate(ranked):
        full = i < int(full_ladder_n)
        beam_sets = list(hv_sets) if full else [(survey_hv, survey_detector)]
        for mag in mags:
            for hv, det in beam_sets:
                shot = LadderShot(
                    stage_x=float(sx),
                    stage_y=float(sy),
                    mag=float(mag),
                    hv=float(hv),
                    detector=str(det).lower(),
                    full_hv=full,
                    tag=tag,
                )
                if shot.key() in have:
                    continue
                have.add(shot.key())
                shots.append(shot)
    return shots


def build_overview_montage(
    tile_images: Sequence[np.ndarray],
    positions: Sequence[tuple[float, float]],
    *,
    thumb: int = 64,
    tile_indices: Sequence[int] | None = None,
) -> tuple[np.ndarray | None, dict[str, Any] | None]:
    """Downscaled montage + ``overview_meta`` for click→stage mapping.

    Placement follows twin SEM geometry: image left/top = +stage X/Y, so
    higher ``stage_x`` tiles sit to the **left** and higher ``stage_y`` to the
    **top** of the montage (otherwise seams look discontinuous).

    Returns ``(canvas, meta)``; either may be None if empty.
    """
    if not tile_images or len(tile_images) != len(positions):
        return None, None
    xs = sorted({round(p[0], 12) for p in positions})
    ys = sorted({round(p[1], 12) for p in positions})
    # SEM: +stage X toward image left → higher stage_x → smaller montage col.
    # SEM: +stage Y toward image top → higher stage_y → smaller montage row.
    xi = {x: (len(xs) - 1 - i) for i, x in enumerate(xs)}
    yi = {y: (len(ys) - 1 - i) for i, y in enumerate(ys)}
    cols, rows = len(xs), len(ys)
    canvas = np.zeros((rows * thumb, cols * thumb), dtype=np.uint16)
    cells: list[dict[str, Any]] = []
    indices = list(tile_indices) if tile_indices is not None else list(range(len(positions)))
    if len(indices) != len(positions):
        indices = list(range(len(positions)))
    for img, (x, y), tidx in zip(tile_images, positions, indices):
        r, c = yi[round(y, 12)], xi[round(x, 12)]
        small = _downsample(np.asarray(img), thumb, thumb)
        canvas[r * thumb : (r + 1) * thumb, c * thumb : (c + 1) * thumb] = small
        cells.append(
            {
                "row": int(r),
                "col": int(c),
                "stage_x": float(x),
                "stage_y": float(y),
                "tile_index": int(tidx),
            }
        )
    meta = {
        "thumb": int(thumb),
        "xs": [float(x) for x in xs],
        "ys": [float(y) for y in ys],
        "rows": int(rows),
        "cols": int(cols),
        "sem_stage_flip": True,
        "cells": cells,
    }
    return canvas, meta


def build_overview_stage_stitch(
    tiles: Sequence[dict[str, Any]],
    images: Sequence[np.ndarray],
    *,
    max_dim: int = 1024,
) -> tuple[np.ndarray | None, dict[str, Any] | None]:
    """Continuous stage-space overview (correct aspect, SEM X/Y flip).

    Each tile is pasted by its FOV footprint so the sidebar matches the mosaic
    viewer. Meta mode ``stage_stitch`` maps click pixels → stage directly.
    """
    if not tiles or len(tiles) != len(images):
        return None, None

    footprints: list[tuple[float, float, float, float, float, np.ndarray, dict[str, Any]]] = []
    for t, img in zip(tiles, images):
        arr = np.asarray(img)
        h, w = int(arr.shape[0]), int(arr.shape[1])
        pixel = float(t.get("pixel") or 0.0)
        hfw = float(t.get("hfw") or 0.0)
        if hfw <= 0 and pixel > 0:
            hfw = pixel * w
        if pixel <= 0 and hfw > 0:
            pixel = hfw / max(w, 1)
        if hfw <= 0 or pixel <= 0:
            continue
        half_x = hfw / 2.0
        half_y = (hfw * h / w) / 2.0
        sx = float(t["stage_x"])
        sy = float(t["stage_y"])
        footprints.append((sx, sy, half_x, half_y, float(t.get("mag") or 0.0), arr, t))
    if not footprints:
        return None, None

    x_min = min(sx - hx for sx, _sy, hx, _hy, _m, _a, _t in footprints)
    x_max = max(sx + hx for sx, _sy, hx, _hy, _m, _a, _t in footprints)
    y_min = min(sy - hy for _sx, sy, _hx, hy, _m, _a, _t in footprints)
    y_max = max(sy + hy for _sx, sy, _hx, hy, _m, _a, _t in footprints)
    span_x = max(x_max - x_min, 1e-12)
    span_y = max(y_max - y_min, 1e-12)
    if span_x >= span_y:
        width = int(max_dim)
        height = max(1, int(round(max_dim * span_y / span_x)))
    else:
        height = int(max_dim)
        width = max(1, int(round(max_dim * span_x / span_y)))
    m_per_px = span_x / width
    # Keep Y sampling consistent with X (small stretch OK).
    height = max(1, int(round(span_y / m_per_px)))

    canvas = np.zeros((height, width), dtype=np.float64)
    weight = np.zeros((height, width), dtype=np.float64)
    # Low mag first; higher mag / later writes win via weight reset region.
    ordered = sorted(footprints, key=lambda r: (r[4], r[0], r[1]))
    cells: list[dict[str, Any]] = []
    for sx, sy, half_x, half_y, mag, arr, t in ordered:
        # Image left/top = +stage → canvas col/row from stage max corner.
        left = (x_max - (sx + half_x)) / m_per_px
        top = (y_max - (sy + half_y)) / m_per_px
        tw = max(1, int(round((2 * half_x) / m_per_px)))
        th = max(1, int(round((2 * half_y) / m_per_px)))
        c0 = int(round(left))
        r0 = int(round(top))
        c1 = c0 + tw
        r1 = r0 + th
        # Clip to canvas.
        src = _downsample(arr, th, tw)
        rc0, cc0 = max(0, r0), max(0, c0)
        rc1, cc1 = min(height, r1), min(width, c1)
        if rc0 >= rc1 or cc0 >= cc1:
            continue
        sr0, sc0 = rc0 - r0, cc0 - c0
        patch = src[sr0 : sr0 + (rc1 - rc0), sc0 : sc0 + (cc1 - cc0)]
        # Overwrite (last / higher mag wins) for a crisp map.
        canvas[rc0:rc1, cc0:cc1] = patch.astype(np.float64)
        weight[rc0:rc1, cc0:cc1] = 1.0
        cells.append(
            {
                "stage_x": sx,
                "stage_y": sy,
                "tile_index": int(t.get("index") or 0),
                "mag": mag,
                "half_x": half_x,
                "half_y": half_y,
            }
        )

    if not np.any(weight > 0):
        return None, None
    out = np.clip(canvas, 0, 65535).astype(np.uint16)
    meta = {
        "mode": "stage_stitch",
        "width": int(width),
        "height": int(height),
        "x_min": float(x_min),
        "x_max": float(x_max),
        "y_min": float(y_min),
        "y_max": float(y_max),
        "m_per_px": float(m_per_px),
        "sem_stage_flip": True,
        "cells": cells,
        "thumb": None,
        "rows": None,
        "cols": None,
    }
    return out, meta


def rebuild_overview_from_run(
    run_dir: Path | str,
    *,
    phase: str | None = "hires",
    thumb: int = 96,
    max_dim: int = 1024,
) -> tuple[Path, dict[str, Any] | None]:
    """Rebuild ``overview.png`` + ``overview_meta`` from tiles on disk.

    Prefers ``phase`` tiles when present (e.g. mosaic hi-res); falls back to
    overview tiles. Uses a continuous stage-space stitch so the sidebar matches
    the scan. Updates ``map.json`` in place.
    """
    from PIL import Image

    from sem_hunt.imaging import save_png16

    run_dir = Path(run_dir)
    map_path = run_dir / "map.json"
    data = json.loads(map_path.read_text(encoding="utf-8"))
    tiles = list(data.get("tiles") or [])
    chosen = [t for t in tiles if phase and t.get("phase") == phase]
    if not chosen:
        chosen = [t for t in tiles if t.get("phase") in (None, "overview")]
    if not chosen:
        chosen = tiles
    images: list[np.ndarray] = []
    kept: list[dict[str, Any]] = []
    for t in chosen:
        path = run_dir / str(t.get("path") or "")
        if not path.is_file():
            continue
        images.append(np.asarray(Image.open(path)))
        kept.append(t)
    canvas, meta = build_overview_stage_stitch(kept, images, max_dim=max_dim)
    if canvas is None or meta is None:
        # Fallback to contact-sheet montage.
        positions = [(float(t["stage_x"]), float(t["stage_y"])) for t in kept]
        indices = [int(t.get("index") or 0) for t in kept]
        canvas, meta = build_overview_montage(
            images, positions, thumb=thumb, tile_indices=indices
        )
    if canvas is None or meta is None:
        return run_dir / "overview.png", data.get("overview_meta")
    out = run_dir / "overview.png"
    save_png16(out, canvas)
    data["overview_meta"] = meta
    map_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    return out, meta


def composite_overlapping_grid(
    images: Sequence[np.ndarray],
    positions: Sequence[tuple[float, float]],
    *,
    step_u_px: float,
    step_v_px: float,
    max_dim: int = 1400,
) -> tuple[np.ndarray | None, dict[str, Any] | None]:
    """Paste tiles on a grid using vision (or stage) overlap steps.

    Higher stage X sits to the left and higher stage Y to the top. ``step_u_px``
    is the full-resolution shift to the image-right neighbour. Overlaps are
    blended with a tent weight so a shared edge is not drawn twice.
    """
    if not images or len(images) != len(positions):
        return None, None
    step_u = float(step_u_px)
    step_v = float(step_v_px)
    if step_u <= 0 or step_v <= 0:
        return None, None
    xs = sorted({round(p[0], 12) for p in positions}, reverse=True)
    ys = sorted({round(p[1], 12) for p in positions}, reverse=True)
    sample = np.asarray(images[0])
    tile_h, tile_w = int(sample.shape[0]), int(sample.shape[1])
    cols, rows = len(xs), len(ys)
    full_w = int(round((cols - 1) * step_u + tile_w))
    full_h = int(round((rows - 1) * step_v + tile_h))
    if full_w <= 0 or full_h <= 0:
        return None, None
    canvas = np.zeros((full_h, full_w), dtype=np.float64)
    weight = np.zeros((full_h, full_w), dtype=np.float64)
    # Full weight in the tile interior. Only the outer edge fades, so an
    # overlap does not paint a bright cross through the field.
    feather = max(8, min(48, tile_w // 20, tile_h // 20))

    def _tent_axis(n: int) -> np.ndarray:
        ramp = np.linspace(0.15, 1.0, feather)
        axis = np.ones(n, dtype=np.float64)
        axis[:feather] = ramp
        axis[-feather:] = ramp[::-1]
        return axis

    tent = np.outer(_tent_axis(tile_h), _tent_axis(tile_w))
    xi = {x: i for i, x in enumerate(xs)}
    yi = {y: i for i, y in enumerate(ys)}
    for img, (x, y) in zip(images, positions):
        arr = np.asarray(img, dtype=np.float64)
        if arr.shape[0] != tile_h or arr.shape[1] != tile_w:
            arr = _downsample(arr, tile_h, tile_w).astype(np.float64)
        c = xi[round(x, 12)]
        r = yi[round(y, 12)]
        c0 = int(round(c * step_u))
        r0 = int(round(r * step_v))
        c1, r1 = min(full_w, c0 + tile_w), min(full_h, r0 + tile_h)
        if c0 >= c1 or r0 >= r1:
            continue
        patch = arr[: r1 - r0, : c1 - c0]
        wgt = tent[: r1 - r0, : c1 - c0]
        canvas[r0:r1, c0:c1] += patch * wgt
        weight[r0:r1, c0:c1] += wgt
    if not np.any(weight > 0):
        return None, None
    filled = weight > 0
    canvas[filled] /= weight[filled]
    out = np.clip(canvas, 0, 65535).astype(np.uint16)
    scale = 1.0
    if max(out.shape) > int(max_dim) > 0:
        scale = float(max_dim) / float(max(out.shape))
        nh = max(1, int(round(out.shape[0] * scale)))
        nw = max(1, int(round(out.shape[1] * scale)))
        out = _downsample(out, nh, nw)
    meta = {
        "mode": "vision_stitch",
        "step_u_px": step_u,
        "step_v_px": step_v,
        "tile_w": tile_w,
        "tile_h": tile_h,
        "rows": rows,
        "cols": cols,
        "sem_stage_flip": True,
        "scale": scale,
        "width": int(out.shape[1]),
        "height": int(out.shape[0]),
    }
    return out, meta


def _downsample(image: np.ndarray, th: int, tw: int) -> np.ndarray:
    img = np.asarray(image, dtype=np.float64)
    h, w = img.shape[:2]
    if th <= 0 or tw <= 0 or h <= 0 or w <= 0:
        return np.zeros((max(th, 1), max(tw, 1)), dtype=np.uint16)
    ys = (np.linspace(0, h - 1, th)).astype(int)
    xs = (np.linspace(0, w - 1, tw)).astype(int)
    return np.clip(img[ys][:, xs], 0, 65535).astype(np.uint16)


def select_pitch_tile(
    tiles: Iterable[TileRecord],
    borders: StageAABB | None,
) -> TileRecord | None:
    """Prefer a mid-mag tile inside borders with highest texture."""
    scored: list[TileRecord] = []
    for t in tiles:
        if borders is not None and not borders.contains(t.stage_x, t.stage_y):
            continue
        scored.append(t)
    if not scored:
        scored = list(tiles)
    if not scored:
        return None
    return max(scored, key=lambda t: (t.texture or 0.0, -abs(t.mag - 400.0)))
