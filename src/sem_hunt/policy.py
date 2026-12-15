"""Coarse→fine explore policy protocol + scripted and blob-hunt policies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from sem_hunt.session import SemSession
from sem_hunt.trace import TraceLogger
from sem_hunt.types import Answer, Observation


@dataclass(frozen=True)
class ExploreStep:
    """Apply these controls (and optional wait) then re-acquire."""

    controls: dict[str, float]
    wait_s: float = 0.0
    note: str = ""


@dataclass(frozen=True)
class ExploreDone:
    answer: Answer
    note: str = ""


ExploreAction = ExploreStep | ExploreDone


class ExplorePolicy(Protocol):
    def next(self, session: SemSession, obs: Observation) -> ExploreAction:
        """Return the next explore step or a terminal answer."""


class ScriptedCoarseFine:
    """Fixed coarse→fine stage/mag sequence ending at known coords (FakeSEM plant)."""

    def __init__(
        self,
        *,
        target_xy: tuple[float, float] = (12e-6, -35e-6),
        logger: TraceLogger | None = None,
    ) -> None:
        self._target = target_xy
        self._log = logger
        self._i = 0
        self._plan: list[ExploreAction] = [
            ExploreStep({"mag": 200.0}, wait_s=0.05, note="coarse survey"),
            ExploreStep(
                {"stageX": target_xy[0] * 0.5, "stageY": target_xy[1] * 0.5},
                wait_s=0.05,
                note="coarse approach",
            ),
            ExploreStep({"mag": 800.0}, wait_s=0.05, note="fine mag"),
            ExploreStep(
                {"stageX": target_xy[0], "stageY": target_xy[1]},
                wait_s=0.05,
                note="fine center",
            ),
            ExploreDone(
                Answer(x=target_xy[0], y=target_xy[1]),
                note="submit planted / fallback coords",
            ),
        ]

    def next(self, session: SemSession, obs: Observation) -> ExploreAction:
        del obs
        if self._i >= len(self._plan):
            return ExploreDone(
                Answer(x=self._target[0], y=self._target[1]),
                note="plan exhausted",
            )
        action = self._plan[self._i]
        self._i += 1
        self._emit(session, action)
        return action

    def _emit(self, session: SemSession, action: ExploreAction) -> None:
        if self._log is None:
            return
        payload: dict = {"index": self._i - 1, "policy": "ScriptedCoarseFine"}
        if isinstance(action, ExploreStep):
            payload.update(
                {"kind": "step", "controls": action.controls, "note": action.note}
            )
        else:
            payload.update(
                {
                    "kind": "done",
                    "answer": action.answer.as_kwargs(),
                    "note": action.note,
                }
            )
        self._log.event(
            "policy",
            payload,
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )


class BlobHuntPolicy:
    """Image-driven coarse survey → fine center for a bright particle-like blob.

    Uses readout ``pixel`` (m/px) or ``hfw``/width to map peak offset to stage.
    Stops when a bright region is near frame centre with enough extent, then
    submits current ``stageX``/``stageY``.
    """

    def __init__(
        self,
        *,
        logger: TraceLogger | None = None,
        survey_mags: tuple[float, ...] = (150.0, 400.0, 1200.0),
        grid_half: int = 2,
        grid_step_hfw: float = 0.8,
        bright_z: float = 4.0,
        min_blob_px: int = 15,
        max_steps: int = 40,
    ) -> None:
        self._log = logger
        self._mags = survey_mags
        self._grid_half = grid_half
        self._grid_step_hfw = grid_step_hfw
        self._bright_z = bright_z
        self._min_blob_px = min_blob_px
        self._max_steps = max_steps
        self._phase = "init"
        self._mag_i = 0
        self._gx = -grid_half
        self._gy = -grid_half
        self._steps = 0
        self._origin: tuple[float, float] | None = None
        self._pending: ExploreAction | None = None

    def next(self, session: SemSession, obs: Observation) -> ExploreAction:
        self._steps += 1
        if self._steps > self._max_steps:
            sx, sy = _stage_xy(obs)
            action: ExploreAction = ExploreDone(
                Answer(x=sx, y=sy),
                note="max steps — submit current stage",
            )
            self._emit(session, action)
            return action

        if self._pending is not None:
            action = self._pending
            self._pending = None
            self._emit(session, action)
            return action

        if self._phase == "init":
            sx, sy = _stage_xy(obs)
            self._origin = (sx, sy)
            mag = self._mags[0]
            self._phase = "survey"
            action = ExploreStep({"mag": mag}, wait_s=0.05, note="set coarse mag")
            self._emit(session, action)
            return action

        image = np.asarray(obs.image)
        peak = _blob_stats(image)
        sx, sy = _stage_xy(obs)
        pixel_m = _pixel_m(obs, image.shape)

        if peak is not None and self._phase in ("survey", "refine"):
            dy, dx, size_px = peak
            # Image row+ is typically stage -Y depending on twin; match FakeSEM
            # (bright patch painted at centre when stage near truth) by moving
            # stage toward the peak: +dx → +stageX, +dy → +stageY (empirical).
            new_x = sx + dx * pixel_m
            new_y = sy + dy * pixel_m
            if (
                abs(dx) <= 2
                and abs(dy) <= 2
                and size_px >= self._min_blob_px
                and self._mag_i >= len(self._mags) - 1
            ):
                action = ExploreDone(
                    Answer(x=new_x, y=new_y),
                    note=f"blob centered size_px={size_px}",
                )
                self._emit(session, action)
                return action

            controls: dict[str, float] = {"stageX": new_x, "stageY": new_y}
            if self._mag_i < len(self._mags) - 1 and size_px >= 5:
                self._mag_i += 1
                controls["mag"] = self._mags[self._mag_i]
                self._phase = "refine"
            action = ExploreStep(
                controls,
                wait_s=0.05,
                note=f"slew to peak dx={dx} dy={dy} size={size_px}",
            )
            self._emit(session, action)
            return action

        # Survey grid at current mag (no clear blob).
        if self._phase == "survey":
            assert self._origin is not None
            hfw = float(obs.readouts.get("hfw") or (pixel_m * image.shape[1]))
            step = hfw * self._grid_step_hfw
            ox, oy = self._origin
            tx = ox + self._gx * step
            ty = oy + self._gy * step
            self._gx += 1
            if self._gx > self._grid_half:
                self._gx = -self._grid_half
                self._gy += 1
            if self._gy > self._grid_half:
                # next mag tier or give up with current stage
                self._gy = -self._grid_half
                if self._mag_i < len(self._mags) - 1:
                    self._mag_i += 1
                    action = ExploreStep(
                        {"mag": self._mags[self._mag_i]},
                        wait_s=0.05,
                        note="survey next mag",
                    )
                    self._emit(session, action)
                    return action
                action = ExploreDone(
                    Answer(x=sx, y=sy),
                    note="survey exhausted — submit stage",
                )
                self._emit(session, action)
                return action
            action = ExploreStep(
                {"stageX": tx, "stageY": ty},
                wait_s=0.05,
                note=f"survey cell gx={self._gx} gy={self._gy}",
            )
            self._emit(session, action)
            return action

        action = ExploreDone(Answer(x=sx, y=sy), note="fallback submit")
        self._emit(session, action)
        return action

    def _emit(self, session: SemSession, action: ExploreAction) -> None:
        if self._log is None:
            return
        payload: dict = {
            "policy": "BlobHuntPolicy",
            "phase": self._phase,
            "steps": self._steps,
        }
        if isinstance(action, ExploreStep):
            payload.update(
                {"kind": "step", "controls": action.controls, "note": action.note}
            )
        else:
            payload.update(
                {
                    "kind": "done",
                    "answer": action.answer.as_kwargs(),
                    "note": action.note,
                }
            )
        self._log.event(
            "policy",
            payload,
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )


def peak_bright_offset(image: np.ndarray) -> tuple[int, int]:
    """Pixel offset of max from centre (row, col)."""
    cy, cx = np.unravel_index(int(np.argmax(image)), image.shape)
    h, w = image.shape[:2]
    return int(cy - h // 2), int(cx - w // 2)


def _stage_xy(obs: Observation) -> tuple[float, float]:
    return float(obs.readouts.get("stageX", 0.0)), float(
        obs.readouts.get("stageY", 0.0)
    )


def _pixel_m(obs: Observation, shape: tuple[int, ...]) -> float:
    if "pixel" in obs.readouts and obs.readouts["pixel"]:
        return float(obs.readouts["pixel"])
    hfw = float(obs.readouts.get("hfw") or 100e-6)
    w = int(shape[1]) if len(shape) > 1 else 1
    return hfw / max(w, 1)


def _blob_stats(
    image: np.ndarray, *, z: float = 4.0
) -> tuple[int, int, int] | None:
    """Return (dy, dx, approx_size_px) if a bright outlier exists, else None."""
    img = image.astype(np.float64)
    med = float(np.median(img))
    mad = float(np.median(np.abs(img - med))) + 1e-6
    thr = med + z * 1.4826 * mad
    mask = img >= thr
    if not np.any(mask):
        # fallback: strong absolute peak vs median
        peak_val = float(img.max())
        if peak_val < med * 1.5 and peak_val < med + 5000:
            return None
        dy, dx = peak_bright_offset(image)
        return dy, dx, 3
    ys, xs = np.where(mask)
    cy = float(ys.mean())
    cx = float(xs.mean())
    h, w = img.shape[:2]
    dy = int(round(cy - h / 2))
    dx = int(round(cx - w / 2))
    size = int(np.sqrt(mask.sum()))
    return dy, dx, max(size, 1)
