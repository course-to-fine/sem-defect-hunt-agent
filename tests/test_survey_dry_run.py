"""Offline sandbox survey CLI via FakeSurveySession."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sem_hunt.backends.fake import FakeSurveySession
from sem_hunt.survey import main, run_survey
from sem_hunt.survey_map import estimate_die_pitch


def test_fake_survey_renders_die_and_blob():
    s = FakeSurveySession(seed=1)
    s.set(mag=400.0, stageX=0.0, stageY=0.0)
    img, ro = s.acquire()
    assert img.shape == (192, 256)
    assert float(ro["hfw"]) == pytest.approx(0.127 / 400.0)
    # Die centre should be brighter/more structured than far stub.
    s.set(stageX=400e-6, stageY=0.0)
    stub, _ = s.acquire()
    assert float(img.std()) > float(stub.std())


def test_fake_survey_pitch_near_truth():
    s = FakeSurveySession(seed=1)
    s.set(mag=800.0, stageX=0.0, stageY=0.0)
    img, ro = s.acquire()
    est = estimate_die_pitch(
        img,
        float(ro["pixel"]),
        min_pitch_m=5e-6,
        max_pitch_m=80e-6,
        min_peak_ratio=0.05,
    )
    assert est.pitch_x_m is not None
    # Checker may report 1× or 2× pitch.
    truth = FakeSurveySession.PITCH_M
    ratio = est.pitch_x_m / truth
    assert abs(ratio - 1.0) < 0.3 or abs(ratio - 2.0) < 0.4


def test_run_survey_writes_artifacts(tmp_path: Path):
    session = FakeSurveySession(seed=1)
    out = tmp_path / "survey-out"
    survey = run_survey(
        session,
        out,
        specimen="asic",
        seed=1,
        max_tiles=20,
        max_instrument_s=120.0,
        half_cells=1,
        frames=1,
        candidate_frames=1,
    )
    session.close()
    assert (out / "map.json").is_file()
    assert (out / "survey.jsonl").is_file()
    tiles = list((out / "tiles").glob("*.png"))
    assert len(tiles) >= 3
    assert len(survey.tiles) == len(tiles)
    data = json.loads((out / "map.json").read_text(encoding="utf-8"))
    assert data["specimen"] == "asic"
    assert data["borders"] is not None
    assert len(data["tiles"]) >= 3
    assert (out / "report.md").is_file()


def test_focus_first_parks_before_the_grid(tmp_path: Path):
    session = FakeSurveySession(seed=1)
    out = tmp_path / "focused"
    run_survey(
        session,
        out,
        specimen="metalens",
        seed=1,
        max_tiles=4,
        max_instrument_s=120.0,
        half_cells=0,
        frames=1,
        overview_only=True,
        focus_first=True,
    )
    session.close()
    text = (out / "survey.jsonl").read_text(encoding="utf-8")
    assert '"name": "focus"' in text
    assert "focus_parked" in text
    data = json.loads((out / "map.json").read_text(encoding="utf-8"))
    assert data["run"]["instrument"]["focus_first"] is True
    assert data["run"]["instrument"]["focus_m"] is not None


def test_survey_cli_dry_run(tmp_path: Path):
    out = tmp_path / "cli-survey"
    rc = main(
        [
            "--dry-run",
            "--specimen",
            "asic",
            "--seed",
            "1",
            "--out",
            str(out),
            "--half-cells",
            "1",
            "--max-tiles",
            "40",
            "--quiet",
        ]
    )
    assert rc == 0
    assert (out / "map.json").is_file()
    assert (out / "overview.png").is_file()
    assert (out / "report.md").is_file()
