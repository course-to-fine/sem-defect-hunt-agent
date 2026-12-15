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
    ) -> None:
        self.task = get_task(task) if isinstance(task, str) else task
        self.truth = Answer(x=particle_xy[0], y=particle_xy[1], value=particle_value)
        self._shape = image_shape
        self._rng = np.random.default_rng(seed)
        self._controls: dict[str, float] = {
            "mag": 500.0,
            "focus": 11.2e-3,
            "stageX": 0.0,
            "stageY": 0.0,
            "stigX": 0.0,
            "stigY": 0.0,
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

    def _tick_action(self, *, time_s: float = 0.0) -> None:
        if self._closed:
            raise RuntimeError("session closed")
        self._actions_used += 1
        self._time_s_used += time_s

    def set(self, **controls: float) -> None:
        self._tick_action(time_s=0.01)
        for key, value in controls.items():
            self._controls[key] = float(value)

    def wait(self, seconds: float) -> None:
        if self._closed:
            raise RuntimeError("session closed")
        self._time_s_used += float(seconds)

    def act(self, name: str) -> None:
        self._tick_action(time_s=0.05)
        if name == "autoFocus":
            self._controls["focus"] = 11.2e-3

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
        # Project particle into the FOV (image +X ↔ +stageX for BlobHuntPolicy).
        ox = tx - sx
        oy = ty - sy
        half_x = hfw / 2
        half_y = (hfw * h / w) / 2
        if abs(ox) <= half_x and abs(oy) <= half_y:
            cx = int(round(w / 2 + ox / pixel))
            cy = int(round(h / 2 + oy / pixel))
            # Larger on-screen blob at higher mag (visibility floor ~15 px).
            rad = max(1, min(h, w) // 16 + int(mag / 400))
            y0, y1 = max(0, cy - rad), min(h, cy + rad + 1)
            x0, x1 = max(0, cx - rad), min(w, cx + rad + 1)
            if y0 < y1 and x0 < x1:
                image[y0:y1, x0:x1] = 50000
        readouts: dict[str, float] = {
            **self._controls,
            "hfw": hfw,
            "pixel": pixel,
        }
        return image, readouts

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
