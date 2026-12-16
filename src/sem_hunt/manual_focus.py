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

    def as_dict(self) -> dict[str, Any]:
        return {
            "focus": self.focus,
            "stigX": self.stig_x,
            "stigY": self.stig_y,
            "score": self.score,
            "metric": self.metric,
        }


@dataclass
class FocusSweepResult:
    best_focus: float
    best_stig_x: float
    best_stig_y: float
    best_score: float
    steps: list[FocusStep] = field(default_factory=list)
    metric: str = "laplacian_var"
    baseline_score: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "best_focus": self.best_focus,
            "best_stigX": self.best_stig_x,
            "best_stigY": self.best_stig_y,
            "best_score": self.best_score,
            "baseline_score": self.baseline_score,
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
    metric: str = "laplacian_var"  # or "brenner"
    roi_frac: float = 0.45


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
        if self.cfg.metric == "brenner":
            return brenner_score(gray, roi_frac=self.cfg.roi_frac)
        return laplacian_variance(gray, roi_frac=self.cfg.roi_frac)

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
        baseline = 0.0
        try:
            img0, _ = session.acquire()
            baseline = self.score(img0)
        except Exception:  # noqa: BLE001
            baseline = 0.0

        best_f, best_sx, best_sy, best_score = focus0, stig_x0, stig_y0, baseline

        def _try(focus: float, sx: float, sy: float) -> float:
            nonlocal best_f, best_sx, best_sy, best_score
            if self._can_continue is not None and not self._can_continue():
                return best_score
            session.set(focus=float(focus), stigX=float(sx), stigY=float(sy))
            img, _ = session.acquire()
            sc = self.score(img)
            steps.append(
                FocusStep(
                    focus=float(focus),
                    stig_x=float(sx),
                    stig_y=float(sy),
                    score=sc,
                    metric=self.cfg.metric,
                )
            )
            if sc >= best_score:
                best_f, best_sx, best_sy, best_score = float(focus), float(sx), float(sy), sc
            if self._log is not None:
                self._log.event(
                    "focus_sweep",
                    {
                        "focus": float(focus),
                        "stigX": float(sx),
                        "stigY": float(sy),
                        "score": sc,
                        "best_score": best_score,
                        "metric": self.cfg.metric,
                    },
                    actions_used=session.actions_used,
                    time_s_used=session.time_s_used,
                )
            return sc

        # Coarse focus ladder around WD.
        n_c = max(3, int(self.cfg.coarse_steps))
        for i in range(n_c):
            if self._can_continue is not None and not self._can_continue():
                break
            t = i / (n_c - 1) if n_c > 1 else 0.5
            delta = -self.cfg.coarse_abs + 2.0 * self.cfg.coarse_abs * t
            _try(wd + delta, best_sx, best_sy)

        # Fine focus around best.
        n_f = max(3, int(self.cfg.fine_steps))
        for i in range(n_f):
            if self._can_continue is not None and not self._can_continue():
                break
            t = i / (n_f - 1) if n_f > 1 else 0.5
            delta = -self.cfg.fine_abs + 2.0 * self.cfg.fine_abs * t
            _try(best_f + delta, best_sx, best_sy)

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
        )
        if self._log is not None:
            self._log.event(
                "focus",
                {"module": "ManualFocusSweep", **result.as_dict()},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
        return result
