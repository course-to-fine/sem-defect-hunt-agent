"""Markdown campaign reports (survey + adversity)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from sem_hunt.report import (
    pick_representative_tiles,
    write_adversity_campaign_report,
    write_adversity_trial_report,
    write_survey_report,
)
from sem_hunt.survey_review import build_review_html


def _write_png(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.zeros((8, 8), dtype=np.uint16)).save(path)


def test_pick_representative_prefers_bse_hires():
    tiles = [
        {"path": "tiles/a.png", "phase": "overview", "detector": "etd", "score": 99, "mag": 150},
        {"path": "tiles/b.png", "phase": "hires", "detector": "bse", "score": 1, "mag": 500},
        {"path": "tiles/c.png", "phase": "hires", "detector": "etd", "score": 50, "mag": 500},
    ]
    reps = pick_representative_tiles(tiles, max_n=2)
    assert reps[0]["path"] == "tiles/b.png"
    assert reps[1]["path"] == "tiles/c.png"


def test_write_survey_report_embeds_overview(tmp_path: Path):
    run = tmp_path / "survey-run"
    run.mkdir()
    _write_png(run / "overview.png")
    _write_png(run / "tiles" / "t0000.png")
    map_data = {
        "specimen": "soimems",
        "seed": 1,
        "borders": {"x_min": -1e-4, "x_max": 1e-4, "y_min": -1e-4, "y_max": 1e-4},
        "lattice": None,
        "tiles": [
            {
                "index": 0,
                "path": "tiles/t0000.png",
                "stage_x": 0.0,
                "stage_y": 0.0,
                "mag": 500.0,
                "phase": "hires",
                "detector": "bse",
                "score": 3.0,
            }
        ],
        "candidates": [
            {
                "stage_x": 1e-6,
                "stage_y": -2e-6,
                "score": 3.0,
                "label": "vision:bead",
                "tile_path": "tiles/t0000.png",
            }
        ],
        "notes": [],
        "run": {"timing": {"actions": 10, "instrument_s": 12.5}},
    }
    (run / "map.json").write_text(json.dumps(map_data), encoding="utf-8")
    out = write_survey_report(run)
    assert out.name == "report.md"
    text = out.read_text(encoding="utf-8")
    assert "![overview mosaic](overview.png)" in text
    assert "tiles/t0000.png" in text
    assert "vision:bead" in text
    assert "tiles/" in text
    assert "review.html" in text  # retirement note
    assert not (run / "review.html").exists()


def test_build_review_html_alias_writes_md(tmp_path: Path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "map.json").write_text(
        json.dumps({"specimen": "asic", "seed": 1, "tiles": [], "candidates": []}),
        encoding="utf-8",
    )
    out = build_review_html(run)
    assert out.name == "report.md"
    assert out.is_file()


def test_adversity_trial_and_campaign_reports(tmp_path: Path):
    camp = tmp_path / "adversity-try-hunt-gap-particle-test"
    trial = camp / "trial-000-seed1"
    staged = trial / "staged"
    staged.mkdir(parents=True)
    _write_png(trial / "start_frame.png")
    _write_png(trial / "end_frame.png")
    _write_png(staged / "coarse_00.png")
    _write_png(staged / "refine.png")
    result = {
        "task": "try-hunt-gap-particle",
        "specimen": "soimems",
        "seed": 1,
        "engine": "staged-vision",
        "ok": True,
        "answer": {"x": 1e-6, "y": -2e-6},
        "actions_used": 20,
        "instrument_s_used": 8.5,
        "prompt_version": "locate-prompt-v1",
        "budget_delta": {"delta_actions": 2},
        "stages": [{"name": "recover", "actions": 2, "instrument_s": 0.1}],
        "vision_usage": {"input_tokens": 100, "output_tokens": 20},
        "out": str(trial),
    }
    (trial / "result.json").write_text(json.dumps(result), encoding="utf-8")
    (trial / "adversity.json").write_text("{}", encoding="utf-8")
    (camp / "campaign.json").write_text(
        json.dumps(
            {
                "task": "try-hunt-gap-particle",
                "specimen": "soimems",
                "engine": "staged-vision",
                "trials": [result],
            }
        ),
        encoding="utf-8",
    )

    tro = write_adversity_trial_report(trial)
    assert "![start (post-adversity)](start_frame.png)" in tro.read_text(encoding="utf-8")
    assert "staged/refine.png" in tro.read_text(encoding="utf-8")

    cro = write_adversity_campaign_report(camp)
    text = cro.read_text(encoding="utf-8")
    assert "trial-000-seed1/report.md" in text
    assert "campaign.json" in text
