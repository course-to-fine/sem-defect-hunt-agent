"""Offline practice-repeat loop. No live twin."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from sem_hunt.unetched_practice import (
    DrySession,
    _dry_hunt,
    actions_allow_hunt,
    classify_hunt_rows,
    framed_square,
    record_submit,
    run_practice_repeat,
    run_practice_resume,
    should_start_hunt,
)
from sem_hunt.unetched_series import accepted_cluster_numbers


def test_cluster_median_is_the_kept_lengths_and_not_a_remembered_size():
    rows = [
        {"value_m": 5.990e-5, "gate_ok": True},
        {"value_m": 5.995e-5, "gate_ok": True},
        {"value_m": 6.000e-5, "gate_ok": True},
        {"value_m": 3.83e-4, "gate_ok": True},
        {"value_m": 6.3e-4, "gate_ok": False},
    ]
    numbers = accepted_cluster_numbers(rows)
    assert numbers["submit"] is True
    assert numbers["kept_m"] == [5.990e-5, 5.995e-5, 6.000e-5]
    assert numbers["median_m"] == float(np.median(numbers["kept_m"]))
    assert numbers["median_m"] != 6.0e-5
    assert 3.83e-4 not in numbers["kept_m"]


def test_one_length_does_not_submit():
    numbers = accepted_cluster_numbers([{"value_m": 5.995e-5, "gate_ok": True}])
    assert numbers["submit"] is False
    assert numbers["median_m"] is None


def test_loop_stops_at_the_80_percent_wall(tmp_path: Path):
    summary = run_practice_repeat(tmp_path, live=False)
    assert summary["server_s"] >= 0.80 * 1200.0
    assert summary["server_s"] < 0.90 * 1200.0
    assert summary["submitted"] is True
    assert summary["value_m"] != 6.0e-5
    assert not should_start_hunt(
        int(summary["server_actions"]),
        float(summary["server_s"]),
        hunt_actions=35,
        hunt_wall_s=113.0,
    )


def test_far_gate_pass_stays_out_of_the_median(tmp_path: Path):
    session = DrySession()
    values = [5.990e-5, 5.995e-5, 3.83e-4]

    def hunt(sess: DrySession, trial_dir: Path, index: int) -> dict:
        del trial_dir
        sess.actions_used += 35
        sess.time_s_used = 1000.0 if index == 2 else 200.0 * (index + 1)
        return {
            "answer": {"value": values[index]},
            "estimate": {"error_m": 1.0e-7},
            "sharp": {"gate_ok": True},
            "instrument_s_used": 40.0,
        }

    summary = run_practice_repeat(
        tmp_path,
        live=False,
        session_factory=lambda: session,
        hunt_fn=hunt,
    )
    kept = [5.990e-5, 5.995e-5]
    assert summary["submitted"] is True
    assert summary["value_m"] == float(np.median(kept))
    assert summary["value_m"] != 6.0e-5
    assert session.submitted == {"value": summary["value_m"]}
    far = [row for row in summary["rows"] if row.get("outcome") == "gate_pass_far"]
    assert len(far) == 1
    assert far[0]["value_m"] == 3.83e-4


def test_one_accepted_length_records_no_submit(tmp_path: Path):
    session = DrySession()

    def hunt(sess: DrySession, trial_dir: Path, index: int) -> dict:
        del trial_dir, index
        sess.actions_used = 35
        sess.time_s_used = 1000.0
        return {
            "answer": {"value": 5.991e-5},
            "estimate": {"error_m": 1.0e-7},
            "sharp": {"gate_ok": True},
            "instrument_s_used": 40.0,
        }

    summary = run_practice_repeat(
        tmp_path,
        live=False,
        session_factory=lambda: session,
        hunt_fn=hunt,
    )
    assert summary["submitted"] is False
    assert session.submitted is None
    assert "fewer than two" in str(summary["withheld"])


def test_score_zero_uses_correct_not_the_score():
    accepted = record_submit(
        {
            "correct": True,
            "reason": "",
            "score": 0,
            "attempts_left": 2,
            "status": "solved",
        }
    )
    rejected = record_submit(
        {
            "correct": False,
            "reason": "value out of tolerance",
            "score": 0,
            "attempts_left": 2,
            "status": "open",
        }
    )
    assert accepted["accepted"] is True
    assert accepted["score"] == 0
    assert rejected["accepted"] is False
    assert rejected["score"] == 0
    assert rejected["reason"] == "value out of tolerance"


def test_a_search_miss_is_not_a_gate_fail():
    rows = classify_hunt_rows(
        [
            {
                "kind": "hunt",
                "gate_ok": False,
                "value_m": None,
                "failure_mode": "search did not put the target class in frame",
            },
            {
                "kind": "hunt",
                "gate_ok": False,
                "value_m": None,
                "span_px": 678.0,
                "failure_mode": "feature fills 66% of the width; want about half",
            },
        ]
    )
    assert rows[0]["outcome"] == "miss"
    assert rows[1]["outcome"] == "gate_fail"
    assert "no length" not in rows[1]["failure_mode"]


def test_a_framed_square_is_held_and_a_miss_is_not():
    assert framed_square(
        {
            "sharp": {"gate_reasons": ["feature fills 66% of the width; want about half"]},
            "estimate": {"span_px": 678.0},
        }
    )
    assert not framed_square(
        {"sharp": {"gate_reasons": ["search did not put the target class in frame"]}}
    )


def test_resume_uses_actions_and_ignores_wall(tmp_path: Path):
    class OpenTry(DrySession):
        def __init__(self) -> None:
            super().__init__()
            self.actions_used = 361
            self.time_s_used = 289.2
            self.wall_used = 2266.0

        def twin_state(self) -> dict[str, object]:
            return {
                "run": {
                    "actions_used": self.actions_used,
                    "sim_used": self.time_s_used,
                    "wall_used": self.wall_used,
                }
            }

    assert actions_allow_hunt(361, 289.2, hunt_actions=35, hunt_instrument_s=60.0)
    assert not actions_allow_hunt(400, 289.2, hunt_actions=35, hunt_instrument_s=60.0)
    summary = run_practice_resume(tmp_path, session_factory=OpenTry, hunt_fn=_dry_hunt)
    hunts = [row for row in summary["rows"] if row.get("kind") == "hunt"]
    assert len(hunts) == 1
    assert summary["submitted"] is False
    assert summary["server_actions"] == 396


def test_dry_run_does_not_open_a_challenge(tmp_path: Path, monkeypatch):
    def boom() -> None:
        raise AssertionError("restart")

    monkeypatch.setattr("sem_hunt.unetched_practice._open_live_session", boom)
    summary = run_practice_repeat(tmp_path, live=False)
    assert summary["live"] is False
    assert summary["submitted"] is True
