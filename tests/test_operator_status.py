"""Offline operator-status snapshots. No twin calls."""

import json
import os

from sem_hunt.operator_status import build_status, main

_SECRET = "SECRET_CONTROL_BLOB"


def _event(kind: str, payload: dict | None = None, *, actions: int = 0, time_s: float = 0.0) -> str:
    return json.dumps(
        {
            "kind": kind,
            "payload": payload or {},
            "actions_used": actions,
            "time_s_used": time_s,
        }
    )


def _write_trace(path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _stamp(path, mtime: float) -> None:
    os.utime(path, (mtime, mtime))


def test_coarse_progress(tmp_path):
    trial = tmp_path / "trial-000-seed1"
    trial.mkdir()
    now = 1_700_000_000.0
    start = trial / "start_frame.png"
    start.write_bytes(b"png")
    _stamp(start, now - 70)
    _write_trace(
        trial / "trace.jsonl",
        [
            _event("recover", actions=3, time_s=1.2),
            _event(
                "vision_coarse",
                {"cell": 0, "n_hits": 1, "stage": [0.1, 0.2]},
                actions=5,
                time_s=4.0,
            ),
            _event(
                "vision_coarse",
                {"cell": 6, "n_hits": 3},
                actions=15,
                time_s=23.4,
            ),
        ],
    )

    status = build_status(trial, grid_half=2, now=now)
    assert status["phase"] == "coarse"
    assert status["cell_done"] == 7
    assert status["n_cells"] == 25
    assert status["coarse_frac"] == 7 / 25
    assert status["n_hits"] == 3
    assert status["eta_basis"] == "coarse"
    assert status["eta_s"] == 180
    line = status["line"]
    assert "coarse" in line
    assert "cell 7/25" in line
    assert "eta ~3 min wall (coarse)" in line
    assert "last cell 3 hits" in line
    assert "15 actions / 23 s instrument" in line

    bare = build_status(trial, now=now)
    assert bare["n_cells"] is None
    assert "cell 7/25" not in bare["line"]
    assert "cell 7" in bare["line"]
    assert "eta unknown" in bare["line"]

    assert main([str(trial), "--grid-half", "2", "--json"]) == 0


def test_done_result(tmp_path, capsys):
    trial = tmp_path / "trial-000-seed9"
    trial.mkdir()
    _write_trace(
        trial / "trace.jsonl",
        [_event("proposed_answer", {"answer": None, "gate_ok": False}, actions=10, time_s=12)],
    )
    (trial / "result.json").write_text(
        json.dumps(
            {
                "answer": {"x": 1.2e-5, "y": -3.4e-6},
                "actions_used": 73,
                "instrument_s_used": 91.3,
                "note": None,
                "sharp": {"early_abort": "mid_miss"},
                "stages": [
                    {
                        "name": "propose",
                        "notes": {"gate_ok": False, "answer": None},
                    }
                ],
                "adversity": {"controls": {"stigX": _SECRET}},
            }
        ),
        encoding="utf-8",
    )

    status = build_status(trial)
    assert status["phase"] == "done"
    assert status["gate_ok"] is False
    assert status["early_abort"] == "mid_miss"
    assert status["answer"] == {"x": 1.2e-5, "y": -3.4e-6}
    line = status["line"]
    assert line.startswith("done")
    assert "answer 1.2e-05, -3.4e-06" in line
    assert "gate_ok false" in line
    assert "early_abort mid_miss" in line
    assert "73 actions / 91 s instrument" in line
    assert "eta" not in line
    assert _SECRET not in line
    assert _SECRET not in json.dumps(status)

    assert main([str(trial), "--json"]) == 0
    printed = capsys.readouterr().out
    assert _SECRET not in printed
    assert json.loads(printed)["phase"] == "done"


def test_campaign_eta(tmp_path):
    campaign = tmp_path / "adversity-try-hunt-particle-find"
    done = campaign / "trial-000-seed1"
    live = campaign / "trial-001-seed2"
    done.mkdir(parents=True)
    live.mkdir()
    now = 1_700_000_000.0
    start_done = done / "start_frame.png"
    result = done / "result.json"
    start_done.write_bytes(b"png")
    result.write_text(
        json.dumps({"answer": {"x": 1.0, "y": 2.0}, "ok": True, "actions_used": 40, "instrument_s_used": 50}),
        encoding="utf-8",
    )
    _stamp(start_done, now - 140)
    _stamp(result, now - 40)
    _write_trace(done / "trace.jsonl", [_event("trial_done", actions=40, time_s=50)])

    start_live = live / "start_frame.png"
    start_live.write_bytes(b"png")
    _stamp(start_live, now - 40)
    _write_trace(
        live / "trace.jsonl",
        [_event("vision_coarse", {"cell": 4, "n_hits": 1}, actions=9, time_s=11)],
    )

    status = build_status(campaign, trials=4, grid_half=2, now=now)
    assert status["phase"] == "coarse"
    assert status["trial_current"] == 2
    assert status["trials_finished"] == 1
    assert status["trials_total"] == 4
    assert status["eta_basis"] == "campaign"
    assert status["eta_s"] == 260
    line = status["line"]
    assert "trial 2/4" in line
    assert "eta ~4 min wall" in line
    assert "(coarse)" not in line


def test_launch_json_fills_trials_and_grid(tmp_path):
    campaign = tmp_path / "adversity-try-hunt-particle-find"
    live = campaign / "trial-000-seed1"
    live.mkdir(parents=True)
    now = 1_700_000_000.0
    (campaign / "launch.json").write_text(
        json.dumps(
            {
                "trials": 4,
                "grid_half": 2,
                "started_utc": "2023-11-14T22:12:40Z",
                "engine": "staged-vision",
                "profile": "deep",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    start = live / "start_frame.png"
    start.write_bytes(b"png")
    _stamp(start, now - 70)
    _write_trace(
        live / "trace.jsonl",
        [
            _event(
                "vision_coarse",
                {"cell": 6, "n_hits": 2},
                actions=12,
                time_s=18.0,
            )
        ],
    )

    status = build_status(campaign, now=now)
    assert status["trials_total"] == 4
    assert status["n_cells"] == 25
    assert status["trial_current"] == 1
    assert "trial 1/4" in status["line"]
    assert "cell 7/25" in status["line"]

    # CLI overrides win over launch.json.
    overridden = build_status(campaign, trials=2, grid_half=1, now=now)
    assert overridden["trials_total"] == 2
    assert overridden["n_cells"] == 9


def test_omits_adversity_controls(tmp_path):
    trial = tmp_path / "trial-000-seed3"
    trial.mkdir()
    _write_trace(
        trial / "trace.jsonl",
        [
            _event(
                "adversity_applied",
                {"controls": {"stigX": 0.02912839703739225, "note": _SECRET}},
                actions=1,
                time_s=0.0,
            ),
            _event("vision_coarse", {"cell": 1, "n_hits": 2}, actions=4, time_s=3.2),
        ],
    )
    status = build_status(trial, grid_half=1)
    blob = json.dumps(status)
    assert _SECRET not in status["line"]
    assert _SECRET not in blob
    assert "0.02912839703739225" not in blob

    refused = tmp_path / "refused.jsonl"
    _write_trace(
        refused,
        [_event("submit_refused", {"reason": "past hard time band"}, actions=90, time_s=1100)],
    )
    refused_status = build_status(refused)
    assert refused_status["phase"] == "refused"
    assert "error past hard time band" in refused_status["line"]


def test_planned_grid_sets_cell_total(tmp_path):
    """The hunt logs the grid it planned; that beats the ``grid_half`` guess."""
    trial = tmp_path / "trial-000-seed1"
    trial.mkdir()
    now = 1_700_000_000.0
    start = trial / "start_frame.png"
    start.write_bytes(b"png")
    _stamp(start, now - 40)
    _write_trace(
        trial / "trace.jsonl",
        [
            _event("coarse_plan", {"mode": "coverage", "n_cells": 9}, actions=4, time_s=2.0),
            _event("vision_coarse", {"cell": 3, "n_hits": 0}, actions=9, time_s=12.0),
        ],
    )
    status = build_status(trial, grid_half=2, now=now)
    assert status["phase"] == "coarse"
    assert status["n_cells"] == 9
    assert status["coarse_frac"] == 4 / 9
    assert "cell 4/9" in status["line"]
    assert status["eta_s"] == 50
