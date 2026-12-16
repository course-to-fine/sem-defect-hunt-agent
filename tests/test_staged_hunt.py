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
        submit=False,
    )
    session.close()
    assert result["ok"] is True
    assert result["submitted"] is False
    assert result["answer"] is not None
    assert "x" in result["answer"] and "y" in result["answer"]
    assert result["prompt_version"] == LOCATE_PROMPT_VERSION
    assert result["vision_usage"] is not None
    assert any(s["name"] == "recover" for s in result["stages"])
    assert session.last_submit is None
    assert abs(result["answer"]["x"] - plant[0]) < 5e-6
    assert abs(result["answer"]["y"] - plant[1]) < 5e-6


def test_deep_hunt_config_defaults():
    from sem_hunt.staged_hunt import deep_hunt_config

    cfg = deep_hunt_config(task_id="try-hunt-particle-find")
    assert cfg.profile == "deep"
    assert cfg.manual_focus is True
    assert cfg.grid_half == 2
    assert cfg.require_refine_hit is True
    assert cfg.reject_geometry is True
    assert cfg.governor is not None


def test_deep_refuse_submit_without_refine_hit(tmp_path: Path):
    """When vision returns no hits after coarse, require_refine_hit blocks submit."""
    from sem_hunt.budget_governor import make_governor
    from sem_hunt.staged_hunt import deep_hunt_config
    from sem_hunt.vision_detect import VisionHit
    from sem_hunt.vision_prompts import LocatePromptSpec

    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(tilt=0.0, rot=0.0, srot=0.0, focus=0.0112, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "refuse.jsonl", also_stdout=False)

    calls = {"n": 0}

    def vision_empty_after_coarse(gray, spec: LocatePromptSpec, readouts):
        calls["n"] += 1
        # First few calls (coarse cells) return a hit; later mid/refine empty.
        if calls["n"] <= 9:
            return mock_planted_vision(plant)(gray, spec, readouts)
        raw = '{"detections":[]}'
        return [], {"input_tokens": 0, "output_tokens": 0}, raw

    cfg = deep_hunt_config(
        task_id="try-hunt-particle-find",
        grid_half=1,
        refine_stack_frames=2,
        burn_to_target=False,
        dual_detector_confirm=False,
        manual_focus=False,
        governor=make_governor(use_phase2_prior=False),
        out_dir=tmp_path / "refuse_staged",
    )
    result = run_staged_hunt(
        session,
        config=cfg,
        vision=vision_empty_after_coarse,
        logger=log,
        submit=True,
    )
    session.close()
    assert result["submitted"] is False
    assert result.get("error") or (result.get("sharp") or {}).get("gate_ok") is False


def test_staged_hunt_deep_dry_proposes(tmp_path: Path):
    from sem_hunt.budget_governor import make_governor
    from sem_hunt.staged_hunt import deep_hunt_config

    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(tilt=0.1, rot=0.0, srot=0.0, focus=0.010, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "deep.jsonl", also_stdout=False)
    cfg = deep_hunt_config(
        task_id="try-hunt-particle-find",
        grid_half=1,
        refine_stack_frames=2,
        burn_to_target=False,
        dual_detector_confirm=False,
        governor=make_governor(use_phase2_prior=False),
        out_dir=tmp_path / "deep_staged",
    )
    # Shrink focus for FakeSEM action budget.
    result = run_staged_hunt(
        session,
        config=cfg,
        vision=mock_planted_vision(plant),
        logger=log,
        submit=False,
    )
    session.close()
    assert result["answer"] is not None
    assert result["profile"] == "deep"
    assert any(s["name"] == "focus_coarse" for s in result["stages"])


def test_staged_hunt_mock_submits(tmp_path: Path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(tilt=0.1, rot=0.0, srot=0.0, focus=0.010, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "trace_submit.jsonl", also_stdout=False)
    result = run_staged_hunt(
        session,
        config=StagedHuntConfig(
            task_id="try-hunt-particle-find",
            budget=PRACTICE_BUDGET,
            grid_half=1,
            stack_frames=2,
            out_dir=tmp_path / "staged_submit",
        ),
        vision=mock_planted_vision(plant),
        logger=log,
        submit=True,
    )
    session.close()
    assert result["ok"] is True
    assert result["submitted"] is True
    assert result["submit_result"] is not None
    assert session.last_submit is not None
    assert any(s["name"] == "submit" for s in result["stages"])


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
