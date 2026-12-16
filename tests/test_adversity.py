"""Start adversity sampler + sandbox propose-only hunt."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from sem_hunt.adversity import apply_adversity, clamp_controls, sample_start_adversity
from sem_hunt.agent import run_scripted_hunt
from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.budget import PRACTICE_BUDGET
from sem_hunt.focus import NullFocus
from sem_hunt.policy import VisionHuntPolicy
from sem_hunt.staged_hunt import mock_planted_vision
from sem_hunt.sandbox_adversity import resolve_specimen, run_trial
from sem_hunt.trace import TraceLogger


def test_sample_start_adversity_deterministic():
    a = sample_start_adversity(np.random.default_rng(42))
    b = sample_start_adversity(np.random.default_rng(42))
    assert a.controls == b.controls
    c = sample_start_adversity(np.random.default_rng(43))
    assert a.controls != c.controls


def test_sample_includes_challenge_like_keys():
    adv = sample_start_adversity(np.random.default_rng(7))
    keys = set(adv.controls)
    for required in (
        "stageX",
        "stageY",
        "tilt",
        "rot",
        "srot",
        "wd",
        "focus",
        "bsX",
        "bsY",
        "stigX",
        "stigY",
        "mag",
        "hv",
        "detector",
        "gtX",
        "apX",
    ):
        assert required in keys
    assert adv.controls["gtX"] == 0.0
    assert adv.controls["apX"] == 0.0
    assert adv.controls["focus"] != adv.controls["wd"]
    assert abs(adv.controls["stageX"]) <= 4.0e-4 + 1e-12


def test_clamp_controls_respects_schema_min_max():
    raw = {"stageX": 1.0, "mag": 900}
    schema = {"controls": {"stageX": {"min": -6e-4, "max": 6e-4}, "mag": {}}}
    out = clamp_controls(raw, schema)
    assert out["stageX"] == pytest.approx(6e-4)
    assert out["mag"] == 900


def test_apply_adversity_one_action():
    session = FakeSEMSession(task="try-hunt-gap-particle")
    adv = sample_start_adversity(np.random.default_rng(1))
    before = session.actions_used
    apply_adversity(session, adv)
    assert session.actions_used == before + 1
    assert session._controls["stageX"] == adv.controls["stageX"]
    session.close()


def test_run_scripted_hunt_propose_without_submit(tmp_path: Path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-gap-particle", particle_xy=plant)
    log = TraceLogger(tmp_path / "propose.jsonl", also_stdout=False)
    result = run_scripted_hunt(
        session,
        focus=NullFocus(logger=log),
        policy=VisionHuntPolicy(
            mock_planted_vision(plant), logger=log, max_steps=50
        ),
        logger=log,
        submit=False,
        max_proposals=1,
    )
    session.close()
    assert result["proposed"] is True
    assert result["ok"] is None
    assert "x" in result["answer"] and "y" in result["answer"]
    assert session.last_submit is None
    assert any(e.kind == "proposed_answer" for e in log.events)
    assert not any(e.kind == "submit" for e in log.events)


def test_resolve_specimen_gap_particle():
    assert resolve_specimen("try-hunt-gap-particle", None) == "soimems"
    assert resolve_specimen("try-hunt-gap-particle", "mems") == "mems"


def test_run_trial_dry_run(tmp_path: Path):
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
    )
    assert result["ok"] is True
    assert result["proposed"] is True
    assert (tmp_path / "trial" / "adversity.json").is_file()
    assert (tmp_path / "trial" / "result.json").is_file()
    assert (tmp_path / "trial" / "start_frame.png").is_file()
    assert result["answer"] is not None
