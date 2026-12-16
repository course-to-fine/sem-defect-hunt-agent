"""Coarse→fine explore policy protocol + scripted and vision-hunt policies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sem_hunt.geometry import hit_to_stage, pose_is_untilted
from sem_hunt.session import SemSession
from sem_hunt.staged_hunt import VisionFn
from sem_hunt.trace import TraceLogger
from sem_hunt.types import Answer, Observation
from sem_hunt.vision_detect import VisionHit
from sem_hunt.vision_prompts import LOCATE_PROMPT_VERSION, LocatePromptSpec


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


class VisionHuntPolicy:
    """Claude locate: coarse survey → slew → finer mag → submit.

    ``vision`` is a ``VisionFn`` (``live_claude_vision`` on the twin, or
    ``mock_planted_vision`` in FakeSEM dry-run). Hits use locate-prompt-v2
    and untilted ``hit_to_stage`` (image left/top ↔ +stage X/Y). Pixel→stage
    is refused until tilt, rotation, and scan rotation are zero.
    """

    def __init__(
        self,
        vision: VisionFn,
        *,
        logger: TraceLogger | None = None,
        task_id: str = "try-hunt-particle-find",
        briefing: str = "",
        survey_mags: tuple[float, ...] = (150.0, 400.0, 1200.0),
        grid_half: int = 2,
        grid_step_hfw: float = 0.8,
        centre_px: float = 8.0,
        min_radius_px: float = 4.0,
        max_steps: int = 40,
    ) -> None:
        self._vision = vision
        self._log = logger
        self._task_id = task_id
        self._briefing = briefing
        self._mags = survey_mags
        self._grid_half = grid_half
        self._grid_step_hfw = grid_step_hfw
        self._centre_px = centre_px
        self._min_radius_px = min_radius_px
        self._max_steps = max_steps
        self._phase = "init"
        self._mag_i = 0
        self._gx = -grid_half
        self._gy = -grid_half
        self._steps = 0
        self._origin: tuple[float, float] | None = None
        self._vision_meta: dict = {}

    def next(self, session: SemSession, obs: Observation) -> ExploreAction:
        self._steps += 1
        self._vision_meta = {}
        if self._steps > self._max_steps:
            return self._finish(session, obs, "max steps — submit current stage")

        if not pose_is_untilted(obs.readouts):
            action: ExploreAction = ExploreStep(
                _recover_controls(obs),
                wait_s=0.05,
                note="recover untilted pose",
            )
            self._emit(session, action)
            return action

        if self._phase == "init":
            self._origin = _stage_xy(obs)
            self._phase = "survey"
            action = ExploreStep(
                {"mag": self._mags[0]},
                wait_s=0.05,
                note="set coarse mag",
            )
            self._emit(session, action)
            return action

        hit, conv = self._locate(obs)
        if hit is not None and conv is not None and self._phase in ("survey", "refine"):
            return self._on_hit(session, obs, hit, conv)

        if self._phase == "survey":
            return self._survey(session, obs)

        return self._finish(session, obs, "no detection — submit stage")

    def _locate(
        self, obs: Observation
    ) -> tuple[VisionHit | None, dict[str, float] | None]:
        image = obs.image
        h, w = int(image.shape[0]), int(image.shape[1])
        spec = LocatePromptSpec(
            task_id=self._task_id,
            briefing=self._briefing,
            width_px=w,
            height_px=h,
            detectors=_detectors(obs),
            mag=_optional_float(obs.readouts.get("mag")),
            hfw_m=_optional_float(obs.readouts.get("hfw")),
            pixel_m=_pixel_m(obs, image.shape),
            stage_x_m=_stage_xy(obs)[0],
            stage_y_m=_stage_xy(obs)[1],
        )
        hits, usage, _raw = self._vision(image, spec, obs.readouts)
        hit = _best_hit(hits)
        meta: dict = {
            "n_hits": len(hits),
            "usage": {
                k: int(v) for k, v in usage.items() if isinstance(v, (int, float))
            },
        }
        if hit is not None:
            meta["hit"] = {
                "u": float(hit.u),
                "v": float(hit.v),
                "radius_px": float(hit.radius_px),
                "label": hit.label,
                "confidence": float(hit.confidence),
            }
        self._vision_meta = meta
        if hit is None:
            return None, None
        sx, sy = _stage_xy(obs)
        conv = hit_to_stage(
            hit.u,
            hit.v,
            stage_x=sx,
            stage_y=sy,
            pixel=_pixel_m(obs, image.shape),
            width=w,
            height=h,
            pose=obs.readouts,
        )
        return hit, conv

    def _on_hit(
        self,
        session: SemSession,
        obs: Observation,
        hit: VisionHit,
        conv: dict[str, float],
    ) -> ExploreAction:
        image = obs.image
        h, w = int(image.shape[0]), int(image.shape[1])
        centred = (
            abs(float(hit.u) - w / 2.0) <= self._centre_px
            and abs(float(hit.v) - h / 2.0) <= self._centre_px
        )
        at_fine = self._mag_i >= len(self._mags) - 1
        if centred and at_fine and float(hit.radius_px) >= self._min_radius_px:
            action: ExploreAction = ExploreDone(
                Answer(x=conv["stage_x"], y=conv["stage_y"]),
                note=(
                    f"vision centred r={hit.radius_px:.1f}px "
                    f"conf={hit.confidence:.2f}"
                ),
            )
            self._emit(session, action)
            return action

        controls: dict[str, float] = {
            "stageX": conv["stage_x"],
            "stageY": conv["stage_y"],
        }
        if self._mag_i < len(self._mags) - 1:
            self._mag_i += 1
            controls["mag"] = self._mags[self._mag_i]
            self._phase = "refine"
        action = ExploreStep(
            controls,
            wait_s=0.05,
            note=(
                f"slew to vision u={hit.u:.1f} v={hit.v:.1f} "
                f"r={hit.radius_px:.1f}"
            ),
        )
        self._emit(session, action)
        return action

    def _survey(self, session: SemSession, obs: Observation) -> ExploreAction:
        assert self._origin is not None
        image = obs.image
        pixel_m = _pixel_m(obs, image.shape)
        hfw = float(obs.readouts.get("hfw") or (pixel_m * image.shape[1]))
        step = hfw * self._grid_step_hfw
        if self._gy > self._grid_half:
            self._gy = -self._grid_half
            self._gx = -self._grid_half
            if self._mag_i < len(self._mags) - 1:
                self._mag_i += 1
                action: ExploreAction = ExploreStep(
                    {"mag": self._mags[self._mag_i]},
                    wait_s=0.05,
                    note="survey next mag",
                )
                self._emit(session, action)
                return action
            return self._finish(session, obs, "survey exhausted — submit stage")
        ox, oy = self._origin
        cell_x, cell_y = self._gx, self._gy
        tx = ox + cell_x * step
        ty = oy + cell_y * step
        self._gx += 1
        if self._gx > self._grid_half:
            self._gx = -self._grid_half
            self._gy += 1
        action = ExploreStep(
            {"stageX": tx, "stageY": ty},
            wait_s=0.05,
            note=f"survey cell gx={cell_x} gy={cell_y}",
        )
        self._emit(session, action)
        return action

    def _finish(self, session: SemSession, obs: Observation, note: str) -> ExploreDone:
        sx, sy = _stage_xy(obs)
        action = ExploreDone(Answer(x=sx, y=sy), note=note)
        self._emit(session, action)
        return action

    def _emit(self, session: SemSession, action: ExploreAction) -> None:
        if self._log is None:
            return
        payload: dict = {
            "policy": "VisionHuntPolicy",
            "phase": self._phase,
            "steps": self._steps,
            "prompt_version": LOCATE_PROMPT_VERSION,
        }
        payload.update(self._vision_meta)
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


def _best_hit(hits: list[VisionHit]) -> VisionHit | None:
    if not hits:
        return None
    return max(hits, key=lambda h: (float(h.confidence), float(h.radius_px)))


def _detectors(obs: Observation) -> tuple[str, ...]:
    det = obs.readouts.get("detector", "etd")
    text = str(det).strip() if det is not None else ""
    return (text or "etd",)


def _optional_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _recover_controls(obs: Observation) -> dict[str, float]:
    controls: dict[str, float] = {"tilt": 0.0, "rot": 0.0, "srot": 0.0}
    wd = obs.readouts.get("wd")
    if wd is not None:
        controls["focus"] = float(wd)
    return controls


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
