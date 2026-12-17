"""Unetched series: agreement, watchdog, dry-run block. No live twin."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from sem_hunt.adversity import sample_start_adversity
from sem_hunt.estimators import fit_span_along
from sem_hunt.unetched_series import (
    GOAL_S,
    UNETCHED_MAG_CHOICES,
    UNETCHED_MAG_RANGE,
    _row_from_result,
    accepted_cluster_section,
    agreement_status,
    close_orphan_sandboxes,
    main,
    render_hour_report,
    render_series_report,
    run_once,
    run_series,
    score_rows,
)


def _square(angle: float, *, half: float = 40.0) -> np.ndarray:
    height, width = 200, 240
    yy, xx = np.indices((height, width))
    cx = (width - 1) / 2.0
    cy = (height - 1) / 2.0
    du = (xx - cx) * np.cos(angle) + (yy - cy) * np.sin(angle)
    dv = -(xx - cx) * np.sin(angle) + (yy - cy) * np.cos(angle)
    image = np.full((height, width), 1000.0)
    image[(np.abs(du) <= half) & (np.abs(dv) <= half)] = 20000.0
    return image


def test_span_along_normal_matches_a_rotated_square():
    upright = fit_span_along(_square(0.0), angle_rad=0.0, pixel_m=1e-7, mag=1000.0)
    tilted = fit_span_along(_square(0.4), angle_rad=0.4, pixel_m=1e-7, mag=1000.0)
    assert upright is not None and tilted is not None
    assert abs(upright.span_px - 80.0) < 4.0
    assert abs(tilted.span_px - upright.span_px) < 4.0
    assert upright.value_m == upright.span_px * 1e-7


def test_agreement_ignores_a_fixed_length():
    close = (50e-6, 0.2e-6)
    assert agreement_status([close, close]) == ["pending", "pending"]
    assert agreement_status([close, close, close]) == ["pass", "pass", "pass"]
    far = (60e-6, 0.01e-6)
    statuses = agreement_status([close, close, far])
    assert statuses[2] == "fail"
    assert "pass" == agreement_status([(60e-6, 0.2e-6)] * 3)[0]


def test_score_rows_keeps_watchdog():
    rows = score_rows(
        [
            {"value_m": 50e-6, "error_m": 0.2e-6, "watchdog": False},
            {"value_m": None, "error_m": None, "watchdog": True},
        ]
    )
    assert rows[0]["status"] == "measured"
    assert rows[0].get("failure_mode") in (None, "")
    assert rows[1]["status"] == "watchdog"


def test_report_names_the_prior_and_not_a_key():
    text = render_series_report(
        [{"trial": 0, "status": "pending", "value_m": 60e-6, "error_m": 1e-7, "wall_s": 10.0, "goal_met": True, "actions_used": 3}]
    )
    assert "not the pass key" in text
    assert "59.92" in text


def test_row_records_gate_ok_and_the_hour_keeps_the_cluster(tmp_path: Path):
    row = _row_from_result(
        trial=1,
        trial_dir=tmp_path,
        result={
            "answer": {"value": 5.995e-5},
            "estimate": {"error_m": 1.7e-7},
            "gate_ok": True,
        },
        wall_s=50.0,
        watchdog=False,
    )
    assert row["gate_ok"] is True
    scored = score_rows([row])
    assert scored[0]["gate_ok"] is True
    assert scored[0]["status"] == "measured"

    near = (5.990e-5, 5.995e-5, 6.000e-5, 5.993e-5)
    rows = [
        {"trial": i, "value_m": value, "error_m": 1.7e-7, "gate_ok": True, "wall_s": 50.0, "goal_met": True, "status": "measured", "actions_used": 35}
        for i, value in enumerate(near)
    ]
    rows.append(
        {"trial": 73, "value_m": 3.83e-4, "error_m": 7e-6, "gate_ok": True, "wall_s": 13.0, "goal_met": True, "status": "measured", "actions_used": 35}
    )
    rows.append(
        {"trial": 64, "value_m": 6.3e-4, "error_m": 1e-4, "gate_ok": False, "wall_s": 13.0, "goal_met": True, "status": "measured", "actions_used": 35}
    )
    rows.append(
        {"trial": 0, "value_m": None, "error_m": None, "gate_ok": False, "wall_s": 4.0, "goal_met": True, "status": "miss", "actions_used": 17}
    )
    text = render_hour_report(1, rows)
    section = accepted_cluster_section(rows)
    assert "Accepted lengths: 4." in section
    assert "5.994000e-05" in section
    assert "spread of mistakes" in section
    assert "1 gate-passing length sits far from this cluster" in section
    assert section in text
    assert "6.0e-05" not in section
    assert "Next change" in text
    waiting = accepted_cluster_section([{"value_m": 5.995e-5, "error_m": 1e-7}])
    assert "The accepted cluster waits." in waiting


def test_default_mag_band_is_unchanged_and_unetched_choices_are_wider():
    default = sample_start_adversity(np.random.default_rng(1))
    widened = sample_start_adversity(
        np.random.default_rng(1),
        mag_choices=UNETCHED_MAG_CHOICES,
    )
    assert default.controls["mag"] in (800, 850, 900, 950, 1000)
    assert widened.controls["mag"] in UNETCHED_MAG_CHOICES


def test_start_zoom_is_drawn_between_50_and_200():
    mags = [
        float(
            sample_start_adversity(
                np.random.default_rng(i),
                mag_range=UNETCHED_MAG_RANGE,
            ).controls["mag"]
        )
        for i in range(30)
    ]
    assert all(50.0 <= mag <= 200.0 for mag in mags)
    assert max(mags) - min(mags) > 20.0


def test_overlap_disagreement_still_starts_the_next_trial(tmp_path: Path):
    def _cmd(trial_dir: Path, seed: int) -> list[str]:
        value = 50e-6 if seed % 2 == 0 else 60e-6
        code = (
            "import json\n"
            f"from pathlib import Path\n"
            f"path = Path({str(trial_dir / 'result.json')!r})\n"
            "path.write_text(json.dumps({\n"
            f"    'answer': {{'value': {value}}},\n"
            "    'estimate': {'error_m': 1e-9},\n"
            "    'actions_used': 1,\n"
            "    'instrument_s_used': 1.0,\n"
            "}))\n"
        )
        return [sys.executable, "-c", code]

    rows = run_series(
        tmp_path,
        trials=4,
        block_s=30.0,
        dry_run=True,
        stop_on_failure=True,
        command_for_trial=_cmd,
    )
    assert len(rows) == 4
    assert {row["status"] for row in rows} == {"measured"}
    hour = (tmp_path / "hour-1.md").read_text(encoding="utf-8")
    assert "Across-trial error" in hour
    assert "fail" in hour


def test_failure_stops_the_series_and_a_later_call_resumes(tmp_path: Path):
    def _cmd(_trial_dir: Path, _seed: int) -> list[str]:
        return [sys.executable, "-c", "pass"]

    first = run_series(
        tmp_path,
        trials=3,
        block_s=30.0,
        dry_run=True,
        stop_on_failure=True,
        command_for_trial=_cmd,
    )
    assert len(first) == 1
    assert first[0]["status"] == "miss"
    assert first[0]["failure_mode"] == "no length"
    second = run_series(
        tmp_path,
        trials=1,
        block_s=30.0,
        dry_run=True,
        command_for_trial=_cmd,
    )
    assert [row["trial"] for row in second] == [0, 1]


def test_close_orphan_sandboxes_skips_a_challenge_session():
    closed: list[object] = []

    class _Session:
        def __init__(self, challenge: str | None) -> None:
            self.challenge = challenge

        def close(self) -> None:
            closed.append(self.challenge)

    class _Client:
        def sessions(self) -> list[_Session]:
            return [_Session(None), _Session("try-hunt-patch-unetched")]

    assert close_orphan_sandboxes(opener=_Client) == 1
    assert closed == [None]


def test_main_refuses_without_a_mode():
    assert main([]) == 2


def test_watchdog_kills_a_stuck_child_and_records_it(tmp_path: Path):
    calls: list[str] = []

    def _cmd(_trial_dir: Path, _seed: int) -> list[str]:
        return [sys.executable, "-c", "import time; time.sleep(30)"]

    rows = run_series(
        tmp_path,
        trials=1,
        block_s=60.0,
        wall_cap_s=0.4,
        dry_run=True,
        command_for_trial=_cmd,
        on_watchdog=lambda: calls.append("closed"),
    )
    assert rows[0]["status"] == "watchdog"
    assert rows[0]["watchdog_reason"] == "wall"
    assert rows[0]["goal_met"] is False
    assert calls == ["closed"]
    assert "watchdog" in (tmp_path / "series_report.md").read_text(encoding="utf-8")
    assert (tmp_path / "hour-1.md").is_file()
    assert "none" in (tmp_path / "hour-1.md").read_text(encoding="utf-8")


def test_idle_trial_is_killed_and_the_next_one_starts(tmp_path: Path):
    def _cmd(trial_dir: Path, _seed: int) -> list[str]:
        code = (
            "from pathlib import Path\n"
            "import time\n"
            f"Path({str(trial_dir / 'trace.jsonl')!r}).write_text('open\\n')\n"
            "time.sleep(30)\n"
        )
        return [sys.executable, "-c", code]

    rows = run_series(
        tmp_path,
        trials=2,
        block_s=30.0,
        wall_cap_s=20.0,
        idle_s=0.4,
        dry_run=True,
        command_for_trial=_cmd,
    )
    assert len(rows) == 2
    assert [row["watchdog_reason"] for row in rows] == ["idle", "idle"]
    assert rows[0]["wall_s"] < 5.0


def test_a_trial_that_keeps_writing_is_not_idle(tmp_path: Path):
    def _cmd(trial_dir: Path, _seed: int) -> list[str]:
        code = (
            "from pathlib import Path\n"
            "import time\n"
            f"path = Path({str(trial_dir / 'trace.jsonl')!r})\n"
            "for i in range(6):\n"
            "    path.write_text(str(i) + '\\n')\n"
            "    time.sleep(0.2)\n"
        )
        return [sys.executable, "-c", code]

    rows = run_series(
        tmp_path,
        trials=1,
        block_s=30.0,
        wall_cap_s=20.0,
        idle_s=0.5,
        dry_run=True,
        command_for_trial=_cmd,
    )
    assert rows[0]["watchdog"] is False
    assert rows[0]["watchdog_reason"] is None


def test_dry_run_block_records_two_independent_lengths(tmp_path: Path):
    rows = run_series(
        tmp_path,
        trials=2,
        block_s=600.0,
        wall_cap_s=GOAL_S,
        dry_run=True,
        master_seed=7,
    )
    assert len(rows) == 2
    assert all(row["status"] == "measured" for row in rows)
    assert all(row["value_m"] is not None and row["error_m"] is not None for row in rows)
    assert all(row["goal_met"] for row in rows)
    assert rows[0]["pose"] != rows[1]["pose"]
    assert rows[0]["seed"] == 237297
    report = (tmp_path / "series_report.md").read_text(encoding="utf-8")
    assert "measured 2" in report
    assert "Across-trial error" in (tmp_path / "hour-1.md").read_text(encoding="utf-8")
    assert (tmp_path / "series.jsonl").is_file()
    assert (tmp_path / "hour-1.md").is_file()


def test_srot_flag_records_a_pixel_span(tmp_path: Path):
    result = run_once(
        tmp_path / "srot",
        master_seed=11,
        dry_run=True,
        srot_angles=(0.0, 0.4),
    )
    estimate = result["estimate"]
    assert estimate["estimator"] == "srot_span"
    assert estimate["error_m"] > 0.0
    assert result["answer"]["value"] == estimate["value"]
    assert "x" not in result["answer"]
    end = result["end_readouts"]
    assert float(end.get("srot", 0.0)) == 0.0


def test_repeated_spans_do_not_shrink_below_one_pixel():
    from sem_hunt.estimators import combine_span_repeats

    pixel = 1.2e-7
    value, error = combine_span_repeats([60e-6] * 9, [pixel] * 9, pixel_m=pixel)
    assert abs(value - 60e-6) < 1e-12
    assert error == pixel
    wide, wide_error = combine_span_repeats(
        [60e-6, 61e-6, 59e-6], [pixel, pixel, pixel], pixel_m=pixel
    )
    assert abs(wide - 60e-6) < 1e-12
    assert wide_error > pixel


def test_half_width_span_stops_even_when_the_border_flag_is_set():
    from sem_hunt.estimators import next_square_mag

    assert (
        next_square_mag(
            mag=1025.0, span_px=485.0, clipped=True, width=1024, height=768
        )
        is None
    )
    aimed = next_square_mag(
        mag=200.0, span_px=100.0, clipped=False, width=1024, height=768
    )
    assert aimed is not None and abs(aimed - 1024.0) < 5.0
    assert (
        next_square_mag(
            mag=200.0, span_px=100.0, clipped=True, width=1024, height=768
        )
        == 400.0
    )


def test_omitted_angles_are_the_scan_rotation_protocol():
    from sem_hunt.staged_hunt import SROT_MEASURE_RAD
    from sem_hunt.unetched_series import _parse_angles

    assert _parse_angles("") == SROT_MEASURE_RAD
    assert _parse_angles("off") == ()
    assert _parse_angles("0, 0.2") == (0.0, 0.2)


def test_wrong_normal_sign_loses_to_the_reference_span():
    from sem_hunt.staged_hunt import _choose_span_fit, _normal_fits

    # A square's two signs can agree. A rectangle makes them disagree, which
    # is the case the reference span is there to settle.
    height, width = 200, 240
    yy, xx = np.indices((height, width))
    cx = (width - 1) / 2.0
    cy = (height - 1) / 2.0
    angle = 0.4
    du = (xx - cx) * np.cos(angle) + (yy - cy) * np.sin(angle)
    dv = -(xx - cx) * np.sin(angle) + (yy - cy) * np.cos(angle)
    image = np.full((height, width), 1000.0)
    image[(np.abs(du) <= 40.0) & (np.abs(dv) <= 15.0)] = 20000.0
    fits = _normal_fits(image, normal=angle, pixel_m=1e-7, mag=1000.0)
    assert len(fits) == 2
    chosen = _choose_span_fit(fits, 80.0)
    assert chosen is not None
    assert abs(chosen.span_px - 80.0) < 4.0
    other = max(fits, key=lambda fit: abs(fit.span_px - 80.0))
    assert abs(other.span_px - 80.0) > 10.0


def test_rotation_hunt_keeps_one_angle_and_does_not_slew(tmp_path: Path):
    from sem_hunt.staged_hunt import rotation_axis_hunt
    from sem_hunt.trace import TraceLogger
    from sem_hunt.vision_detect import VisionHit

    class _Turn:
        def __init__(self) -> None:
            self.controls = {"rot": 0.2, "srot": 0.1, "tilt": 0.0, "mag": 400.0}
            self.actions_used = 0
            self.time_s_used = 0.0

        def get_controls(self) -> dict[str, float]:
            return dict(self.controls)

        def set(self, **controls: float) -> None:
            self.actions_used += 1
            self.controls.update(controls)

        def acquire(self) -> tuple[np.ndarray, dict[str, float]]:
            self.actions_used += 1
            angle = float(self.controls["rot"])
            image = _square(angle) if abs(angle - 0.5) < 1e-9 else np.full((200, 240), 1000.0)
            return image, {"mag": 400.0, "pixel": 1e-7, "hfw": 2.4e-5, "stageX": 1.0, "stageY": 2.0}

    session = _Turn()

    def vision(gray: np.ndarray, spec: object, readouts: object):
        del gray, spec, readouts
        if abs(session.controls["rot"] - 0.5) > 1e-9:
            return [], {"input_tokens": 0, "output_tokens": 0}, "{}"
        hit = VisionHit(
            u=120.0,
            v=100.0,
            radius_px=30.0,
            label="film",
            confidence=0.9,
            object_class="geometry",
            morphology="unknown",
            on_geometry=True,
            keep=True,
        )
        return [hit], {"input_tokens": 1, "output_tokens": 1}, "{}"

    found = rotation_axis_hunt(
        session,
        angles=(0.5, -0.5),
        vision=vision,
        task_id="try-hunt-patch-unetched",
        briefing="",
        detector="etd",
        arm=lambda _phase, _name: None,
        within=lambda: None,
        out_dir=tmp_path,
        log=TraceLogger(tmp_path / "trace.jsonl"),
    )
    assert found is not None
    assert found["rotation_hunt"] is True
    assert found["rot"] == 0.5
    assert "stage_x" not in found and "stage_y" not in found
    assert session.controls["rot"] == 0.5
    assert (tmp_path / "rot_p0d500.png").is_file()


def test_rotation_hunt_restores_the_pose_when_nothing_is_kept(tmp_path: Path):
    from sem_hunt.staged_hunt import rotation_axis_hunt
    from sem_hunt.trace import TraceLogger

    class _Turn:
        def __init__(self) -> None:
            self.controls = {"rot": 0.2, "srot": 0.1, "tilt": 0.05, "mag": 400.0}
            self.actions_used = 0
            self.time_s_used = 0.0

        def get_controls(self) -> dict[str, float]:
            return dict(self.controls)

        def set(self, **controls: float) -> None:
            self.controls.update(controls)

        def acquire(self) -> tuple[np.ndarray, dict[str, float]]:
            return np.full((200, 240), 1000.0), {"mag": 400.0, "pixel": 1e-7, "hfw": 2.4e-5}

    session = _Turn()
    found = rotation_axis_hunt(
        session,
        angles=(0.5, -0.5),
        vision=lambda _g, _s, _r: ([], {"input_tokens": 0, "output_tokens": 0}, "{}"),
        task_id="try-hunt-patch-unetched",
        briefing="",
        detector="etd",
        arm=lambda _phase, _name: None,
        within=lambda: None,
        out_dir=None,
        log=TraceLogger(tmp_path / "trace.jsonl"),
    )
    assert found is None
    assert session.controls["rot"] == 0.2
    assert session.controls["srot"] == 0.1
    assert session.controls["tilt"] == 0.05


def _film_hit(*, radius_px: float) -> "VisionHit":
    from sem_hunt.vision_detect import VisionHit

    return VisionHit(
        u=120.0,
        v=100.0,
        radius_px=radius_px,
        label="film",
        confidence=0.9,
        object_class="geometry",
        morphology="unknown",
        on_geometry=True,
        keep=True,
    )


class _RotSession:
    """Turns in place. The image is whatever ``paint`` returns for ``rot``."""

    def __init__(self, paint) -> None:
        self.controls = {"rot": 0.2, "srot": 0.1, "tilt": 0.0, "mag": 100.0}
        self.actions_used = 0
        self.time_s_used = 0.0
        self.paint = paint

    def get_controls(self) -> dict[str, float]:
        return dict(self.controls)

    def set(self, **controls: float) -> None:
        self.actions_used += 1
        self.controls.update(controls)

    def acquire(self) -> tuple[np.ndarray, dict[str, float]]:
        self.actions_used += 1
        angle = float(self.controls["rot"])
        return self.paint(angle), {
            "mag": 100.0,
            "pixel": 1e-6,
            "hfw": 2.4e-4,
            "stageX": 1.0,
            "stageY": 2.0,
        }


def test_rotation_hunt_drops_a_span_that_disagrees_with_the_box(tmp_path: Path):
    from sem_hunt.staged_hunt import rotation_axis_hunt
    from sem_hunt.trace import TraceLogger

    def paint(angle: float) -> np.ndarray:
        # A wide plateau at the first angle. Its span is several times a
        # square-sized box. The second angle is the square the box names.
        if abs(angle) < 1e-9:
            return _square(0.0, half=70.0)
        return _square(angle)

    session = _RotSession(paint)

    def vision(gray: np.ndarray, spec: object, readouts: object):
        del gray, spec, readouts
        angle = float(session.controls["rot"])
        radius = 25.0 if abs(angle) < 1e-9 else 30.0
        raw = f'{{"rot": {angle}}}'
        return [_film_hit(radius_px=radius)], {"input_tokens": 1, "output_tokens": 1}, raw

    found = rotation_axis_hunt(
        session,
        angles=(0.0, 0.5),
        vision=vision,
        task_id="try-hunt-patch-unetched",
        briefing="",
        detector="etd",
        arm=lambda _phase, _name: None,
        within=lambda: None,
        out_dir=tmp_path,
        log=TraceLogger(tmp_path / "trace.jsonl"),
    )
    assert found is not None
    assert found["rot"] == 0.5
    assert "stage_x" not in found and "stage_y" not in found
    assert session.controls["rot"] == 0.5
    events = [
        json.loads(line)
        for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    searches = [event["payload"] for event in events if event["kind"] == "rot_search"]
    assert searches[0]["agreed"] is False
    assert searches[0]["kept"] is False
    assert searches[0]["span_px"] is not None
    assert searches[1]["agreed"] is True
    assert searches[1]["kept"] is True
    assert (tmp_path / "rot_p0d000_raw.json").read_text(encoding="utf-8") == '{"rot": 0.0}'
    assert (tmp_path / "rot_p0d500_raw.json").read_text(encoding="utf-8") == '{"rot": 0.5}'


def test_rotation_hunt_context_can_refuse_and_does_not_slew(tmp_path: Path):
    from sem_hunt.staged_hunt import rotation_axis_hunt
    from sem_hunt.trace import TraceLogger

    session = _RotSession(lambda angle: _square(angle))
    seen: list[float] = []

    def vision(gray: np.ndarray, spec: object, readouts: object):
        del gray, spec, readouts
        angle = float(session.controls["rot"])
        return (
            [_film_hit(radius_px=30.0)],
            {"input_tokens": 1, "output_tokens": 1},
            f'{{"rot": {angle}}}',
        )

    def confirm(gray: np.ndarray, found: dict) -> bool:
        del gray, found
        seen.append(float(session.controls["rot"]))
        return len(seen) > 1

    found = rotation_axis_hunt(
        session,
        angles=(0.5, -0.5),
        vision=vision,
        task_id="try-hunt-patch-unetched",
        briefing="",
        detector="etd",
        arm=lambda _phase, _name: None,
        within=lambda: None,
        out_dir=tmp_path,
        log=TraceLogger(tmp_path / "trace.jsonl"),
        confirm=confirm,
    )
    assert seen == [0.5, -0.5]
    assert found is not None
    assert found["rot"] == -0.5
    assert "stage_x" not in found and "stage_y" not in found
    assert session.controls["rot"] == -0.5
    assert (tmp_path / "rot_p0d500_raw.json").is_file()
    assert (tmp_path / "rot_m0d500_raw.json").is_file()


def test_failed_measure_gate_publishes_no_answer():
    from sem_hunt.staged_hunt import (
        length_measure_problem,
        publish_answer,
        span_agrees_with_box,
        span_in_half_width,
    )

    fit = {"value": 7.657e-4}
    assert publish_answer(fit, gate_ok=False, contract="length") is None
    assert publish_answer(fit, gate_ok=False, contract="angle") is None
    assert publish_answer(fit, gate_ok=True, contract="length") == fit
    centre = {"x": 1.0e-5, "y": -2.0e-5}
    assert publish_answer(centre, gate_ok=False, contract="locate") == centre
    assert span_agrees_with_box(1040.0, 40.0) is False
    assert span_agrees_with_box(80.0, 30.0) is True
    assert span_agrees_with_box(None, 30.0) is False
    assert span_in_half_width(708.0, 1024.0) is False
    assert span_in_half_width(502.0, 1024.0) is True
    wide = {"span_px": 678.0, "frame_width_px": 1024, "sigma_px": 2.2, "tolerance_px": 20.0}
    noisy = {"span_px": 500.0, "frame_width_px": 1024, "sigma_px": 15.9, "tolerance_px": 14.4}
    clean = {"span_px": 512.0, "frame_width_px": 1024, "sigma_px": 1.2, "tolerance_px": 15.0}
    assert length_measure_problem(wide) == "fill"
    assert length_measure_problem(noisy) == "scatter"
    assert length_measure_problem(clean) is None
