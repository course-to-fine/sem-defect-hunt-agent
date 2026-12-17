"""Unetched series: agreement, watchdog, dry-run block. No live twin."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from sem_hunt.adversity import sample_start_adversity
from sem_hunt.estimators import fit_span_along
from sem_hunt.unetched_series import (
    GOAL_S,
    UNETCHED_MAG_CHOICES,
    UNETCHED_MAG_RANGE,
    agreement_status,
    close_orphan_sandboxes,
    main,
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
    assert rows[0]["status"] == "pending"
    assert rows[1]["status"] == "watchdog"


def test_report_names_the_prior_and_not_a_key():
    text = render_series_report(
        [{"trial": 0, "status": "pending", "value_m": 60e-6, "error_m": 1e-7, "wall_s": 10.0, "goal_met": True, "actions_used": 3}]
    )
    assert "not the pass key" in text
    assert "59.92" in text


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


def test_dry_run_block_records_two_pending_lengths(tmp_path: Path):
    rows = run_series(
        tmp_path,
        trials=2,
        block_s=600.0,
        wall_cap_s=GOAL_S,
        dry_run=True,
        master_seed=7,
    )
    assert len(rows) == 2
    assert all(row["status"] == "pending" for row in rows)
    assert all(row["value_m"] is not None and row["error_m"] is not None for row in rows)
    assert all(row["goal_met"] for row in rows)
    assert rows[0]["pose"] != rows[1]["pose"]
    assert rows[0]["seed"] == 237297
    report = (tmp_path / "series_report.md").read_text(encoding="utf-8")
    assert "pending 2" in report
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
