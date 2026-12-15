"""Offline survey review.html builder."""

from __future__ import annotations

import json
from pathlib import Path

from sem_hunt.backends.fake import FakeSurveySession
from sem_hunt.survey import main, run_survey
from sem_hunt.survey_review import build_review_html, main as review_main


def test_build_review_html_from_fixture(tmp_path: Path):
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
            },
            {
                "index": 1,
                "path": "tiles/t0001.png",
                "stage_x": 0.0,
                "stage_y": 0.0,
                "mag": 800.0,
                "hfw": 2e-5,
                "pixel": 2e-8,
                "shape": [64, 64],
                "phase": "ladder",
                "hv": 5000.0,
                "detector": "etd",
                "labels": [],
                "score": None,
            },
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
        "overview_meta": {
            "thumb": 64,
            "xs": [0.0],
            "ys": [0.0],
            "rows": 1,
            "cols": 1,
            "cells": [
                {
                    "row": 0,
                    "col": 0,
                    "stage_x": 0.0,
                    "stage_y": 0.0,
                    "tile_index": 0,
                }
            ],
        },
    }
    (run / "map.json").write_text(json.dumps(map_data), encoding="utf-8")
    out = build_review_html(run)
    assert out.is_file()
    html = out.read_text(encoding="utf-8")
    assert "bright_blob" in html
    assert "tiles/t0000.png" in html
    assert "Export JSON" in html
    assert "Mark sphere" in html
    assert 'id="mosaic"' in html
    assert "stageToLayer" in html
    assert "radius_m" in html
    assert "Survey review" in html


def test_survey_review_cli(tmp_path: Path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "map.json").write_text(
        json.dumps(
            {
                "specimen": "asic",
                "seed": 1,
                "tiles": [],
                "candidates": [],
                "notes": [],
                "overview_meta": None,
            }
        ),
        encoding="utf-8",
    )
    assert review_main([str(run)]) == 0
    assert (run / "review.html").is_file()


def test_dry_run_writes_review_and_multimag(tmp_path: Path):
    out = tmp_path / "ladder-survey"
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
            "0",
            "--max-tiles",
            "40",
            "--ladder-mags",
            "150,400,800",
            "--ladder-hv",
            "15000:etd,5000:etd",
            "--full-ladder-hotspots",
            "1",
            "--quiet",
        ]
    )
    assert rc == 0
    assert (out / "review.html").is_file()
    data = json.loads((out / "map.json").read_text(encoding="utf-8"))
    assert data.get("overview_meta") is not None
    origin = [
        t
        for t in data["tiles"]
        if abs(t["stage_x"]) < 1e-9 and abs(t["stage_y"]) < 1e-9
    ]
    mags = {t["mag"] for t in origin}
    assert 150.0 in mags
    assert 400.0 in mags or 800.0 in mags
    assert any(t.get("hv") is not None for t in data["tiles"])
    assert any(t.get("detector") for t in data["tiles"])
    html = (out / "review.html").read_text(encoding="utf-8")
    assert "Survey review" in html


def test_run_survey_review_html(tmp_path: Path):
    session = FakeSurveySession(seed=1)
    out = tmp_path / "survey-out"
    survey = run_survey(
        session,
        out,
        specimen="asic",
        seed=1,
        max_tiles=30,
        max_instrument_s=120.0,
        half_cells=0,
        frames=1,
        candidate_frames=1,
        ladder_mags=(150.0, 400.0, 800.0),
        ladder_hv=((15000.0, "etd"),),
        full_ladder_hotspots=1,
    )
    session.close()
    assert (out / "review.html").is_file()
    assert survey.overview_meta is not None
