"""Manual focus / sharpness helpers (no autoFocus)."""

from __future__ import annotations

import numpy as np

from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.manual_focus import (
    ManualFocusConfig,
    ManualFocusSweep,
    cross_gradient_energy,
    focus_peak_centroid,
    is_significant,
    laplacian_variance,
)
from sem_hunt.trace import TraceLogger


def test_laplacian_variance_positive():
    rng = np.random.default_rng(0)
    sharp = rng.normal(20000, 5000, size=(64, 64)).astype(np.float64)
    blur = np.full((64, 64), 20000.0)
    assert laplacian_variance(sharp) > laplacian_variance(blur)


def test_manual_focus_sweep_runs(tmp_path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(focus=0.010, wd=0.0112, stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "f.jsonl", also_stdout=False)
    sweep = ManualFocusSweep(
        config=ManualFocusConfig(
            coarse_steps=5, fine_steps=3, stig_steps=1, do_stig=True
        ),
        logger=log,
    )
    result = sweep.run(session)
    session.close()
    assert result.best_focus > 0
    assert len(result.steps) >= 5
    assert result.best_score >= 0


def _scene(shape: tuple[int, int] = (192, 256)) -> np.ndarray:
    """Bars with sharp edges, like metal lines on a die."""
    img = np.full(shape, 15000.0)
    img[:, 40::48] = 30000.0
    img[:, 41::48] = 30000.0
    img[:, 42::48] = 30000.0
    img[:, 43::48] = 30000.0
    return img


def _blur(img: np.ndarray, width: int) -> np.ndarray:
    kernel = np.ones(width) / width
    return np.apply_along_axis(lambda r: np.convolve(r, kernel, mode="same"), 1, img)


def test_cross_gradient_energy_is_zero_on_noise():
    """Shot noise alone must not score: that is what drove a13 off focus."""
    rng = np.random.default_rng(1)
    zs = []
    for _ in range(40):
        a = rng.normal(15000, 6000, size=(192, 256))
        b = rng.normal(15000, 6000, size=(192, 256))
        score, sigma = cross_gradient_energy(a, b)
        assert sigma > 0
        assert not is_significant(score, sigma)
        zs.append(score / sigma)
    assert abs(float(np.mean(zs))) < 0.5
    assert float(np.std(zs)) < 1.5


def test_cross_gradient_energy_resolves_edges_under_noise():
    rng = np.random.default_rng(2)
    scene = _scene()
    noisy = lambda img: img + rng.normal(0, 6000, size=img.shape)  # noqa: E731
    sharp, sharp_sigma = cross_gradient_energy(noisy(scene), noisy(scene))
    soft, soft_sigma = cross_gradient_energy(noisy(_blur(scene, 41)), noisy(_blur(scene, 41)))
    assert is_significant(sharp, sharp_sigma)
    assert sharp > soft + 4.0 * float(np.hypot(sharp_sigma, soft_sigma))
    # The single-frame Laplacian cannot tell these apart at this noise level.
    lap_sharp = laplacian_variance(noisy(scene))
    lap_soft = laplacian_variance(noisy(_blur(scene, 41)))
    assert abs(lap_sharp - lap_soft) / lap_soft < 0.1


def test_focus_peak_centroid():
    focus = np.linspace(-800e-6, 800e-6, 9)
    score = 9.0 * np.exp(-0.5 * ((focus + 100e-6) / 150e-6) ** 2)
    peak = focus_peak_centroid(list(zip(focus, score)))
    assert peak is not None
    assert abs(peak + 100e-6) < 30e-6
    assert focus_peak_centroid([(0.0, 1.0), (1e-4, 1.0)]) is None
    assert focus_peak_centroid([(f, 0.0) for f in focus]) is None


class _DefocusSession:
    """Bar scene whose blur grows with ``|focus - best|``; heavy shot noise."""

    def __init__(self, *, best: float, focus: float, wd: float, structured: bool = True):
        self._rng = np.random.default_rng(3)
        self._best = best
        self._structured = structured
        self._controls = {"focus": focus, "wd": wd, "stigX": 0.0, "stigY": 0.0, "dwell": 1e-6}
        self.actions_used = 0
        self.time_s_used = 0.0

    def get_controls(self):
        return dict(self._controls)

    def set(self, **controls):
        self.actions_used += 1
        self._controls.update(controls)

    def acquire(self):
        self.time_s_used += 0.1
        img = _scene() if self._structured else np.full((192, 256), 15000.0)
        width = 1 + 2 * int(abs(self._controls["focus"] - self._best) / 25e-6)
        if width > 1:
            img = _blur(img, width)
        return img + self._rng.normal(0, 6000, size=img.shape), {}


def test_sweep_finds_focus_through_noise():
    wd = 0.0100
    best = wd - 100e-6
    session = _DefocusSession(best=best, focus=wd + 700e-6, wd=wd)
    sweep = ManualFocusSweep(
        config=ManualFocusConfig(coarse_steps=9, fine_steps=11, do_stig=False)
    )
    result = sweep.run(session)
    assert result.moved
    assert abs(result.best_focus - best) < 60e-6
    assert session.get_controls()["focus"] == result.best_focus
    assert is_significant(result.best_score, result.best_sigma)


def test_sweep_stays_put_on_featureless_view():
    """No structure, no evidence: focus must stay where it was (a13 moved 1.2 mm)."""
    wd = 0.0100
    start = wd + 300e-6
    session = _DefocusSession(best=wd, focus=start, wd=wd, structured=False)
    sweep = ManualFocusSweep(
        config=ManualFocusConfig(coarse_steps=9, fine_steps=11, do_stig=True)
    )
    result = sweep.run(session)
    assert not result.moved
    assert result.best_focus == start
    assert result.peak_focus is None
    assert session.get_controls()["focus"] == start
