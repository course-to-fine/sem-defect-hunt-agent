"""Deterministic Fake SEM for CI / dry-run without SEMTWIN_KEY."""

from __future__ import annotations

from typing import Any, Mapping

import numpy as np

from sem_hunt.tasks import AnswerKind, TaskSpec, get_task
from sem_hunt.types import Answer


class FakeSEMSession:
    """Planted-particle SEM: scripted policy can 'find' known coords."""

    def __init__(
        self,
        task: TaskSpec | str = "try-hunt-particle-find",
        *,
        particle_xy: tuple[float, float] = (12e-6, -35e-6),
        particle_value: float = 5e-6,
        image_shape: tuple[int, int] = (64, 96),
        seed: int = 0,
        stage_limit_m: float | None = None,
        twin_readouts: bool = False,
    ) -> None:
        """``stage_limit_m`` clamps stage requests silently, as the twin does.

        ``twin_readouts`` reports the stage as ``stage: {x, y}`` only, the twin
        readout shape, instead of echoing ``stageX`` / ``stageY``.
        """
        self.task = get_task(task) if isinstance(task, str) else task
        self.truth = Answer(x=particle_xy[0], y=particle_xy[1], value=particle_value)
        # Measure frames need room for a 32 px margin and a span the tolerance
        # can see. Locate frames stay small.
        if self.task.kind is AnswerKind.MEASURE and image_shape == (64, 96):
            image_shape = (192, 256)
        # A 40 px square is the surrounding film on a 64 px frame. Live frames
        # are 1024 wide, where that box is the hole.
        if self.task.practice_id == "try-hunt-patch-etched" and image_shape == (64, 96):
            image_shape = (768, 1024)
        self._shape = image_shape
        self._stage_limit = None if stage_limit_m is None else abs(float(stage_limit_m))
        self._twin_readouts = bool(twin_readouts)
        self._rng = np.random.default_rng(seed)
        self._controls: dict[str, Any] = {
            "mag": 500.0,
            "focus": 11.2e-3,
            "wd": 11.2e-3,
            "stageX": 0.0,
            "stageY": 0.0,
            "stigX": 0.0,
            "stigY": 0.0,
            "tilt": 0.0,
            "rot": 0.0,
            "srot": 0.0,
            "detector": "etd",
        }
        self._actions_used = 0
        self._time_s_used = 0.0
        self._closed = False
        self.last_submit: Mapping[str, Any] | None = None

    @property
    def actions_used(self) -> int:
        return self._actions_used

    @property
    def time_s_used(self) -> float:
        return self._time_s_used

    def get_controls(self) -> Mapping[str, Any]:
        return dict(self._controls)

    def _tick_action(self, *, time_s: float = 0.0) -> None:
        if self._closed:
            raise RuntimeError("session closed")
        self._actions_used += 1
        self._time_s_used += time_s

    def set(self, **controls: Any) -> None:
        self._tick_action(time_s=0.01)
        for key, value in controls.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                v = float(value)
                if self._stage_limit is not None and key in ("stageX", "stageY"):
                    v = min(max(v, -self._stage_limit), self._stage_limit)
                self._controls[key] = v
            else:
                self._controls[key] = value

    def schema(self) -> Mapping[str, Any]:
        """Twin-shaped schema: a list of controls with ``min`` / ``max``."""
        controls: list[dict[str, Any]] = []
        if self._stage_limit is not None:
            for key in ("stageX", "stageY"):
                controls.append(
                    {"key": key, "min": -self._stage_limit, "max": self._stage_limit}
                )
        return {"controls": controls, "actions": ["beamShiftReset"]}

    def wait(self, seconds: float) -> None:
        if self._closed:
            raise RuntimeError("session closed")
        self._time_s_used += float(seconds)

    def act(self, name: str) -> None:
        self._tick_action(time_s=0.05)
        if name == "autoFocus":
            self._controls["focus"] = float(self._controls.get("wd", 11.2e-3))
        elif name == "beamShiftReset":
            self._controls["bsX"] = 0.0
            self._controls["bsY"] = 0.0

    def acquire(self) -> tuple[np.ndarray, Mapping[str, float]]:
        self._tick_action(time_s=0.1)
        h, w = self._shape
        image = self._rng.integers(800, 1200, size=(h, w), dtype=np.uint16)
        mag = max(self._controls.get("mag", 1.0), 1.0)
        hfw = 100e-6 / max(mag / 500.0, 1e-9)
        pixel = hfw / w
        sx = self._controls.get("stageX", 0.0)
        sy = self._controls.get("stageY", 0.0)
        tx = self.truth.x or 0.0
        ty = self.truth.y or 0.0
        # Visual plant only (image +X follows +stageX). Locate policies use
        # twin geometry via mock_planted_vision, not this paint sign.
        ox = tx - sx
        oy = ty - sy
        half_x = hfw / 2
        half_y = (hfw * h / w) / 2
        if abs(ox) <= half_x and abs(oy) <= half_y:
            cx = w / 2.0 + ox / pixel
            cy = h / 2.0 + oy / pixel
            self._paint_feature(image, cx=cx, cy=cy, pixel=pixel)
        readouts: dict[str, Any] = {
            **self._controls,
            "hfw": hfw,
            "pixel": pixel,
        }
        if self._twin_readouts:
            readouts.pop("stageX", None)
            readouts.pop("stageY", None)
            readouts["stage"] = {"x": sx, "y": sy}
        return image, readouts

    def _paint_feature(
        self, image: np.ndarray, *, cx: float, cy: float, pixel: float
    ) -> None:
        """Paint a feature whose size scales with ``pixel``.

        Locate blobs are at least 16 px across so the 15 px acceptance check
        can pass. Length tasks use ``truth.value`` as a side or a diameter.
        Cone angle paints an annulus so the sidewall run is two rims.
        """
        height, width = image.shape
        yy, xx = np.ogrid[:height, :width]
        task_id = self.task.practice_id
        if task_id == "try-hunt-cone-angle":
            outer = 2.0e-6 / pixel
            inner = 1.0e-6 / pixel
            radius = np.hypot(xx - cx, yy - cy)
            image[(radius <= outer) & (radius >= inner)] = 48000
            image[radius < inner] = 18000
            return
        if task_id == "try-hunt-patch-unetched":
            half = 0.5 * abs(float(self.truth.value or 5e-6)) / pixel
            # Specimen rot and scan rot both turn the square in the image.
            # Angle 0 stays axis-aligned. The stage sign is unchanged.
            angle = float(self._controls.get("rot") or 0.0) + float(
                self._controls.get("srot") or 0.0
            )
            dx = xx - cx
            dy = yy - cy
            ca = float(np.cos(angle))
            sa = float(np.sin(angle))
            xr = dx * ca + dy * sa
            yr = -dx * sa + dy * ca
            image[(np.abs(xr) <= half) & (np.abs(yr) <= half)] = 50000
            return
        if task_id == "try-hunt-particle-size":
            half = 0.5 * abs(float(self.truth.value or 5e-6)) / pixel
            image[np.hypot(xx - cx, yy - cy) <= half] = 50000
            return
        half = max(8.0, 0.5 * 3.0e-6 / pixel)
        image[np.hypot(xx - cx, yy - cy) <= half] = 50000

    def submit(self, **answer: float) -> Mapping[str, Any]:
        self._tick_action(time_s=0.0)
        ok = self._grade(answer)
        result = {
            "ok": ok,
            "answer": dict(answer),
            "truth": self.truth.as_kwargs(),
            "task": self.task.practice_id,
        }
        self.last_submit = result
        return result

    def _grade(self, answer: Mapping[str, float]) -> bool:
        task = self.task
        if task.kind is AnswerKind.LOCATE:
            tx, ty = self.truth.x, self.truth.y
            if tx is None or ty is None:
                return False
            if "x" not in answer or "y" not in answer:
                return False
            err = float(np.hypot(answer["x"] - tx, answer["y"] - ty))
            return err <= task.max_error
        # measure
        tv = self.truth.value
        if tv is None or "value" not in answer or tv == 0:
            return False
        rel = abs(answer["value"] - tv) / abs(tv)
        return rel <= task.max_error

    def close(self) -> None:
        self._closed = True


