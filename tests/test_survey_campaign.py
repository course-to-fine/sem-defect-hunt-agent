"""Dry-run campaign + run metadata helpers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sem_hunt.survey_map import (
    StageAABB,
    build_run_metadata,
    sample_dims_from_borders,
)
from sem_hunt.survey_campaign import CAMPAIGN_SPECIMENS, main


def test_sample_dims_from_borders():
    dims = sample_dims_from_borders(
        StageAABB(x_min=-1e-4, x_max=2e-4, y_min=-5e-5, y_max=5e-5)
    )
    assert dims is not None
    assert abs(dims["width_m"] - 3e-4) < 1e-12
    assert abs(dims["height_m"] - 1e-4) < 1e-12


def test_build_run_metadata_keys():
    run = build_run_metadata(
        kind="mosaic",
        specimen="mems",
        seed=1,
        preset_id="bse_15kv",
        instrument={"hv": 15000, "detector": "bse"},
        borders=StageAABB(-1e-4, 1e-4, -1e-4, 1e-4),
        timing={"total_wall_s": 1.0},
    )
    assert run["preset_id"] == "bse_15kv"
    assert run["sample"]["width_m"] == 2e-4
    assert "timing" in run and run["timing"]["total_wall_s"] == 1.0
    assert run["feature"]["pitch_uncertain"] is True


def test_campaign_specimens():
    assert CAMPAIGN_SPECIMENS == ("mems", "soimems", "asic", "metalens")


def test_campaign_dry_run_one_preset(tmp_path: Path):
    rc = main(
        [
            "--out-root",
            str(tmp_path),
            "--specimens",
            "mems",
            "--only",
            "etd_15kv",
            "--max-tiles",
            "4",
            "--half-cells",
            "1",
            "--step-m",
            "4e-4",
            "--max-instrument-s",
            "60",
            "--dry-run",
            "--quiet",
        ]
    )
    assert rc == 0
    extent = tmp_path / "survey-mems-extent"
    mosaic = tmp_path / "survey-mems-mosaic-etd_15kv"
    assert (extent / "map.json").is_file()
    assert (mosaic / "map.json").is_file()
    extent_map = json.loads((extent / "map.json").read_text(encoding="utf-8"))
    mosaic_map = json.loads((mosaic / "map.json").read_text(encoding="utf-8"))
    assert extent_map.get("run") is not None
    assert "timing" in extent_map["run"]
    assert "overview_wall_s" in extent_map["run"]["timing"]
    assert mosaic_map["run"]["preset_id"] == "etd_15kv"
    assert "acquire_wall_s" in mosaic_map["run"]["timing"]
    assert "budget_estimate" in extent_map["run"]
    assert "budget_estimate" in mosaic_map["run"]
    assert "actions" in extent_map["run"]["timing"]
    if mosaic_map.get("borders"):
        assert mosaic_map["run"]["sample"] is not None
        assert mosaic_map["run"]["sample"]["width_m"] > 0
    # Resume skips existing maps.
    rc2 = main(
        [
            "--out-root",
            str(tmp_path),
            "--specimens",
            "mems",
            "--only",
            "etd_15kv",
            "--dry-run",
            "--quiet",
        ]
    )
    assert rc2 == 0
    rollups = list(tmp_path.glob("survey-campaign-*.json"))
    assert rollups
    rollup = json.loads(rollups[-1].read_text(encoding="utf-8"))
    assert "review_note" in rollup
    assert "budget_estimate" in rollup
    assert "budget_actual" in rollup
    assert "budget_delta" in rollup
    assert "total_actions" in rollup
    assert any(s.get("review_bse_first") is not None for s in rollup["by_specimen"])
    # First-pass maps (before resume skip) expose actions + reconcile.
    assert "actions" in extent_map["run"]["timing"]
    assert "budget_delta" in extent_map["run"]
    assert "budget_delta" in mosaic_map["run"]
    assert "actions" in mosaic_map["run"]["timing"]


def test_campaign_estimate_only(capsys):
    rc = main(
        [
            "--estimate-only",
            "--specimens",
            "soimems",
            "--only",
            "bse_15kv",
            "--half-cells",
            "3",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["ok"] is True
    est = payload["budget_estimate"]
    # extent 49 + mosaic fallback 64 @ AF=4
    assert est["actions"] == 50 + 208
    assert est["instrument_s"] == pytest.approx(63.7 + 268.014977, rel=1e-6)
