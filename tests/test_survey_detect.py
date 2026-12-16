"""Offline contaminant detection helpers / CLI dry-run."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from sem_hunt.survey_detect import (
    detect_contaminants,
    gray_to_rgb8,
    main,
    render_highlight,
    render_mosaic_highlights,
    run_detect,
)


def _disk(h: int, w: int, cy: float, cx: float, r: float, val: float = 50000) -> np.ndarray:
    img = np.full((h, w), 12000, dtype=np.uint16)
    yy, xx = np.ogrid[:h, :w]
    img[(xx - cx) ** 2 + (yy - cy) ** 2 <= r**2] = int(val)
    return img


def test_detect_bright_disk():
    img = _disk(128, 128, 64, 64, 12)
    blobs = detect_contaminants(img, min_radius_px=5, max_radius_px=40, bright_z=2.5)
    assert len(blobs) >= 1
    b = blobs[0]
    assert abs(b.u - 64) < 4 and abs(b.v - 64) < 4
    assert 8 < b.radius_px < 20


def test_reject_diagonal_bar():
    img = np.full((128, 128), 12000, dtype=np.uint16)
    for i in range(10, 110):
        for t in range(-1, 2):
            j = i + t
            if 0 <= j < 128:
                img[i, j] = 55000
    blobs = detect_contaminants(
        img, min_radius_px=5, max_radius_px=100, min_circularity=0.15, bright_z=2.5
    )
    assert blobs == []


def test_render_highlight_shape():
    img = _disk(64, 64, 32, 32, 10)
    blobs = detect_contaminants(img, min_radius_px=4, max_radius_px=30)
    high = render_highlight(img, blobs)
    assert high.shape == (64, 64, 3)


def test_render_mosaic_highlights():
    base = gray_to_rgb8(np.full((64, 80), 20000, dtype=np.uint16))
    meta = {
        "mode": "stage_stitch",
        "width": 80,
        "height": 64,
        "x_min": -1e-4,
        "x_max": 1e-4,
        "y_min": -8e-5,
        "y_max": 8e-5,
        "m_per_px": 2.5e-6,
    }
    hits = [
        {
            "stage_x": 0.0,
            "stage_y": 0.0,
            "radius_m": 1e-5,
            "score": 5.0,
            "kind": "bead",
        }
    ]
    out = render_mosaic_highlights(base, meta, hits)
    assert out.shape == base.shape
    # Centre of overview should pick up yellow/magenta paint.
    cy, cx = 32, 40
    assert out[cy, cx].sum() != base[cy, cx].sum()


def test_run_detect_fixture(tmp_path: Path):
    run = tmp_path / "run"
    tiles = run / "tiles"
    tiles.mkdir(parents=True)
    img = _disk(96, 128, 48, 64, 12)
    Image.fromarray(img).save(tiles / "t0001.png")
    # Tiny stage-stitch overview so mosaic_highlight is written.
    ov = np.full((48, 64), 18000, dtype=np.uint16)
    Image.fromarray(ov).save(run / "overview.png")
    (run / "map.json").write_text(
        json.dumps(
            {
                "specimen": "mems",
                "seed": 1,
                "borders": None,
                "overview_meta": {
                    "mode": "stage_stitch",
                    "width": 64,
                    "height": 48,
                    "x_min": -1e-4,
                    "x_max": 1e-4,
                    "y_min": -7.5e-5,
                    "y_max": 7.5e-5,
                    "m_per_px": (2e-4) / 64,
                },
                "tiles": [
                    {
                        "index": 1,
                        "path": "tiles/t0001.png",
                        "phase": "hires",
                        "stage_x": 0.0,
                        "stage_y": 0.0,
                        "mag": 500.0,
                        "hfw": 2.54e-4,
                        "pixel": 2.54e-4 / 128,
                        "shape": [96, 128],
                        "hv": 15000.0,
                        "detector": "etd",
                        "labels": [],
                    }
                ],
                "candidates": [{"stage_x": 0, "stage_y": 0, "score": 1, "label": "mosaic"}],
                "notes": [],
            }
        ),
        encoding="utf-8",
    )
    summary = run_detect(run, phase="hires", out_subdir="detect")
    assert summary["ok"]
    assert summary["n_hits"] >= 1
    det = run / "detect"
    assert (det / "t0001_highlight.png").is_file()
    assert not (det / "t0001_compare.png").is_file()
    assert not (det / "t0001_original.png").is_file()
    assert (det / "mosaic_highlight.png").is_file()
    assert (det / "gallery.html").is_file()
    assert "mosaic_highlight" in (det / "gallery.html").read_text(encoding="utf-8")
    assert (det / "candidates.json").is_file()
    data = json.loads((run / "map.json").read_text(encoding="utf-8"))
    assert data["candidates"]
    assert data["candidates"][0]["label"] in {"bead", "splatter"}
    assert (run / "review.html").is_file()


def test_cli_main(tmp_path: Path):
    run = tmp_path / "run"
    tiles = run / "tiles"
    tiles.mkdir(parents=True)
    img = _disk(64, 64, 32, 32, 10)
    Image.fromarray(img).save(tiles / "t0.png")
    (run / "map.json").write_text(
        json.dumps(
            {
                "specimen": "mems",
                "seed": 1,
                "tiles": [
                    {
                        "index": 0,
                        "path": "tiles/t0.png",
                        "phase": "hires",
                        "stage_x": 1e-4,
                        "stage_y": -1e-4,
                        "mag": 500,
                        "hfw": 2e-4,
                        "pixel": 2e-4 / 64,
                        "shape": [64, 64],
                    }
                ],
                "candidates": [],
                "notes": [],
            }
        ),
        encoding="utf-8",
    )
    rc = main(["--from-map", str(run), "--phase", "hires"])
    assert rc == 0
