"""Etched locate: square centre, half budget, wall clock. No live twin."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.estimators import (
    etched_answer_from_square,
    etched_may_raise_mag,
    etched_may_zoom,
    etched_verify_mag,
    feature_centre_and_extent,
    mag_for_square_frame,
)
from sem_hunt.staged_hunt import (
    config_for_task,
    etched_align_aperture,
    etched_finish_sharp,
    frame_shift_px,
    mock_planted_vision,
    run_staged_hunt,
)
from sem_hunt.trace import TraceLogger
from sem_hunt.etched_practice import (
    PLAN_HUNT_ACTIONS,
    PLAN_HUNT_WALL_S,
    WallSession,
    authorize_write,
    campaign_is_go,
    centres_agree,
    correction_allows,
    draws_new_pose,
    explore_allows,
    framed_hole,
    run_etched_practice,
    run_sandbox_campaign,
    server_clock,
)


class _ColumnSession:
    """Records control writes. Frames are blank, so the sharpness score is flat."""

    def __init__(self, controls: dict | None = None, schema: dict | None = None) -> None:
        self.controls = {
            "focus": 0.01,
            "wd": 0.01,
            "stigX": 0.0,
            "stigY": 0.0,
            "dwell": 1e-6,
        }
        if controls:
            self.controls.update(controls)
        self.schema_doc = schema
        self.writes: list[dict] = []

    def get_controls(self) -> dict:
        return dict(self.controls)

    def schema(self) -> dict | None:
        return self.schema_doc

    def set(self, **controls) -> None:
        self.writes.append(dict(controls))
        self.controls.update(controls)

    def acquire(self):
        shift = int(round((float(self.controls.get("focus") or 0.0) - 0.01) / 80e-6))
        shift = int(shift * float(self.controls.get("apX") or 0.0) / 0.4 * 5.0)
        image = np.zeros((96, 96), dtype=np.uint16)
        image[40:56, 30:50] = 50000
        return np.roll(image, shift, axis=1), {}


def test_focus_is_parked_before_either_stigmation_axis():
    session = _ColumnSession()
    etched_finish_sharp(session, dwell_s=5e-7)
    saw_focus = False
    saw_stig_x = False
    saw_stig = False
    focus_after_stig = False
    for write in session.writes:
        keys = set(write) - {"dwell"}
        if not keys:
            continue
        assert not ({"stigX", "stigY"} <= keys)
        if "focus" in keys:
            assert "stigX" not in keys and "stigY" not in keys
            saw_focus = True
            if saw_stig:
                focus_after_stig = True
        if "stigX" in keys or "stigY" in keys:
            assert saw_focus
            if "stigY" in keys:
                assert saw_stig_x
            if "stigX" in keys:
                saw_stig_x = True
            saw_stig = True
    assert saw_stig_x and focus_after_stig


def test_aperture_stays_when_the_focus_rock_does_not_slide():
    session = _ColumnSession(
        controls={"apX": 0.0, "apY": 0.0},
        schema={
            "controls": [
                {"key": "apX", "min": -1.0, "max": 1.0},
                {"key": "apY", "min": -1.0, "max": 1.0},
            ]
        },
    )
    etched_align_aperture(session)
    assert session.controls["apX"] == 0.0
    assert session.controls["apY"] == 0.0
    assert not any("apX" in write or "apY" in write for write in session.writes)


def test_aperture_steps_when_the_focus_rock_slides():
    session = _ColumnSession(
        controls={"apX": 0.4, "apY": 0.0},
        schema={
            "controls": [
                {"key": "apX", "min": -1.0, "max": 1.0},
                {"key": "apY", "min": -1.0, "max": 1.0},
            ]
        },
    )
    etched_align_aperture(session)
    assert session.controls["apX"] < 0.4
    assert "stigX" not in session.controls or session.controls["stigX"] == 0.0
    assert not any("stigX" in write or "stigY" in write for write in session.writes)


def test_frame_shift_measures_a_lateral_slide():
    image = np.zeros((96, 96), dtype=np.float64)
    image[40:56, 30:50] = 1.0
    du, dv = frame_shift_px(image, np.roll(image, 6, axis=1))
    assert abs(float(np.hypot(du, dv)) - 6.0) <= 1.0


def test_etched_hunt_proposes_the_square_centre(tmp_path: Path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(
        task="try-hunt-patch-etched",
        particle_xy=plant,
        image_shape=(256, 256),
    )
    session.set(stageX=plant[0], stageY=plant[1], tilt=0.0, rot=0.0, srot=0.0)
    log = TraceLogger(tmp_path / "etched.jsonl", also_stdout=False)
    cfg = config_for_task(
        "try-hunt-patch-etched",
        profile="default",
        grid_half=0,
        coarse_coverage=False,
        manual_focus=False,
        burn_to_target=False,
        out_dir=tmp_path / "staged",
    )
    result = run_staged_hunt(
        session,
        config=cfg,
        vision=mock_planted_vision(plant),
        logger=log,
        submit=False,
    )
    session.close()
    answer = result.get("answer") or {}
    estimate = result.get("estimate") or {}
    assert estimate.get("estimator") == "etched_square"
    assert "value" not in answer
    assert abs(float(answer["x"]) - plant[0]) < 3e-6
    assert abs(float(answer["y"]) - plant[1]) < 3e-6


def test_survey_box_does_not_authorize_a_half_width_zoom():
    half = mag_for_square_frame(mag=200.0, span_px=96.0, width=1024, height=768)
    aimed = etched_verify_mag(mag=200.0, span_px=96.0, texture_checked=False)
    assert half is not None and aimed is not None
    assert aimed == 400.0
    assert aimed < half
    assert etched_may_raise_mag(96.0, texture_checked=False) is True
    assert etched_may_raise_mag(96.0, texture_checked=True) is False
    assert etched_may_raise_mag(10.0, texture_checked=True) is True
    assert etched_verify_mag(mag=200.0, span_px=10.0, texture_checked=True) == 300.0
    assert etched_verify_mag(mag=200.0, span_px=96.0, texture_checked=True) is None


def test_zoom_waits_until_the_hole_is_at_the_image_centre():
    hit = {
        "u": 412.0,
        "v": 450.0,
        "radius_px": 48.0,
        "stage_x": 1.0e-4,
        "stage_y": -2.0e-4,
    }
    # 100 px off a 1024-wide frame at the mag-200 pixel is far outside 3 µm.
    # A stage command that matches the readout does not shrink that distance.
    answer = etched_answer_from_square(hit, width=1024, height=768, pixel_m=6.20117e-7)
    assert answer is not None
    assert answer["offset_m"] > 3e-6
    assert etched_may_zoom(answer["offset_m"], 3e-6) is False
    assert etched_may_zoom(1.0e-6, 3e-6) is True
    assert etched_may_zoom(None, 3e-6) is False


def test_square_centre_is_not_the_pillar_mass():
    image = np.full((256, 256), 8000.0)
    image[20:180, 10:90] = 60000.0
    mass = feature_centre_and_extent(image)
    assert mass is not None
    mass_u, mass_v, _extent = mass
    hit = {
        "u": 180.0,
        "v": 140.0,
        "radius_px": 36.0,
        "stage_x": 1.2e-4,
        "stage_y": -2.5e-4,
        "keep": True,
    }
    answer = etched_answer_from_square(hit, width=256, height=256, pixel_m=7.0e-8)
    assert answer is not None
    assert answer["x"] == 1.2e-4
    assert answer["y"] == -2.5e-4
    assert answer["extent_px"] == 72.0
    assert abs(mass_u - hit["u"]) > 40.0
    assert abs(mass_v - hit["v"]) > 20.0


def test_explore_refuses_a_hunt_past_half_wall_or_actions():
    assert explore_allows(170, 480.0, hunt_actions=35, hunt_wall_s=113.0) is True
    assert explore_allows(170, 500.0, hunt_actions=35, hunt_wall_s=113.0) is False
    assert explore_allows(190, 100.0, hunt_actions=35, hunt_wall_s=113.0) is False
    assert explore_allows(0, None, hunt_actions=35, hunt_wall_s=113.0) is False


def test_sim_used_does_not_authorize_a_write_past_wall():
    class _Clock:
        def twin_state(self) -> dict[str, float]:
            return {"actions_used": 50, "sim_used": 100.0, "time_used": 1300.0}

    clock = _Clock()
    actions, wall = server_clock(clock)
    assert actions == 50
    assert wall == 1300.0
    assert authorize_write(clock) is False

    class _SimOnly:
        def twin_state(self) -> dict[str, float]:
            return {"actions_used": 10, "sim_used": 20.0}

    assert server_clock(_SimOnly())[1] is None
    assert authorize_write(_SimOnly()) is False


def test_framed_gate_fail_stays_on_stage_and_a_miss_does_not():
    framed = {
        "answer": {"x": 1.0e-4, "y": -2.0e-4},
        "estimate": {"estimator": "etched_square", "framed": True, "extent_px": 10.0},
        "sharp": {"gate_ok": False, "gate_reasons": ["extent 10 px < 15"]},
    }
    miss = {
        "answer": None,
        "sharp": {
            "gate_ok": False,
            "gate_reasons": ["search did not put the target class in frame"],
        },
    }
    assert framed_hole(framed) is True
    assert draws_new_pose(framed) is False
    assert framed_hole(miss) is False
    assert draws_new_pose(miss) is True


def test_practice_stops_inside_the_half_and_one_correction(tmp_path: Path):
    session = WallSession()
    poses: list[bool] = []

    def hunt(sess: WallSession, trial_dir: Path, index: int, *, pose: bool, seed: int) -> dict:
        del trial_dir, index, seed
        poses.append(bool(pose))
        sess.actions_used += PLAN_HUNT_ACTIONS
        sess.time_used += PLAN_HUNT_WALL_S
        sess.sim_used += 10.0
        return {
            "answer": None,
            "sharp": {
                "gate_ok": False,
                "gate_reasons": ["search did not put the target class in frame"],
            },
        }

    summary = run_etched_practice(
        tmp_path,
        live=False,
        session_factory=lambda: session,
        hunt_fn=hunt,
        require_go=False,
    )
    assert summary["submitted"] is False
    assert summary["explore_hunts"] == 5
    assert summary["correction_hunts"] == 1
    assert float(summary["server_s"]) == 6 * PLAN_HUNT_WALL_S
    assert float(summary["server_s"]) < 1200.0
    assert all(poses)
    assert not explore_allows(
        int(summary["server_actions"]),
        float(summary["server_s"]),
        hunt_actions=PLAN_HUNT_ACTIONS,
        hunt_wall_s=PLAN_HUNT_WALL_S,
    )


def test_framed_correction_does_not_draw_a_new_pose(tmp_path: Path):
    session = WallSession()
    poses: list[bool] = []

    def hunt(sess: WallSession, trial_dir: Path, index: int, *, pose: bool, seed: int) -> dict:
        del trial_dir, index, seed
        poses.append(bool(pose))
        sess.actions_used += PLAN_HUNT_ACTIONS
        sess.time_used += PLAN_HUNT_WALL_S
        return {
            "answer": {"x": 1.0e-4, "y": -2.0e-4},
            "estimate": {"estimator": "etched_square", "framed": True, "error_m": 1.0e-7, "extent_px": 10.0},
            "sharp": {"gate_ok": False, "gate_reasons": ["extent 10.0 px < 15.0"]},
        }

    summary = run_etched_practice(
        tmp_path,
        live=False,
        session_factory=lambda: session,
        hunt_fn=hunt,
        require_go=False,
    )
    assert summary["submitted"] is False
    assert poses[0] is True
    assert poses[1:] == [False] * (len(poses) - 1)
    assert summary["correction_hunts"] == 1


def test_gate_pass_submits_xy_once(tmp_path: Path):
    session = WallSession()

    def hunt(sess: WallSession, trial_dir: Path, index: int, *, pose: bool, seed: int) -> dict:
        del trial_dir, index, pose, seed
        sess.actions_used += PLAN_HUNT_ACTIONS
        sess.time_used += PLAN_HUNT_WALL_S
        return {
            "answer": {"x": 1.25e-4, "y": -3.5e-5},
            "estimate": {
                "estimator": "etched_square",
                "framed": True,
                "error_m": 7.0e-8,
                "extent_px": 80.0,
            },
            "sharp": {"gate_ok": True, "gate_reasons": []},
        }

    summary = run_etched_practice(
        tmp_path,
        live=False,
        session_factory=lambda: session,
        hunt_fn=hunt,
        require_go=False,
    )
    assert summary["submitted"] is True
    assert summary["explore_hunts"] == 1
    assert session.submitted == {"x": 1.25e-4, "y": -3.5e-5}
    assert "value" not in (session.submitted or {})


def test_same_seed_centres_and_a_fresh_miss_are_go(tmp_path: Path):
    centres = [(1.0e-4, -2.0e-4), (1.0e-4 + 0.4e-6, -2.0e-4)]
    assert centres_agree(centres) is True
    assert centres_agree([(0.0, 0.0), (2.0e-6, 0.0)]) is False
    assert campaign_is_go(centres, "miss") is True
    assert campaign_is_go(centres, "gate_fail") is False
    assert correction_allows(200, 700.0, hunt_actions=35, hunt_wall_s=113.0) is True
    assert correction_allows(200, 1100.0, hunt_actions=35, hunt_wall_s=113.0) is False

    calls: list[int] = []

    def hunt(sess: WallSession, trial_dir: Path, index: int, *, pose: bool, seed: int) -> dict:
        del sess, trial_dir, pose
        calls.append(int(seed))
        x = 1.0e-4 if seed == 7 else 4.0e-4
        passed = seed == 7 or index > 0
        if seed == 9:
            return {
                "answer": None,
                "sharp": {
                    "gate_ok": False,
                    "gate_reasons": ["search did not put the target class in frame"],
                },
            }
        return {
            "answer": {"x": x, "y": -2.0e-4},
            "estimate": {"estimator": "etched_square", "framed": True, "error_m": 1.0e-7, "extent_px": 40.0},
            "sharp": {"gate_ok": passed, "gate_reasons": [] if passed else ["extent short"]},
        }

    summary = run_sandbox_campaign(
        tmp_path,
        live=False,
        same_seed=7,
        fresh_seed=9,
        max_same=4,
        hunt_fn=hunt,
    )
    assert summary["go"] is True
    assert summary["dry_run"] is True
    assert summary["n_centres"] == 2
    assert (tmp_path / "campaign_report.md").is_file()
    assert calls[:2] == [7, 7]
    assert calls[-1] == 9
