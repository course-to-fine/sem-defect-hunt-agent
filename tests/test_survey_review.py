"""Survey review CLI now regenerates report.md (HTML retired)."""

from __future__ import annotations

import json
from pathlib import Path

from sem_hunt.backends.fake import FakeSurveySession
from sem_hunt.survey import main, run_survey
from sem_hunt.survey_review import build_review_html, main as review_main


def test_build_review_html_writes_report_md(tmp_path: Path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "tiles").mkdir()
    map_data = {
        "specimen": "asic",
        "seed": 1,
        "borders": {"x_min": -1e-4, "x_max": 1e-4, "y_min": -1e-4, "y_max": 1e-4},
        "lattice": None,
        "tiles": [
            {
                "index": 0,
                "path": "tiles/t0000.png",
                "stage_x": 0.0,
                "stage_y": 0.0,
                "mag": 150.0,
                "hfw": 1e-4,
                "pixel": 1e-7,
                "shape": [64, 64],
                "phase": "overview",
                "hv": 15000.0,
                "detector": "etd",
                "labels": ["anomaly", "bright_blob"],
                "score": 12.0,
            }
        ],
        "candidates": [
            {
                "stage_x": 0.0,
                "stage_y": 0.0,
                "score": 12.0,
                "label": "bright_blob",
                "tile_index": 0,
                "tile_path": "tiles/t0000.png",
                "note": "",
            }
        ],
        "notes": [],
    }
    (run / "map.json").write_text(json.dumps(map_data), encoding="utf-8")
    out = build_review_html(run)
    assert out.name == "report.md"
    text = out.read_text(encoding="utf-8")
    assert "bright_blob" in text
    assert "Survey report" in text


def test_survey_review_cli(tmp_path: Path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "map.json").write_text(
        json.dumps({"specimen": "asic", "seed": 1, "tiles": [], "candidates": []}),
        encoding="utf-8",
    )
    assert review_main([str(run)]) == 0
    assert (run / "report.md").is_file()


def test_run_survey_writes_report_md(tmp_path: Path):
    from sem_hunt.trace import TraceLogger

    out = tmp_path / "survey-out"
    session = FakeSurveySession(seed=1)
    logger = TraceLogger(out / "survey.jsonl", also_stdout=False)
    run_survey(
        session,
        out_dir=out,
        specimen="asic",
        seed=1,
        logger=logger,
        overview_only=True,
        max_tiles=4,
        half_cells=1,
    )
    session.close()
    assert (out / "report.md").is_file()
    assert not (out / "review.html").exists()


def test_survey_cli_dry_run_report(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "cli-survey"
    rc = main(
        [
            "--dry-run",
            "--out",
            str(out),
            "--specimen",
            "asic",
            "--seed",
            "1",
            "--overview-only",
            "--max-tiles",
            "4",
            "--half-cells",
            "1",
            "--quiet",
        ]
    )
    assert rc == 0
    assert (out / "report.md").is_file()
