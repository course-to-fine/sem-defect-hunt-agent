"""Manual focus / sharpness helpers (no autoFocus)."""

from __future__ import annotations

import numpy as np

from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.manual_focus import (
    ManualFocusConfig,
    ManualFocusSweep,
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
