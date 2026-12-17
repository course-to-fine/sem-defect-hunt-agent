"""Answer estimators for the shared measurement loop.

Locate submits the stage readback. Length submits an edge span times the
measure frame's pixel size. Angle submits atan(run / briefing height).
A vision half-width is not an input.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np

from sem_hunt.task_profile import KeepRule, profile_for
from sem_hunt.tasks import AnswerKind, get_task

# Full SEM frames are 1024 wide. A shorter offline frame cannot hold two
# 32 px margins and a span, so the margin shrinks only in that case.
EDGE_MARGIN_PX = 32
MIN_EDGE_SIGMA_PX = 1.0
# Briefing figure for try-hunt-cone-angle. Not measured from the image.
PILLAR_HEIGHT_M = 0.6e-6
LOCATE_MIN_EXTENT_PX = 15.0
SEARCH_MAG = 200.0
MEASURE_DWELL_S = 5.0e-6
SHORT_STACK_FRAMES = 4


def contract_for(task_id: str) -> str:
    """``locate``, ``length``, or ``angle`` from the task's answer fields."""
    spec = get_task(task_id)
    if spec.kind is AnswerKind.LOCATE:
        return "locate"
    if spec.units == "rad":
        return "angle"
    return "length"


def length_axis(task_id: str) -> str:
    """``u`` for a square side (vertical edges). ``v`` for a particle diameter."""
    if profile_for(task_id).keep_rule is KeepRule.ANOMALOUS_SQUARE:
        return "u"
    return "v"


