"""Offline survey_map helpers (no twin)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from sem_hunt.survey_map import (
    StageAABB,
    SurveyMap,
    TileRecord,
    build_overview_montage,
    build_overview_stage_stitch,
    estimate_borders,
    estimate_die_pitch,
    ladder_shot_key,
    lattice_centres,
    parse_ladder_hv,
    parse_ladder_mags,
    plan_aabb_grid,
    plan_grid,
    plan_ladder_shots,
    score_tile_anomalies,
    tile_filename,
)


def test_plan_grid_counts_and_clip():
    pts = plan_grid(0.0, 0.0, 100e-6, half_extent_cells=1, step_hfw=1.0)
    assert len(pts) == 9
    xs = {p[0] for p in pts}
    assert min(xs) == pytest.approx(-100e-6)
    assert max(xs) == pytest.approx(100e-6)


def test_plan_grid_respects_stage_limit():
    pts = plan_grid(
        0.0,
        0.0,
        0.5e-3,
        half_extent_cells=2,
        step_hfw=1.0,
        stage_limit_m=0.6e-3,
    )
    assert all(abs(x) <= 0.6e-3 and abs(y) <= 0.6e-3 for x, y in pts)


def test_plan_aabb_grid_includes_corners_and_clips():
    aabb = StageAABB(
        x_min=-0.6e-3,
        x_max=0.6e-3,
        y_min=-0.4e-3,
        y_max=0.4e-3,
    )
    # step 0.3 mm → 5 x points, 3 y points
    pts = plan_aabb_grid(aabb, hfw=0.5e-3, step_m=0.3e-3, stage_limit_m=0.6e-3)
    xs = sorted({p[0] for p in pts})
    ys = sorted({p[1] for p in pts})
    assert xs[0] == pytest.approx(-0.6e-3)
    assert xs[-1] == pytest.approx(0.6e-3)
    assert ys[0] == pytest.approx(-0.4e-3)
    assert ys[-1] == pytest.approx(0.4e-3)
    assert len(pts) == len(xs) * len(ys)
    assert all(abs(x) <= 0.6e-3 + 1e-12 and abs(y) <= 0.6e-3 + 1e-12 for x, y in pts)


def test_estimate_borders_from_texture_samples():
    # Patterned centre, empty periphery.
    samples = [
        (0.0, 0.0, 100.0),
        (10e-6, 0.0, 90.0),
        (-10e-6, 5e-6, 95.0),
        (200e-6, 0.0, 5.0),
        (0.0, 200e-6, 4.0),
    ]
    aabb = estimate_borders(samples, texture_frac=0.35, expand_m=0.0)
    assert aabb is not None
    assert aabb.x_min == pytest.approx(-10e-6)
    assert aabb.x_max == pytest.approx(10e-6)
    assert aabb.y_min == pytest.approx(0.0)
    assert aabb.y_max == pytest.approx(5e-6)


def test_estimate_borders_single_tile_with_expand():
    samples = [(0.0, 0.0, 100.0), (500e-6, 0.0, 5.0)]
    aabb = estimate_borders(samples, expand_m=50e-6)
    assert aabb is not None
    assert aabb.x_min == pytest.approx(-50e-6)
    assert aabb.x_max == pytest.approx(50e-6)


def _grid_tile(pitch_px: int = 16, h: int = 128, w: int = 128) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    line_w = max(1, pitch_px // 8)
    lines = ((xx % pitch_px) < line_w) | ((yy % pitch_px) < line_w)
    img = np.where(lines, 42000.0, 15000.0)
    return img.astype(np.uint16)


def test_estimate_die_pitch_on_grid():
    pitch_px = 16
    pixel_m = 1.0e-6
    img = _grid_tile(pitch_px=pitch_px)
    est = estimate_die_pitch(
        img,
        pixel_m,
        min_pitch_m=4e-6,
        max_pitch_m=80e-6,
        min_peak_ratio=0.05,
    )
    assert est.pitch_x_m is not None
    assert est.pitch_y_m is not None
    for p in (est.pitch_x_m, est.pitch_y_m):
        assert p is not None
        ratio = p / (pitch_px * pixel_m)
        assert abs(ratio - 1.0) < 0.25


def test_score_tile_anomalies_bright_blob():
    img = np.full((64, 64), 20000, dtype=np.uint16)
    img[20:28, 30:38] = 60000
    score, labels, detail = score_tile_anomalies(img, bright_z=4.0)
    assert score > 0
    assert "bright_blob" in labels
    assert "anomaly" in labels
    assert "bright_centroid" in detail


def test_lattice_centres_and_map_json(tmp_path: Path):
    borders = StageAABB(-40e-6, 40e-6, -40e-6, 40e-6)
    from sem_hunt.survey_map import LatticeEstimate

    lattice = LatticeEstimate(
        pitch_x_m=20e-6,
        pitch_y_m=20e-6,
        origin_x_m=0.0,
        origin_y_m=0.0,
        confident=True,
    )
    pts = lattice_centres(borders, lattice, max_points=100)
    assert len(pts) >= 9
    assert all(borders.contains(x, y) for x, y in pts)

    survey = SurveyMap(specimen="asic", seed=1, borders=borders, lattice=lattice)
    survey.tiles.append(
        TileRecord(
            index=0,
            path="tiles/t0000.png",
            stage_x=0.0,
            stage_y=0.0,
            mag=150.0,
            hfw=100e-6,
            pixel=1e-7,
            shape=[192, 256],
            phase="overview",
            texture=50.0,
        )
    )
    out = survey.write_json(tmp_path / "map.json")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["specimen"] == "asic"
    assert data["borders"]["x_max"] == pytest.approx(40e-6)
    assert data["lattice"]["confident"] is True
    assert len(data["tiles"]) == 1


def test_tile_filename_stable():
    name = tile_filename(3, mag=150.0, stage_x=1.5e-6, stage_y=-2e-6, phase="overview")
    assert name.startswith("t0003_overview_mag150_")
    assert name.endswith(".png")


def test_plan_ladder_shots_dedupe_and_full_n():
    hotspots = [
        (10.0, 0.0, 0.0, "bright_blob"),
        (5.0, 10e-6, 0.0, "dark_void"),
        (1.0, 20e-6, 0.0, "anomaly"),
    ]
    already = {
        ladder_shot_key(0.0, 0.0, 150.0, 15000.0, "etd"),
    }
    shots = plan_ladder_shots(
        hotspots,
        mags=(150.0, 400.0),
        hv_sets=((15000.0, "etd"), (5000.0, "etd")),
        full_ladder_n=1,
        already=already,
    )
    # Top hotspot: 2 mags × 2 HV minus the already-acquired 150/15kV/etd → 3
    # Other two: mag-only @ survey HV → 2 mags each → 4; total 7
    assert len(shots) == 7
    full = [s for s in shots if s.full_hv]
    assert all(s.stage_x == 0.0 for s in full)
    assert any(s.hv == 5000.0 for s in full)


def test_parse_ladder_helpers():
    assert parse_ladder_mags("150,400") == (150.0, 400.0)
    assert parse_ladder_hv("15000:etd,5000:etd") == (
        (15000.0, "etd"),
        (5000.0, "etd"),
    )


def test_overview_montage_meta():
    imgs = [np.full((32, 32), 1000, dtype=np.uint16) for _ in range(4)]
    pos = [(0.0, 0.0), (1e-6, 0.0), (0.0, 1e-6), (1e-6, 1e-6)]
    canvas, meta = build_overview_montage(imgs, pos, thumb=8, tile_indices=[0, 1, 2, 3])
    assert canvas is not None
    assert meta is not None
    assert meta["thumb"] == 8
    assert meta["cols"] == 2 and meta["rows"] == 2
    assert len(meta["cells"]) == 4
    assert meta.get("sem_stage_flip") is True
    # Higher stage_x sits left (col 0); higher stage_y sits top (row 0).
    by_stage = {(c["stage_x"], c["stage_y"]): c for c in meta["cells"]}
    assert by_stage[(1e-6, 1e-6)]["col"] == 0
    assert by_stage[(1e-6, 1e-6)]["row"] == 0
    assert by_stage[(0.0, 0.0)]["col"] == 1
    assert by_stage[(0.0, 0.0)]["row"] == 1


def test_overview_stage_stitch_aspect_and_click_meta():
    # Two side-by-side FOVs; left image brighter on its left (= +stage).
    a = np.full((48, 64), 1000, dtype=np.uint16)
    a[:, :20] = 40000
    b = np.full((48, 64), 2000, dtype=np.uint16)
    b[:, :20] = 50000
    hfw = 100e-6
    tiles = [
        {
            "index": 0,
            "stage_x": 0.0,
            "stage_y": 0.0,
            "hfw": hfw,
            "pixel": hfw / 64,
            "mag": 500,
            "shape": [48, 64],
        },
        {
            "index": 1,
            "stage_x": 70e-6,
            "stage_y": 0.0,
            "hfw": hfw,
            "pixel": hfw / 64,
            "mag": 500,
            "shape": [48, 64],
        },
    ]
    canvas, meta = build_overview_stage_stitch(tiles, [a, b], max_dim=128)
    assert canvas is not None and meta is not None
    assert meta["mode"] == "stage_stitch"
    assert meta["width"] >= meta["height"]  # landscape FOVs
    # Higher stage_x tile occupies the left side of the canvas.
    left_mean = float(canvas[:, : canvas.shape[1] // 4].mean())
    right_mean = float(canvas[:, -canvas.shape[1] // 4 :].mean())
    assert left_mean > right_mean
