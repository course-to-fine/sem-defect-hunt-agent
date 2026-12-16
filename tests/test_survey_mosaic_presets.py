"""Preset table + dry-run mosaic batch plumbing."""

from __future__ import annotations

import json
from pathlib import Path

from sem_hunt.survey_mosaic_presets import DEFAULT_PRESETS, main, preset_by_id


def test_default_preset_ids():
    ids = {p.id for p in DEFAULT_PRESETS}
    assert ids == {"etd_15kv", "etd_5kv", "bse_15kv", "etd_15kv_dwell"}
    assert preset_by_id("etd_5kv").hv == 5000.0
    assert preset_by_id("bse_15kv").detector == "bse"


def test_presets_dry_run(tmp_path: Path):
    src = tmp_path / "survey-mems-mosaic"
    src.mkdir()
    (src / "map.json").write_text(
        json.dumps(
            {
                "specimen": "mems",
                "seed": 1,
                "borders": {
                    "x_min": -6e-4,
                    "x_max": 6e-4,
                    "y_min": -6e-4,
                    "y_max": 6e-4,
                },
                "tiles": [],
                "candidates": [],
                "notes": [],
            }
        ),
        encoding="utf-8",
    )
    # Only one preset + tiny caps so FakeSurveySession finishes quickly.
    rc = main(
        [
            "--from-map",
            str(src),
            "--out-root",
            str(tmp_path),
            "--only",
            "etd_15kv",
            "--max-tiles",
            "2",
            "--max-instrument-s",
            "30",
            "--dry-run",
            "--quiet",
        ]
    )
    assert rc == 0
    out = tmp_path / "survey-mems-mosaic-etd_15kv"
    assert (out / "map.json").is_file()
