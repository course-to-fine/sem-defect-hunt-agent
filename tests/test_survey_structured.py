"""Offline checks for the structured-survey focus and tone parks."""

from __future__ import annotations

import numpy as np

from sem_hunt.survey_structured import edge_sharpness, park_focus, park_tone


def _blur(image: np.ndarray, radius: int) -> np.ndarray:
    out = np.asarray(image, dtype=np.float64)
    for _ in range(max(1, radius)):
        padded = np.pad(out, 1, mode="edge")
        out = (
            padded[:-2, 1:-1]
            + padded[1:-1, 1:-1]
            + padded[2:, 1:-1]
            + padded[1:-1, :-2]
            + padded[1:-1, 2:]
        ) / 5.0
    return out


def test_binned_edge_is_sharper_than_a_blur():
    sharp = np.zeros((128, 128), dtype=np.float64)
    sharp[:, 64:] = 20000.0
    blur = _blur(sharp, 8)
    assert edge_sharpness(sharp) > edge_sharpness(blur) * 1.4


class _Column:
    def __init__(self) -> None:
        self.focus = 0.0112
        self.contrast = 10.0
        self.brightness = 0.0
        self.stigX = 0.0
        self.stigY = 0.0
        self.actions_used = 0
        self.time_s_used = 0.0

    def get_controls(self) -> dict[str, float]:
        return {
            "focus": self.focus,
            "wd": 0.0112,
            "contrast": self.contrast,
            "brightness": self.brightness,
            "stigX": self.stigX,
            "stigY": self.stigY,
        }

    def set(self, **controls: float) -> None:
        self.actions_used += 1
        for key, value in controls.items():
            setattr(self, key, float(value))

    def acquire(self) -> tuple[np.ndarray, dict[str, float]]:
        self.actions_used += 1
        img = np.zeros((128, 128), dtype=np.float64)
        img[:, 64:] = 4000.0 + 80.0 * self.contrast
        radius = 1 + int(abs(self.focus - 0.010) / 2.0e-4)
        img = _blur(img, radius)
        img = np.clip(img + self.brightness * 100.0, 0, 65535)
        return img.astype(np.uint16), {"focus": self.focus, "contrast": self.contrast}


def test_focus_park_leaves_the_working_distance():
    session = _Column()
    parked = park_focus(session)
    assert abs(parked["focus"] - 0.010) < 3.0e-4
    assert parked["focus"] != parked["start_focus"]
    assert session.focus == parked["focus"]
    assert session.stigX == 0.0 and session.stigY == 0.0


def test_tone_park_raises_a_flat_frame():
    session = _Column()
    session.focus = 0.010
    parked = park_tone(session)
    assert parked["step"] > 1000.0
    assert parked["rails"] <= 0.02
    assert parked["contrast"] >= 20.0
