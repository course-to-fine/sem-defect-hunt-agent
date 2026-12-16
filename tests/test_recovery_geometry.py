"""Recovery + untilted pixel→stage guards."""

from __future__ import annotations

import pytest

from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.geometry import (
    PoseGuardError,
    assert_untilted_for_geometry,
    hit_to_stage,
    pixel_to_stage,
    pose_is_untilted,
)
from sem_hunt.recovery import recover_pose


def test_pixel_to_stage_guide_sign():
    sx, sy = pixel_to_stage(
        0, 384, stage_x=0.0, stage_y=0.0, pixel=1e-6, width=1024, height=768
    )
    assert sx > 0


def test_pose_guard_refuses_tilt():
    with pytest.raises(PoseGuardError):
        assert_untilted_for_geometry({"tilt": 0.4, "rot": 0.0, "srot": 0.0})


def test_hit_to_stage_with_guard():
    out = hit_to_stage(
        512,
        384,
        stage_x=1e-4,
        stage_y=-2e-4,
        pixel=1e-6,
        width=1024,
        height=768,
        pose={"tilt": 0.0, "rot": 0.0, "srot": 0.0},
    )
    assert out["stage_x"] == pytest.approx(1e-4)
    assert out["stage_y"] == pytest.approx(-2e-4)


def test_recover_pose_untilts_and_matches_focus_to_wd():
    session = FakeSEMSession(task="try-hunt-gap-particle")
    session.set(tilt=0.4, rot=1.2, srot=-0.5, focus=0.0105, wd=0.0112)
    before_actions = session.actions_used
    result = recover_pose(session, beam_shift_reset=True)
    assert result.untilted
    assert pose_is_untilted(session.get_controls())
    assert session.get_controls()["focus"] == pytest.approx(0.0112)
    # One set + optional beamShiftReset
    assert session.actions_used >= before_actions + 1
    assert result.controls_set["tilt"] == 0.0
    session.close()