def axis_margin(n_px: int) -> int:
    n = int(n_px)
    if n >= 2 * EDGE_MARGIN_PX + 16:
        return EDGE_MARGIN_PX
    return max(2, n // 8)


def combine_inverse_variance(
    values: list[float] | tuple[float, ...],
    errors: list[float] | tuple[float, ...],
) -> tuple[float, float] | None:
    """Inverse-variance mean and its standard error.

    Pairs with a non-positive or non-finite error are dropped. One remaining
    pair returns that value and its error.
    """
    pairs: list[tuple[float, float]] = []
    for value, error in zip(values, errors):
        v = float(value)
        e = float(error)
        if math.isfinite(v) and math.isfinite(e) and e > 0.0:
            pairs.append((v, e))
    if not pairs:
        return None
    weights = [1.0 / (e * e) for _v, e in pairs]
    total = float(sum(weights))
    mean = float(sum(w * v for w, (v, _e) in zip(weights, pairs)) / total)
    return mean, math.sqrt(1.0 / total)


def combine_span_repeats(
    values: list[float] | tuple[float, ...],
    errors: list[float] | tuple[float, ...],
    *,
    pixel_m: float,
) -> tuple[float, float] | None:
    """One length from repeated spans of the same edge.

    The inverse-variance mean is the value. Repeats of one edge are not
    independent pixels, so the error does not shrink below one pixel, and
    the scatter of the spans widens it when the planes disagree.
    """
    combined = combine_inverse_variance(values, errors)
    if combined is None or not math.isfinite(pixel_m) or pixel_m == 0.0:
        return None
    value, formal = combined
    finite = [float(v) for v in values if math.isfinite(float(v))]
    scatter = float(np.std(finite, ddof=1)) if len(finite) >= 2 else 0.0
    return value, max(formal, scatter, abs(float(pixel_m)))


def tolerance_px(tolerance: float, span_px: float) -> float:
    """Pixels of edge error that equal a relative tolerance at this span."""
    return abs(float(tolerance)) * abs(float(span_px))


@dataclass(frozen=True)
class EdgeFit:
    edge_a: float
    edge_b: float
    sigma_px: float
    axis: str
    pixel_m: float
    mag: float
    n_px: int
    clipped: bool
    filled: bool

    @property
    def span_px(self) -> float:
        return abs(self.edge_b - self.edge_a)

    @property
    def value_m(self) -> float:
        return self.span_px * abs(self.pixel_m)

    def uncertainty_px(self) -> float:
        return max(float(self.sigma_px), MIN_EDGE_SIGMA_PX)

    def error_m(self) -> float:
        """Length error in metres. At least one pixel."""
        return self.uncertainty_px() * abs(self.pixel_m)

    def beats(self, tolerance: float) -> bool:
        allowance = tolerance_px(tolerance, self.span_px)
        return allowance > 0.0 and self.uncertainty_px() < allowance

    def as_dict(self, *, tolerance: float, frame: str) -> dict[str, Any]:
        span = self.span_px
        payload: dict[str, Any] = {
            "estimator": "edge_fit",
            "axis": self.axis,
            "pixel_m": float(self.pixel_m),
            "mag": float(self.mag),
            "span_px": span,
            "sigma_px": float(self.sigma_px),
            "tolerance_px": tolerance_px(tolerance, span),
            "clipped": self.clipped,
            "filled": self.filled,
            "frame": frame,
            "value": self.value_m,
            "error_m": self.error_m(),
        }
        if self.axis == "u":
            payload["edge_u0"] = float(min(self.edge_a, self.edge_b))
            payload["edge_u1"] = float(max(self.edge_a, self.edge_b))
        else:
            payload["edge_v0"] = float(min(self.edge_a, self.edge_b))
            payload["edge_v1"] = float(max(self.edge_a, self.edge_b))
        return payload


@dataclass(frozen=True)
class AngleFit:
    run_px: float
    sigma_px: float
    pixel_m: float
    mag: float
    n_px: int
    separable: bool
    clipped: bool
    edge_v0: float
    edge_v1: float

    @property
    def run_m(self) -> float:
        return abs(self.run_px) * abs(self.pixel_m)

    @property
    def value_rad(self) -> float:
        return math.atan(self.run_m / PILLAR_HEIGHT_M)

    def error_rad(self) -> float:
        """Absolute angle error from at least one pixel of run error."""
        run_m = self.run_m
        if run_m <= 0.0 or not self.separable:
            return math.inf
        sigma_m = max(float(self.sigma_px), MIN_EDGE_SIGMA_PX) * abs(self.pixel_m)
        # d(atan(r/h))/dr = h / (h^2 + r^2)
        dtheta = PILLAR_HEIGHT_M / (PILLAR_HEIGHT_M**2 + run_m**2)
        return abs(dtheta * sigma_m)

    def uncertainty_ratio(self) -> float:
        """``δθ / θ`` from at least one pixel of run error."""
        theta = abs(self.value_rad)
        err = self.error_rad()
        if theta <= 0.0 or math.isinf(err):
            return math.inf
        return err / theta

    def beats(self, tolerance: float) -> bool:
        return self.separable and not self.clipped and self.uncertainty_ratio() < float(tolerance)

    def as_dict(self, *, tolerance: float, frame: str) -> dict[str, Any]:
        return {
            "estimator": "angle",
            "pixel_m": float(self.pixel_m),
            "mag": float(self.mag),
            "run_px": float(self.run_px),
            "sigma_px": float(self.sigma_px),
            "height_m": PILLAR_HEIGHT_M,
            "edge_v0": float(self.edge_v0),
            "edge_v1": float(self.edge_v1),
            "separable": self.separable,
            "clipped": self.clipped,
            "uncertainty_ratio": self.uncertainty_ratio(),
            "tolerance": float(tolerance),
            "frame": frame,
            "value": self.value_rad if self.separable else None,
            "error_rad": None if not self.separable else self.error_rad(),
        }


def _subpixel(grad: np.ndarray, index: int) -> float:
    """Parabola peak on a discrete derivative sample. Position is in pixels."""
    i = int(index)
    if i <= 0 or i >= grad.size - 1:
        return float(i) + 0.5
    y0, y1, y2 = float(grad[i - 1]), float(grad[i]), float(grad[i + 1])
    denom = y0 - 2.0 * y1 + y2
    shift = 0.0 if abs(denom) < 1e-12 else 0.5 * (y0 - y2) / denom
    shift = min(max(shift, -0.5), 0.5)
    return float(i) + 0.5 + shift


def _smooth(profile: np.ndarray) -> np.ndarray:
    kernel = np.array([1.0, 2.0, 1.0]) / 4.0
    return np.convolve(np.asarray(profile, dtype=np.float64), kernel, mode="same")


def _band_profiles(gray: np.ndarray, axis: str) -> list[np.ndarray]:
    """Thin cuts through the centre so a small centred feature is not median-ed away."""
    image = np.asarray(gray, dtype=np.float64)
    if image.ndim != 2 or image.size < 16:
        return []
    height, width = image.shape
    if axis == "u":
        mid = height // 2
        indices = [mid]
        indices.extend(i for i in (mid - 1, mid + 1, mid - 2, mid + 2) if 0 <= i < height)
        return [np.asarray(image[i, :], dtype=np.float64) for i in indices if width >= 8]
    mid = width // 2
    indices = [mid]
    indices.extend(i for i in (mid - 1, mid + 1, mid - 2, mid + 2) if 0 <= i < width)
    return [np.asarray(image[:, i], dtype=np.float64) for i in indices if height >= 8]


def _edge_profiles(gray: np.ndarray, axis: str) -> list[np.ndarray]:
    """Short averages through the centre.

    One noisy row hides a small square between brighter pillars. A few-row
    mean keeps that square's step and still samples more than one cut.
    """
    image = np.asarray(gray, dtype=np.float64)
    if image.ndim != 2 or min(image.shape) < 8:
        return []
    height, width = image.shape
    if axis == "u":
        length, mid = height, height // 2
        sl = lambda lo, hi: np.mean(image[lo:hi, :], axis=0)
    else:
        length, mid = width, width // 2
        # Profile runs down the rows. ``axis=1`` averages the column band.
        sl = lambda lo, hi: np.mean(image[:, lo:hi], axis=1)
    half = 8
    profiles: list[np.ndarray] = []
    # Stay near the centre cut. A round particle's chord shrinks quickly
    # off axis, and that geometric spread is not edge noise.
    for offset in (0, -4, 4):
        centre = mid + offset
        lo, hi = centre - half, centre + half + 1
        if lo < 0 or hi > length:
            continue
        profiles.append(np.asarray(sl(lo, hi), dtype=np.float64))
    if not profiles:
        if axis == "u":
            profiles.append(np.asarray(image[mid, :], dtype=np.float64))
        else:
            profiles.append(np.asarray(image[:, mid], dtype=np.float64))
    return profiles


def _cross(level_before: float, level_after: float, index: int, threshold: float) -> float:
    span = level_after - level_before
    if abs(span) < 1e-12:
        return float(index)
    t = (threshold - level_before) / span
    return float(index) + min(max(t, 0.0), 1.0)


def _two_edges(profile: np.ndarray) -> tuple[float, float] | None:
    """Walk out from the centre to the film on each side.

    The unetched square is a plateau. Pillars elsewhere in the frame are
    brighter, and grain inside the plateau is a smaller step. The edges are
    the first drop from the centre level to the film, not the strongest
    gradient in the frame.
    """
    window = min(15, max(3, profile.size // 16))
    kernel = np.ones(window, dtype=np.float64) / float(window)
    smooth = np.convolve(np.asarray(profile, dtype=np.float64), kernel, mode="same")
    n = int(smooth.size)
    if n < 8:
        return None
    centre = n // 2
    # A few pixels, not a wide window: a small square must set the centre
    # level, and a wide median would report the film around it.
    half = 2
    centre_level = float(np.median(smooth[max(0, centre - half) : centre + half + 1]))

    def _side(step: int) -> float:
        if step < 0:
            side = smooth[:centre]
            border = 0.0
        else:
            side = smooth[centre:]
            border = float(n - 1)
        if side.size < 2:
            return border
        # The film is the darker of the half and the outer margin. A thin
        # margin is invisible to a percentile of the half, and a pillar in the
        # corner is brighter than the film beside the square.
        film_side = float(np.percentile(side, 10))
        outer_n = min(80, int(side.size))
        outer = side[:outer_n] if step < 0 else side[-outer_n:]
        film = min(film_side, float(np.percentile(outer, 20)))
        drop = centre_level - film
        if drop <= 0.0:
            return border
        # A brightness pedestal makes the film step a small fraction of the
        # absolute level. Compare it with the grain, not with that pedestal.
        window = smooth[max(0, centre - half) : centre + half + 1]
        mad = float(np.median(np.abs(window - centre_level))) + 1.0
        if drop < max(8.0 * mad, 200.0):
            return border
        threshold = centre_level - 0.5 * drop
        previous = centre
        indices = range(centre - 1, -1, -1) if step < 0 else range(centre + 1, n)
        for index in indices:
            if float(smooth[index]) < threshold:
                return _cross(float(smooth[previous]), float(smooth[index]), previous, threshold)
            previous = index
        return border

    left, right = _side(-1), _side(1)
    if right - left < 2.0:
        return None
    return left, right


def _object_touches_border(profile: np.ndarray) -> bool:
    smooth = _smooth(profile)
    centre = float(smooth[smooth.size // 2])
    thr = 0.5 * (float(np.min(smooth)) + float(np.max(smooth)))
    bright = centre >= thr
    inside = smooth >= thr if bright else smooth <= thr
    return bool(inside[0] or inside[-1])


def fit_span_along(
    gray: np.ndarray,
    *,
    angle_rad: float,
    pixel_m: float,
    mag: float,
) -> EdgeFit | None:
    """Span along a scan-rotated edge normal. Length is pixels times ``pixel_m``.

    ``angle_rad`` is the scan rotation. At 0 the normal is the column axis.
    This does not convert pixels to stage.
    """
    image = np.asarray(gray, dtype=np.float64)
    if image.ndim != 2 or image.size < 16:
        return None
    height, width = int(image.shape[0]), int(image.shape[1])
    yy, xx = np.indices(image.shape)
    cx = (width - 1) / 2.0
    cy = (height - 1) / 2.0
    coord = (xx - cx) * math.cos(float(angle_rad)) + (yy - cy) * math.sin(float(angle_rad))
    t0 = float(coord.min())
    t1 = float(coord.max())
    span = t1 - t0
    if span < 8.0:
        return None
    bins = max(8, int(round(span)) + 1)
    scale = span / float(bins - 1)
    index = np.clip(np.rint((coord - t0) / scale).astype(np.int64), 0, bins - 1)
    flat = image.ravel()
    binned = index.ravel()
    total = np.zeros(bins, dtype=np.float64)
    counts = np.zeros(bins, dtype=np.float64)
    np.add.at(total, binned, flat)
    np.add.at(counts, binned, 1.0)
    good = counts > 0.0
    profile = np.full(bins, float(np.median(image)))
    profile[good] = total[good] / counts[good]
    pair = _two_edges(profile)
    if pair is None:
        return None
    left, right = pair
    return EdgeFit(
        edge_a=float(left) * scale,
        edge_b=float(right) * scale,
        sigma_px=MIN_EDGE_SIGMA_PX,
        axis="u",
        pixel_m=float(pixel_m),
        mag=float(mag),
        n_px=bins,
        clipped=bool(_object_touches_border(profile)),
        filled=False,
    )


def fit_edges(
    gray: np.ndarray,
    *,
    axis: str,
    pixel_m: float,
    mag: float,
) -> EdgeFit | None:
    """1D edge pair on ``axis``. ``u`` is a horizontal span (vertical edges)."""
    if axis not in ("u", "v"):
        raise ValueError(f"axis must be 'u' or 'v', got {axis!r}")
    profiles = _edge_profiles(gray, axis)
    if not profiles:
        return None
    fitted: list[tuple[float, float]] = []
    for profile in profiles:
        pair = _two_edges(profile)
        if pair is not None:
            fitted.append(pair)
    if not fitted:
        return None
    edge_a = float(np.median([p[0] for p in fitted]))
    edge_b = float(np.median([p[1] for p in fitted]))
    if len(fitted) >= 2:
        sigma = float(
            np.std([(p[1] - p[0]) for p in fitted], ddof=1)
        )
    else:
        sigma = MIN_EDGE_SIGMA_PX
    n_px = int(profiles[0].size)
    margin = axis_margin(n_px)
    lo, hi = float(margin), float(n_px - 1 - margin)
    left, right = min(edge_a, edge_b), max(edge_a, edge_b)
    clipped = bool(_object_touches_border(profiles[0]) or left < lo or right > hi)
    # Filled: both edges sit just inside the margin, so another raise would clip.
    leftover = min(left, float(n_px - 1) - right)
    filled = (not clipped) and leftover <= float(margin) + 12.0
    return EdgeFit(
        edge_a=left,
        edge_b=right,
        sigma_px=sigma,
        axis=axis,
        pixel_m=float(pixel_m),
        mag=float(mag),
        n_px=n_px,
        clipped=clipped,
        filled=filled,
    )


def _wall_is_brighter(profile: np.ndarray, peaks: list[float]) -> bool:
    """A pillar transect is wall, darker core, wall — not four noise peaks."""
    a, b, c, d = (int(round(p)) for p in (peaks[0], peaks[1], peaks[-2], peaks[-1]))
    a, d = max(0, a), min(profile.size - 1, d)

    def mean(i: int, j: int) -> float:
        lo, hi = min(i, j), max(i, j)
        hi = min(profile.size, max(lo + 1, hi))
        return float(np.mean(profile[lo:hi]))

    wall = 0.5 * (mean(a, b) + mean(c, d))
    core = mean(b, c)
    outside = 0.5 * (
        float(np.mean(profile[: max(1, a)]))
        + float(np.mean(profile[min(profile.size - 1, d + 1) :]))
    )
    return wall > core and wall > outside + 0.15 * abs(wall)


def _gradient_peaks(profile: np.ndarray) -> list[float]:
    smooth = _smooth(profile)
    grad = np.diff(smooth)
    if grad.size < 6:
        return []
    mag = np.abs(grad)
    scale = float(np.max(mag))
    if scale <= 0.0:
        return []
    floor = max(3.0 * float(np.median(mag)), 0.25 * scale)
    peaks: list[float] = []
    for i in range(2, mag.size - 2):
        if mag[i] >= floor and mag[i] >= mag[i - 1] and mag[i] >= mag[i + 1]:
            peaks.append(_subpixel(grad, i))
    return peaks


def fit_sidewall(
    gray: np.ndarray,
    *,
    pixel_m: float,
    mag: float,
) -> AngleFit | None:
    """Sidewall run along a vertical transect: outer rim minus inner rim.

    Four edge crossings (outer, inner, inner, outer) mean the rims are
    separable. Two crossings are the outline only, and the run is refused.
    """
    profiles = _band_profiles(gray, "v")
    if not profiles:
        return None
    runs: list[float] = []
    outers: list[tuple[float, float]] = []
    for profile in profiles:
        peaks = _gradient_peaks(profile)
        if len(peaks) < 4:
            continue
        peaks = sorted(peaks)
        if not _wall_is_brighter(profile, peaks):
            continue
        # Walls are the two outer gaps of a four-edge transect.
        top = peaks[1] - peaks[0]
        bottom = peaks[-1] - peaks[-2]
        if top <= 1.0 or bottom <= 1.0:
            continue
        runs.append(0.5 * (top + bottom))
        outers.append((peaks[0], peaks[-1]))
    n_px = int(profiles[0].size)
    margin = axis_margin(n_px)
    if not runs:
        return AngleFit(
            run_px=0.0,
            sigma_px=MIN_EDGE_SIGMA_PX,
            pixel_m=float(pixel_m),
            mag=float(mag),
            n_px=n_px,
            separable=False,
            clipped=False,
            edge_v0=0.0,
            edge_v1=0.0,
        )
    run = float(np.median(runs))
    sigma = float(np.std(runs, ddof=1)) if len(runs) >= 2 else MIN_EDGE_SIGMA_PX
    edge_v0 = float(np.median([p[0] for p in outers]))
    edge_v1 = float(np.median([p[1] for p in outers]))
    lo, hi = float(margin), float(n_px - 1 - margin)
    # Clipped means a rim is inside the margin. The core is darker than the
    # wall, so a bright-object border test would call the background the object.
    clipped = edge_v0 < lo or edge_v1 > hi
    return AngleFit(
        run_px=run,
        sigma_px=sigma,
        pixel_m=float(pixel_m),
        mag=float(mag),
        n_px=n_px,
        separable=True,
        clipped=clipped,
        edge_v0=edge_v0,
        edge_v1=edge_v1,
    )


def mag_for_span(*, mag: float, span_px: float, n_px: int) -> float | None:
    """Magnification that puts ``span_px`` on the axis down to the margin.

    ``None`` when the span is already at that size or is not usable.
    """
    if span_px <= 1.0 or mag <= 0.0 or n_px < 8:
        return None
    margin = axis_margin(n_px)
    # Aim a few pixels inside the margin so a one-step jump does not clip.
    target = float(n_px - 1 - 2 * (margin + 4))
    if target <= 1.0:
        return None
    if span_px > target * 1.02 or span_px < target * 0.92:
        return float(mag) * target / float(span_px)
    return None


def mag_for_half(*, mag: float, span_px: float, n_px: int) -> float:
    """Next magnification that puts ``span_px`` near half the frame, above ``mag``.

    A result equal to ``mag`` is not a mid zoom: pixel size would not change.
    """
    if mag <= 0.0:
        return 800.0
    target = 0.5 * float(max(n_px - 1, 2))
    if span_px <= 1.0:
        return float(mag) * 4.0
    nxt = float(mag) * target / float(span_px)
    if nxt < float(mag) * 1.2:
        nxt = float(mag) * 2.0
    return nxt


# Half the width. On a 4:3 frame that is the same crop as two-thirds of the
# height, so film remains above and below. Filling the width clips them.
SQUARE_FRAME_FRAC = 0.5
SQUARE_FRAME_BAND = 0.08


def mag_for_square_frame(
    *, mag: float, span_px: float, width: int, height: int
) -> float | None:
    """Magnification that puts a square across half the width.

    ``None`` when ``span_px`` is already within ``SQUARE_FRAME_BAND`` of that
    size. The result is below ``mag`` when the square is already too large.
    ``height`` is part of the frame size; the span is the horizontal axis.
    """
    wide = float(int(width))
    target = SQUARE_FRAME_FRAC * wide
    if span_px <= 1.0 or mag <= 0.0 or wide < 8.0 or int(height) < 8 or target <= 1.0:
        return None
    if abs(float(span_px) - target) <= SQUARE_FRAME_BAND * target:
        return None
    return float(mag) * target / float(span_px)


def next_square_mag(
    *,
    mag: float,
    span_px: float | None,
    clipped: bool,
    width: int,
    height: int,
) -> float | None:
    """Next magnification, or None when the span is already about half the width.

    A border flag does not override that stop. Doubling is for a missing fit,
    or a clipped fit that is still outside the band.
    """
    if (
        span_px is None
        or span_px <= 1.0
        or mag <= 0.0
        or int(width) < 8
        or int(height) < 8
    ):
        return float(mag) * 2.0 if mag > 0.0 else None
    aimed = mag_for_square_frame(
        mag=mag, span_px=float(span_px), width=int(width), height=int(height)
    )
    if aimed is None:
        return None
    if clipped:
        return float(mag) * 2.0
    return aimed


def mag_for_fine(*, mag: float, span_px: float, n_px: int) -> float:
    """Magnification that fills the axis to the margin, strictly above ``mag``."""
    if mag <= 0.0:
        return 1000.0
    nxt = mag_for_span(mag=mag, span_px=span_px, n_px=n_px)
    if nxt is not None and nxt > float(mag) * 1.05:
        return float(nxt)
    margin = axis_margin(n_px)
    target = float(n_px - 1 - 2 * (margin + 4))
    if span_px > 1.0 and target > 1.0:
        forced = float(mag) * target / float(span_px)
        if forced > float(mag) * 1.05:
            return forced
    return float(mag) * 1.5


def feature_mask(gray: np.ndarray) -> np.ndarray:
    """Pixels that sit well off the frame median. Bright or dark."""
    image = np.asarray(gray, dtype=np.float64)
    med = float(np.median(image))
    mad = float(np.median(np.abs(image - med))) + 1.0
    bright = image > med + 8.0 * mad
    dark = image < med - 8.0 * mad
    if int(bright.sum()) >= int(dark.sum()):
        return bright
    return dark


def feature_centre_and_extent(gray: np.ndarray) -> tuple[float, float, float] | None:
    """``(u, v, extent_px)`` of the off-median feature. ``None`` when absent.

    Extent is the diameter of the circle with the same area, which is the
    "≥15 px across" check without treating a vision radius as a length.
    """
    mask = feature_mask(gray)
    count = int(mask.sum())
    if count < LOCATE_MIN_EXTENT_PX:
        return None
    ys, xs = np.nonzero(mask)
    extent = 2.0 * math.sqrt(count / math.pi)
    return float(np.mean(xs)), float(np.mean(ys)), float(extent)


def etched_answer_from_square(
    hit: Mapping[str, Any],
    *,
    width: int,
    height: int,
    pixel_m: float,
) -> dict[str, float] | None:
    """Stage centre of a kept square box. The bright pillar mass is not used.

    ``stage_x`` / ``stage_y`` are the box centre in metres. Extent is twice
    ``radius_px``. ``offset_m`` is how far that box sits from the image centre.
    """
    if "stage_x" not in hit or "stage_y" not in hit:
        return None
    try:
        radius = float(hit.get("radius_px") or 0.0)
        pixel = abs(float(pixel_m))
    except (TypeError, ValueError):
        return None
    if radius <= 1.0 or pixel <= 0.0 or int(width) < 2 or int(height) < 2:
        return None
    u = float(hit.get("u") or 0.0)
    v = float(hit.get("v") or 0.0)
    offset_m = math.hypot(u - float(width) / 2.0, v - float(height) / 2.0) * pixel
    return {
        "x": float(hit["stage_x"]),
        "y": float(hit["stage_y"]),
        "extent_px": 2.0 * radius,
        "span_px": 2.0 * radius,
        "offset_m": float(offset_m),
        "error_m": pixel,
    }


def etched_may_zoom(offset_m: float | None, tolerance_m: float) -> bool:
    """True when the hole's distance from the image centre is inside tolerance.

    Arriving at the commanded stage is not that distance. This is not a
    half-width zoom.
    """
    if offset_m is None:
        return False
    try:
        return float(offset_m) <= float(tolerance_m)
    except (TypeError, ValueError):
        return False


def etched_may_raise_mag(
    span_px: float,
    *,
    texture_checked: bool,
    min_extent_px: float = LOCATE_MIN_EXTENT_PX,
) -> bool:
    """A provisional square may be magnified until it is large enough and checked.

    The raise is allowed while the span is still under ``min_extent_px``, or
    while the pillar-texture check has not been made. A checked square that
    is already that wide stays put.
    """
    try:
        span = float(span_px)
    except (TypeError, ValueError):
        return False
    if span < float(min_extent_px):
        return True
    return not bool(texture_checked)


def etched_verify_mag(
    *,
    mag: float,
    span_px: float,
    texture_checked: bool,
    min_extent_px: float = LOCATE_MIN_EXTENT_PX,
) -> float | None:
    """Next magnification for a provisional etched square.

    ``None`` once the square is at least ``min_extent_px`` across and the
    texture check has been made. A shorter square is brought up to that
    size. A square already that wide takes one doubling until texture is
    checked. The aim is never half the frame.
    """
    try:
        mag_f = float(mag)
        span = float(span_px)
    except (TypeError, ValueError):
        return None
    if mag_f <= 0.0 or span <= 1.0:
        return None
    if not etched_may_raise_mag(
        span, texture_checked=texture_checked, min_extent_px=min_extent_px
    ):
        return None
    if span < float(min_extent_px):
        return mag_f * float(min_extent_px) / span
    return mag_f * 2.0
