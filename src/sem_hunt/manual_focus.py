"""Manual focus / light stig sweeps — never ``autoFocus`` / ``autoStig``."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

import numpy as np

from sem_hunt.trace import TraceLogger

# Adversity-scale ranges (see adversity.py).
DEFAULT_FOCUS_COARSE_ABS = 0.8e-3  # ±0.8 mm around wd
DEFAULT_FOCUS_FINE_ABS = 0.15e-3
DEFAULT_STIG_ABS = 0.04
DEFAULT_SWEEP_DWELL = 0.5e-6
DEFAULT_BIN_PX = 4
# A sweep step replaces the parked setting only when it beats it by this many
# combined sigma. A flat or noisy curve therefore leaves focus where it was.
DEFAULT_GAIN_SIGMA = 4.0
# The independent-sample error understates the scatter of the cross-gradient
# score (neighbouring gradient products share pixels). Measured on blank
# sandbox frames at 1000x, 2026-12-16: score / uninflated sigma has std 1.8.
SIGMA_INFLATION = 2.0
# The peak fit uses the ladder points above this fraction of the top score.
PEAK_FRACTION = 0.5


class _FocusSession(Protocol):
    @property
    def actions_used(self) -> int: ...

    @property
    def time_s_used(self) -> float: ...

    def set(self, **controls: Any) -> None: ...

    def acquire(self) -> tuple[np.ndarray, Mapping[str, float]]: ...

    def get_controls(self) -> Mapping[str, Any]: ...


def laplacian_variance(gray: np.ndarray, *, roi_frac: float = 0.45) -> float:
    """Sharpness proxy: variance of a discrete Laplacian on a centre ROI."""
    a = np.asarray(gray, dtype=np.float64)
    if a.ndim != 2 or a.size < 16:
        return 0.0
    h, w = a.shape
    rf = min(max(float(roi_frac), 0.1), 1.0)
    rh, rw = max(4, int(h * rf)), max(4, int(w * rf))
    y0 = max(0, (h - rh) // 2)
    x0 = max(0, (w - rw) // 2)
    roi = a[y0 : y0 + rh, x0 : x0 + rw]
    # 3×3 Laplacian kernel via finite differences (no scipy).
    c = roi[1:-1, 1:-1]
    lap = (
        roi[0:-2, 1:-1]
        + roi[2:, 1:-1]
        + roi[1:-1, 0:-2]
        + roi[1:-1, 2:]
        - 4.0 * c
    )
    return float(np.var(lap))


def _centre_roi(a: np.ndarray, roi_frac: float) -> np.ndarray:
    h, w = a.shape
    rf = min(max(float(roi_frac), 0.1), 1.0)
    rh, rw = max(4, int(h * rf)), max(4, int(w * rf))
    y0 = max(0, (h - rh) // 2)
    x0 = max(0, (w - rw) // 2)
    return a[y0 : y0 + rh, x0 : x0 + rw]


def _bin_mean(a: np.ndarray, k: int) -> np.ndarray:
    h, w = a.shape
    k = max(1, min(int(k), h // 3, w // 3))
    if k <= 1:
        return a
    return a[: h // k * k, : w // k * k].reshape(h // k, k, w // k, k).mean(axis=(1, 3))


def cross_gradient_energy(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    *,
    roi_frac: float = 0.45,
    bin_px: int = DEFAULT_BIN_PX,
) -> tuple[float, float]:
    """Sharpness from two frames of one scene, with shot noise cancelled.

    Returns ``(score, sigma)``. The score is the mean product of the two
    frames' pixel gradients on a binned centre ROI. Scene edges appear in both
    frames and add; noise is independent between frames and averages to zero,
    so a featureless or defocused view scores about $0$ at any dwell.

    ``sigma`` is the acquisition noise of the score, not the spread of edge
    strength over the scene. The scene cancels in the difference of the two
    frames, which gives the gradient noise variance $n$. With mean squared
    scene gradient $g$ over $N$ products, the variance of the mean product is
    $(2 g n + n^2) / N$. The result is scaled by ``SIGMA_INFLATION``.

    Single-frame Laplacian variance has no such property: on a fast frame it
    measures the noise and is flat in focus.
    """
    a = np.asarray(frame_a, dtype=np.float64)
    b = np.asarray(frame_b, dtype=np.float64)
    if a.ndim != 2 or a.shape != b.shape or a.size < 16:
        return 0.0, 0.0
    a = _bin_mean(_centre_roi(a, roi_frac), bin_px)
    b = _bin_mean(_centre_roi(b, roi_frac), bin_px)
    if a.shape[0] < 2 or a.shape[1] < 2:
        return 0.0, 0.0
    ga = np.concatenate([(a[:, 1:] - a[:, :-1]).ravel(), (a[1:, :] - a[:-1, :]).ravel()])
    gb = np.concatenate([(b[:, 1:] - b[:, :-1]).ravel(), (b[1:, :] - b[:-1, :]).ravel()])
    mean_prod = float(np.mean(ga * gb))
    noise_var = 0.5 * float(np.mean((ga - gb) ** 2))
    var_mean = (2.0 * max(mean_prod, 0.0) * noise_var + noise_var**2) / float(ga.size)
    return 2.0 * mean_prod, SIGMA_INFLATION * 2.0 * float(np.sqrt(var_mean))


def is_significant(score: float, sigma: float, *, n_sigma: float = DEFAULT_GAIN_SIGMA) -> bool:
    """True when a cross-gradient score is resolved structure, not noise."""
    return float(score) > float(n_sigma) * float(sigma) and float(score) > 0.0


def focus_peak_centroid(
    points: Sequence[tuple[float, float]],
    *,
    fraction: float = PEAK_FRACTION,
) -> float | None:
    """Focus at the centroid of the score peak, or ``None`` without a peak.

    ``points`` are ``(focus, score)`` ladder samples at any spacing. The peak
    is the run of samples around the top score that stay above ``fraction`` of
    it. Averaging over that run locates the peak more closely than the single
    best sample, whose score differs from its neighbours by less than noise.
    """
    by_focus: dict[float, list[float]] = {}
    for focus, score in points:
        by_focus.setdefault(float(focus), []).append(float(score))
    if len(by_focus) < 3:
        return None
    f = np.array(sorted(by_focus))
    s = np.array([float(np.mean(by_focus[x])) for x in f])
    top = int(np.argmax(s))
    if s[top] <= 0.0:
        return None
    y = s - float(fraction) * s[top]
    lo = top
    while lo > 0 and y[lo - 1] > 0.0:
        lo -= 1
    hi = top
    while hi < len(f) - 1 and y[hi + 1] > 0.0:
        hi += 1
    # One sample past each end of the run, clipped to zero, closes the peak.
    lo, hi = max(0, lo - 1), min(len(f) - 1, hi + 1)
    fx, fy = f[lo : hi + 1], np.clip(y[lo : hi + 1], 0.0, None)
    if len(fx) < 3:
        return None
    df = np.diff(fx)
    area = float(np.sum(0.5 * (fy[1:] + fy[:-1]) * df))
    if area <= 0.0:
        return None
    moment = float(np.sum(0.5 * (fy[1:] * fx[1:] + fy[:-1] * fx[:-1]) * df))
    return moment / area


def brenner_score(gray: np.ndarray, *, roi_frac: float = 0.45) -> float:
    """Alternate sharpness: sum of squared differences two pixels apart."""
    a = np.asarray(gray, dtype=np.float64)
    if a.ndim != 2 or a.size < 16:
        return 0.0
    h, w = a.shape
    rf = min(max(float(roi_frac), 0.1), 1.0)
    rh, rw = max(4, int(h * rf)), max(4, int(w * rf))
    y0 = max(0, (h - rh) // 2)
    x0 = max(0, (w - rw) // 2)
    roi = a[y0 : y0 + rh, x0 : x0 + rw]
    dx = roi[:, 2:] - roi[:, :-2]
    dy = roi[2:, :] - roi[:-2, :]
    return float(np.sum(dx * dx) + np.sum(dy * dy))


@dataclass
class FocusStep:
    focus: float
    stig_x: float
    stig_y: float
    score: float
    metric: str
    sigma: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "focus": self.focus,
            "stigX": self.stig_x,
            "stigY": self.stig_y,
            "score": self.score,
            "sigma": self.sigma,
            "metric": self.metric,
        }


@dataclass
class FocusSweepResult:
    best_focus: float
    best_stig_x: float
    best_stig_y: float
    best_score: float
    steps: list[FocusStep] = field(default_factory=list)
    metric: str = "cross_grad"
    baseline_score: float = 0.0
    baseline_sigma: float = 0.0
    best_sigma: float = 0.0
    start_focus: float = 0.0
    start_stig_x: float = 0.0
    start_stig_y: float = 0.0
    peak_focus: float | None = None

    @property
    def moved(self) -> bool:
        """True when the sweep parked somewhere other than where it started."""
        return (
            self.best_focus != self.start_focus
            or self.best_stig_x != self.start_stig_x
            or self.best_stig_y != self.start_stig_y
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "best_focus": self.best_focus,
            "best_stigX": self.best_stig_x,
            "best_stigY": self.best_stig_y,
            "best_score": self.best_score,
            "best_sigma": self.best_sigma,
            "baseline_score": self.baseline_score,
            "baseline_sigma": self.baseline_sigma,
            "start_focus": self.start_focus,
            "start_stigX": self.start_stig_x,
            "start_stigY": self.start_stig_y,
            "moved": self.moved,
            "peak_focus": self.peak_focus,
            "metric": self.metric,
            "n_steps": len(self.steps),
            "steps": [s.as_dict() for s in self.steps],
        }


@dataclass
class ManualFocusConfig:
    coarse_abs: float = DEFAULT_FOCUS_COARSE_ABS
    fine_abs: float = DEFAULT_FOCUS_FINE_ABS
    coarse_steps: int = 13
    fine_steps: int = 9
    stig_abs: float = DEFAULT_STIG_ABS
    stig_steps: int = 3  # per axis → (2*n+1)^2 grid if do_stig
    do_stig: bool = True
    dwell_s: float = DEFAULT_SWEEP_DWELL
    # "cross_grad" takes two frames per step and cancels shot noise.
    # "laplacian_var" / "brenner" are single-frame and noise-dominated on fast
    # frames; they carry no sigma, so any higher score replaces the parked one.
    metric: str = "cross_grad"
    roi_frac: float = 0.45
    bin_px: int = DEFAULT_BIN_PX
    gain_sigma: float = DEFAULT_GAIN_SIGMA


class ManualFocusSweep:
    """FocusModule-compatible manual sweep (never calls locked autos)."""

    def __init__(
        self,
        *,
        config: ManualFocusConfig | None = None,
        logger: TraceLogger | None = None,
        can_continue: Any | None = None,
    ) -> None:
        self.cfg = config or ManualFocusConfig()
        self._log = logger
        # Optional callable() -> bool; stop early when False (budget governor).
        self._can_continue = can_continue

    def score(self, gray: np.ndarray) -> float:
        """Single-frame score for the legacy metrics."""
        if self.cfg.metric == "brenner":
            return brenner_score(gray, roi_frac=self.cfg.roi_frac)
        return laplacian_variance(gray, roi_frac=self.cfg.roi_frac)

    def measure(self, session: _FocusSession) -> tuple[float, float]:
        """Acquire and score the current setting. Returns ``(score, sigma)``."""
        if self.cfg.metric == "cross_grad":
            frame_a, _ = session.acquire()
            frame_b, _ = session.acquire()
            return cross_gradient_energy(
                frame_a, frame_b, roi_frac=self.cfg.roi_frac, bin_px=self.cfg.bin_px
            )
        img, _ = session.acquire()
        return self.score(img), 0.0

    def run(self, session: _FocusSession) -> FocusSweepResult:
        controls = dict(session.get_controls())
        wd = float(controls.get("wd") or controls.get("focus") or 0.0112)
        focus0 = float(controls.get("focus") or wd)
        stig_x0 = float(controls.get("stigX") or 0.0)
        stig_y0 = float(controls.get("stigY") or 0.0)

        # Fast dwell for sweep frames (restore later).
        dwell_prev = controls.get("dwell")
        try:
            session.set(dwell=float(self.cfg.dwell_s))
        except Exception:  # noqa: BLE001
            pass

        steps: list[FocusStep] = []
        baseline, baseline_sigma = 0.0, 0.0
        try:
            baseline, baseline_sigma = self.measure(session)
        except Exception:  # noqa: BLE001
            baseline, baseline_sigma = 0.0, 0.0

        best_f, best_sx, best_sy = focus0, stig_x0, stig_y0
        best_score, best_sigma = baseline, baseline_sigma

        def _try(focus: float, sx: float, sy: float, *, peak_fit: bool = False) -> float:
            nonlocal best_f, best_sx, best_sy, best_score, best_sigma
            if self._can_continue is not None and not self._can_continue():
                return best_score
            session.set(focus=float(focus), stigX=float(sx), stigY=float(sy))
            sc, sg = self.measure(session)
            steps.append(
                FocusStep(
                    focus=float(focus),
                    stig_x=float(sx),
                    stig_y=float(sy),
                    score=sc,
                    metric=self.cfg.metric,
                    sigma=sg,
                )
            )
            # Move only on a gain that clears the combined noise of both scores.
            # The fitted peak is the better estimate of the two, so it is kept
            # unless it scores clearly worse than the best ladder step.
            margin = float(self.cfg.gain_sigma) * float(np.hypot(sg, best_sigma))
            if sc > best_score + margin or (peak_fit and sc >= best_score - margin):
                best_f, best_sx, best_sy = float(focus), float(sx), float(sy)
                best_score, best_sigma = sc, sg
            if self._log is not None:
                self._log.event(
                    "focus_sweep",
                    {
                        "focus": float(focus),
                        "stigX": float(sx),
                        "stigY": float(sy),
                        "score": sc,
                        "sigma": sg,
                        "best_score": best_score,
                        "metric": self.cfg.metric,
                        "peak_fit": bool(peak_fit),
                    },
                    actions_used=session.actions_used,
                    time_s_used=session.time_s_used,
                )
            return sc

        # Coarse focus ladder around WD. ``coarse_steps <= 0`` skips it, for a
        # touch-up around a focus that an earlier sweep already resolved.
        n_c = max(3, int(self.cfg.coarse_steps)) if int(self.cfg.coarse_steps) > 0 else 0
        for i in range(n_c):
            if self._can_continue is not None and not self._can_continue():
                break
            t = i / (n_c - 1) if n_c > 1 else 0.5
            delta = -self.cfg.coarse_abs + 2.0 * self.cfg.coarse_abs * t
            _try(wd + delta, best_sx, best_sy)

        # Fine focus ladder, fixed around the best coarse step.
        n_f = max(3, int(self.cfg.fine_steps))
        fine_centre = best_f
        for i in range(n_f):
            if self._can_continue is not None and not self._can_continue():
                break
            t = i / (n_f - 1) if n_f > 1 else 0.5
            delta = -self.cfg.fine_abs + 2.0 * self.cfg.fine_abs * t
            _try(fine_centre + delta, best_sx, best_sy)

        # Park on the fitted peak of the focus ladder when it resolved one.
        peak_focus: float | None = None
        if self.cfg.metric == "cross_grad" and steps:
            top = max(steps, key=lambda st: st.score)
            if is_significant(top.score, top.sigma, n_sigma=self.cfg.gain_sigma):
                peak_focus = focus_peak_centroid([(st.focus, st.score) for st in steps])
            if peak_focus is not None and abs(peak_focus - best_f) > 1.0e-6:
                _try(peak_focus, best_sx, best_sy, peak_fit=True)

        # Light stig cross / small grid if enabled.
        if self.cfg.do_stig and (
            self._can_continue is None or self._can_continue()
        ):
            n_s = max(1, int(self.cfg.stig_steps))
            stig_vals = [
                -self.cfg.stig_abs + 2.0 * self.cfg.stig_abs * (j / max(1, 2 * n_s))
                for j in range(2 * n_s + 1)
            ]
            # Axis-aligned cross first (cheaper), then optional corners if budget.
            for sx in stig_vals:
                if self._can_continue is not None and not self._can_continue():
                    break
                _try(best_f, sx, best_sy)
            for sy in stig_vals:
                if self._can_continue is not None and not self._can_continue():
                    break
                _try(best_f, best_sx, sy)

        # Park at best.
        session.set(focus=float(best_f), stigX=float(best_sx), stigY=float(best_sy))
        if dwell_prev is not None:
            try:
                session.set(dwell=float(dwell_prev))
            except Exception:  # noqa: BLE001
                pass

        result = FocusSweepResult(
            best_focus=best_f,
            best_stig_x=best_sx,
            best_stig_y=best_sy,
            best_score=best_score,
            steps=steps,
            metric=self.cfg.metric,
            baseline_score=baseline,
            baseline_sigma=baseline_sigma,
            best_sigma=best_sigma,
            start_focus=focus0,
            start_stig_x=stig_x0,
            start_stig_y=stig_y0,
            peak_focus=peak_focus,
        )
        if self._log is not None:
            self._log.event(
                "focus",
                {"module": "ManualFocusSweep", **result.as_dict()},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
        return result
