"""Offline answer-shape smoke for every practice task. No twin, no submit."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from sem_hunt.budget import PRACTICE_BUDGET
from sem_hunt.sandbox_adversity import run_trial
from sem_hunt.staged_hunt import mock_planted_vision
from sem_hunt.task_profile import KeepRule, profile_for, specimen_for
from sem_hunt.tasks import TASKS, AnswerKind
from sem_hunt.vision_prompts import LocatePromptSpec

# Cone angle is a measure task with no radian helper yet. Smoke locks x, y.
_LOCATE_SHAPED = {
    task.practice_id
    for task in TASKS
    if task.kind is AnswerKind.LOCATE or task.practice_id == "try-hunt-cone-angle"
}


@pytest.mark.parametrize("task_id", [task.practice_id for task in TASKS])
def test_mock_emits_the_profile_keep_class(task_id: str):
    prof = profile_for(task_id)
    vision = mock_planted_vision((0.0, 0.0))
    gray = np.zeros((32, 32), dtype=np.uint16)
    spec = LocatePromptSpec(
        task_id=task_id,
        width_px=32,
        height_px=32,
        pixel_m=1e-7,
        stage_x_m=0.0,
        stage_y_m=0.0,
    )
    hits, _usage, _raw = vision(gray, spec, {"pixel": 1e-7, "stageX": 0.0, "stageY": 0.0})
    assert len(hits) == 1
    assert hits[0].object_class == prof.allow_classes[0]
    if prof.keep_rule is KeepRule.COMPACT_PARTICLE:
        assert hits[0].morphology == "compact"
    else:
        assert hits[0].morphology == "unknown"
    if prof.keep_rule is KeepRule.ANOMALOUS_SQUARE:
        assert hits[0].radius_px == 40.0


@pytest.mark.parametrize("task_id", [task.practice_id for task in TASKS])
def test_dry_run_proposes_the_task_answer_shape(task_id: str, tmp_path: Path):
    result = run_trial(
        task_id=task_id,
        specimen=specimen_for(task_id),
        twin_seed=11,
        master_rng=np.random.default_rng(11),
        budget=PRACTICE_BUDGET,
        max_proposals=1,
        trial_dir=tmp_path / task_id,
        dry_run=True,
        quiet=True,
        engine="staged-vision",
        grid_half=1,
        stack_frames=1,
        profile="default",
    )
    answer = result["answer"]
    assert result["dry_run"] is True
    assert answer is not None
    if task_id in _LOCATE_SHAPED:
        assert "x" in answer and "y" in answer
        assert "value" not in answer
    else:
        assert answer["value"] > 0
        assert "x" not in answer and "y" not in answer
