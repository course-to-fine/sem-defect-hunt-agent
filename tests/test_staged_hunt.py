"""Staged vision hunt dry-run (mock vision; no Anthropic)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sem_hunt.adversity import apply_adversity, sample_start_adversity
from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.budget import PRACTICE_BUDGET
from sem_hunt.budget_estimate import estimate_vision_hunt
from sem_hunt.sandbox_adversity import run_trial
from sem_hunt.staged_hunt import (
    StagedHuntConfig,
    mock_planted_vision,
    plan_coarse_grid,
    run_staged_hunt,
)
from sem_hunt.trace import TraceLogger
from sem_hunt.vision_prompts import LOCATE_PROMPT_VERSION
import numpy as np


def test_plan_coarse_grid_3x3():
    pts = plan_coarse_grid(centre_x=0.0, centre_y=0.0, hfw=100e-6, grid_half=1)
    assert len(pts) == 9


def test_estimate_vision_hunt_formula():
    est = estimate_vision_hunt(grid_half=1, stack_frames=2)
    assert est.kind == "vision_hunt"
    assert est.n_tiles == 9
    assert est.actions > 0
    assert est.assumptions["vision_calls"] == 9 + 1
    assert est.as_dict()["vs_practice"]["actions_frac"] < 1.0


def test_staged_hunt_mock_proposes(tmp_path: Path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-gap-particle", particle_xy=plant)
    # Mild adversity then recover path inside staged hunt.
    session.set(tilt=0.35, rot=0.8, srot=-0.4, focus=0.010, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "trace.jsonl", also_stdout=False)
    result = run_staged_hunt(
        session,
        config=StagedHuntConfig(
            task_id="try-hunt-gap-particle",
            budget=PRACTICE_BUDGET,
            grid_half=1,
            stack_frames=2,
            out_dir=tmp_path / "staged",
        ),
        vision=mock_planted_vision(plant),
        logger=log,
    )
    session.close()
    assert result["ok"] is True
    assert result["answer"] is not None
    assert "x" in result["answer"] and "y" in result["answer"]
    assert result["prompt_version"] == LOCATE_PROMPT_VERSION
    assert result["vision_usage"] is not None
    assert any(s["name"] == "recover" for s in result["stages"])
    assert session.last_submit is None
    assert abs(result["answer"]["x"] - plant[0]) < 5e-6
    assert abs(result["answer"]["y"] - plant[1]) < 5e-6


def test_run_trial_staged_dry(tmp_path: Path):
    result = run_trial(
        task_id="try-hunt-gap-particle",
        specimen="soimems",
        twin_seed=3,
        master_rng=np.random.default_rng(99),
        budget=PRACTICE_BUDGET,
        max_proposals=1,
        trial_dir=tmp_path / "trial",
        dry_run=True,
        quiet=True,
        engine="staged-vision",
        grid_half=1,
        stack_frames=2,
    )
    assert result["engine"] == "staged-vision"
    assert result["ok"] is True
    assert result["answer"] is not None
    assert result["budget_delta"] is not None
    assert (tmp_path / "trial" / "result.json").is_file()
    assert result.get("prompt_version") == LOCATE_PROMPT_VERSION
