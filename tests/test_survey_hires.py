"""Offline hi-res pass planning / CLI dry-run."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from sem_hunt.survey_hires import _hotspots_from_map, main


def test_hotspots_rescore_overview_pngs(tmp_path: Path):
    tiles = tmp_path / "tiles"
    tiles.mkdir()
    img = np.full((64, 64), 20000, dtype=np.uint16)
    img[20:28, 30:38] = 60000
    Image.fromarray(img).save(tiles / "t0.png")
    data = {
        "tiles": [
            {
                "path": "tiles/t0.png",
                "phase": "overview",
                "stage_x": 0.0,
                "stage_y": 0.0,
                "labels": [],
                "score": None,
            }
        ],
        "candidates": [],
    }
    hits = _hotspots_from_map(data, max_hotspots=3, run_dir=tmp_path)
    assert hits
    assert hits[0][1] == 0.0 and hits[0][2] == 0.0


def test_hires_dry_run(tmp_path: Path):
    src = tmp_path / "extent"
    (src / "tiles").mkdir(parents=True)
    img = np.full((64, 64), 18000, dtype=np.uint16)
    img[10:18, 10:18] = 62000
    Image.fromarray(img).save(src / "tiles" / "ov.png")
    (src / "map.json").write_text(
        json.dumps(
            {
                "specimen": "mems",
                "seed": 1,
                "borders": {
                    "x_min": -1e-4,
                    "x_max": 1e-4,
                    "y_min": -1e-4,
                    "y_max": 1e-4,
                },
                "tiles": [
                    {
                        "path": "tiles/ov.png",
                        "phase": "overview",
                        "stage_x": 0.0,
                        "stage_y": 0.0,
                        "mag": 250.0,
                        "hfw": 1e-4,
                        "pixel": 1e-7,
                        "shape": [64, 64],
                        "labels": [],
                    }
                ],
                "candidates": [],
                "notes": [],
                "overview_meta": None,
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "hires"
    rc = main(
        [
            "--from-map",
            str(src),
            "--out",
            str(out),
            "--dry-run",
            "--frames",
            "2",
            "--hires-mag",
            "800",
            "--max-hotspots",
            "2",
            "--grid-half",
            "0",
            "--quiet",
        ]
    )
    assert rc == 0
    data = json.loads((out / "map.json").read_text(encoding="utf-8"))
    assert any(t["phase"] == "hires" for t in data["tiles"])
    assert any(t["phase"] == "overview" for t in data["tiles"])
    assert (out / "review.html").is_file()


def test_mosaic_dry_run_covers_borders(tmp_path: Path):
    src = tmp_path / "extent"
    (src / "tiles").mkdir(parents=True)
    img = np.full((64, 64), 18000, dtype=np.uint16)
    Image.fromarray(img).save(src / "tiles" / "ov.png")
    (src / "map.json").write_text(
        json.dumps(
            {
                "specimen": "mems",
                "seed": 1,
                "borders": {
                    "x_min": -2e-4,
                    "x_max": 2e-4,
                    "y_min": -1e-4,
                    "y_max": 1e-4,
                },
                "tiles": [
                    {
                        "index": 0,
                        "path": "tiles/ov.png",
                        "phase": "overview",
                        "stage_x": 0.0,
                        "stage_y": 0.0,
                        "mag": 250.0,
                        "hfw": 2e-4,
                        "pixel": 3e-7,
                        "shape": [64, 64],
                        "hv": 15000.0,
                        "detector": "etd",
                        "labels": [],
                    }
                ],
                "candidates": [],
                "notes": [],
                "overview_meta": {"thumb": 32, "cols": 1, "rows": 1, "cells": []},
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "mosaic"
    rc = main(
        [
            "--from-map",
            str(src),
            "--out",
            str(out),
            "--dry-run",
            "--mosaic",
            "--hires-mag",
            "400",
            "--frames",
            "1",
            "--mosaic-step-m",
            "1.5e-4",
            "--max-tiles",
            "30",
            "--quiet",
        ]
    )
    assert rc == 0
    data = json.loads((out / "map.json").read_text(encoding="utf-8"))
    hires = [t for t in data["tiles"] if t["phase"] == "hires"]
    assert len(hires) >= 4
    xs = [t["stage_x"] for t in hires]
    ys = [t["stage_y"] for t in hires]
    assert min(xs) <= -1.5e-4
    assert max(xs) >= 1.5e-4
    assert min(ys) <= -0.5e-4
    assert max(ys) >= 0.5e-4
    assert (out / "review.html").is_file()
    assert any("mosaic" in n for n in data.get("notes") or [])