class FakeSurveySession:
    """Patterned die on a stub for offline sandbox survey dry-run.

    Renders a rectangular die with checker die-repeats, empty stub outside,
    and a planted bright contaminant. Uses twin-like ``hfw = 0.127 / mag``.
    ``submit`` raises (sandbox semantics).
    """

    # Known geometry for tests (stage metres). Die large enough that a
    # coarse overview grid (mag 150) still sees patterned content at origin;
    # pitch chosen for clear autocorrelation at mid mag.
    DIE_HALF_M = 120e-6
    PITCH_M = 20e-6
    BLOB_XY = (40e-6, -30e-6)

    def __init__(
        self,
        *,
        seed: int = 1,
        image_shape: tuple[int, int] = (192, 256),
        die_half_m: float = DIE_HALF_M,
        pitch_m: float = PITCH_M,
        blob_xy: tuple[float, float] = BLOB_XY,
    ) -> None:
        self._shape = image_shape
        self._rng = np.random.default_rng(seed)
        self._die_half = float(die_half_m)
        self._pitch = float(pitch_m)
        self._blob_xy = (float(blob_xy[0]), float(blob_xy[1]))
        self._controls: dict[str, float] = {
            "mag": 150.0,
            "focus": 11.2e-3,
            "stageX": 0.0,
            "stageY": 0.0,
            "dwell": 2.0e-7,
            "hv": 15000.0,
            "stigX": 0.0,
            "stigY": 0.0,
        }
        self._detector = "etd"
        self._actions_used = 0
        self._time_s_used = 0.0
        self._closed = False

    @property
    def actions_used(self) -> int:
        return self._actions_used

    @property
    def time_s_used(self) -> float:
        return self._time_s_used

    @property
    def detector(self) -> str:
        return self._detector

    def get_controls(self) -> Mapping[str, float]:
        return dict(self._controls)

    def set_detector(self, name: str) -> None:
        self._detector = str(name).lower()

    def _tick_action(self, *, time_s: float = 0.0) -> None:
        if self._closed:
            raise RuntimeError("session closed")
        self._actions_used += 1
        self._time_s_used += time_s

    def set(self, **controls: float | str) -> None:
        self._tick_action(time_s=0.01)
        for key, value in controls.items():
            if key == "detector":
                self._detector = str(value).lower()
            else:
                self._controls[key] = float(value)

    def wait(self, seconds: float) -> None:
        if self._closed:
            raise RuntimeError("session closed")
        self._time_s_used += float(seconds)

    def act(self, name: str) -> None:
        self._tick_action(time_s=0.05)
        del name

    def _hv_gain(self) -> float:
        """Light contrast shift so ladder frames are distinguishable offline."""
        hv = float(self._controls.get("hv", 15000.0))
        det = self._detector
        gain = 0.85 + 0.15 * (hv / 30000.0)
        if det == "bse":
            gain *= 1.12
        elif det == "etd" and hv <= 6000.0:
            gain *= 0.92
        return float(gain)

    def acquire(self) -> tuple[np.ndarray, Mapping[str, float | str]]:
        self._tick_action(time_s=0.05)
        h, w = self._shape
        mag = max(self._controls.get("mag", 1.0), 1.0)
        # Twin digest: hfw = 0.127 m / mag
        hfw = 0.127 / mag
        pixel = hfw / w
        half_x = hfw / 2
        half_y = (hfw * h / w) / 2
        sx = self._controls.get("stageX", 0.0)
        sy = self._controls.get("stageY", 0.0)

        # Stub background (low texture).
        image = self._rng.integers(900, 1100, size=(h, w), dtype=np.uint16).astype(
            np.float64
        )

        # Map each pixel to stage coords (image +X ↔ +stageX).
        cols = np.arange(w, dtype=np.float64)
        rows = np.arange(h, dtype=np.float64)
        stage_x = sx + (cols - (w / 2.0)) * pixel
        stage_y = sy + (rows - (h / 2.0)) * pixel
        xx, yy = np.meshgrid(stage_x, stage_y)

        inside = (np.abs(xx) <= self._die_half) & (np.abs(yy) <= self._die_half)
        # Orthogonal metal grid with period ``pitch`` (thin lines → 1× autocorr).
        phase_x = np.mod(xx, self._pitch)
        phase_y = np.mod(yy, self._pitch)
        line_w = 0.12 * self._pitch
        lines = (phase_x < line_w) | (phase_y < line_w)
        die = np.where(lines, 42000.0, 15000.0)
        image = np.where(inside, die, image)

        # Planted bright contaminant.
        bx, by = self._blob_xy
        if abs(bx - sx) <= half_x and abs(by - sy) <= half_y:
            cx = int(round(w / 2 + (bx - sx) / pixel))
            cy = int(round(h / 2 + (by - sy) / pixel))
            rad = max(2, int(round(3e-6 / pixel)))
            y0, y1 = max(0, cy - rad), min(h, cy + rad + 1)
            x0, x1 = max(0, cx - rad), min(w, cx + rad + 1)
            if y0 < y1 and x0 < x1:
                image[y0:y1, x0:x1] = 62000.0

        image = image * self._hv_gain()
        out = np.clip(image, 0, 65535).astype(np.uint16)
        readouts: dict[str, float | str] = {
            **self._controls,
            "hfw": hfw,
            "pixel": pixel,
            "frameTime": 0.05,
            "detector": self._detector,
        }
        return out, readouts

    def submit(self, **answer: float) -> Mapping[str, Any]:
        del answer
        raise RuntimeError("submit is not allowed on a sandbox survey session")

    def close(self) -> None:
        self._closed = True
