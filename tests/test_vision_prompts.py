"""Locate prompt contract (locate-prompt-v1) golden checks."""

from __future__ import annotations

from sem_hunt.vision_prompts import (
    COORDINATE_CONTRACT,
    JSON_DETECTION_SCHEMA,
    LOCATE_PROMPT_VERSION,
    LocatePromptSpec,
    build_locate_prompts,
    build_locate_prompts_from_tile_meta,
    cue_for_task,
)
from sem_hunt.vision_detect import build_vision_prompts


def test_locate_prompt_version_and_contract():
    bundle = build_locate_prompts(
        LocatePromptSpec(
            task_id="try-hunt-gap-particle",
            width_px=1024,
            height_px=768,
            detectors=("etd",),
            mag=800.0,
            pixel_m=1e-7,
            stage_x_m=0.0,
            stage_y_m=0.0,
        )
    )
    assert bundle.version == LOCATE_PROMPT_VERSION
    assert LOCATE_PROMPT_VERSION in bundle.system
    assert COORDINATE_CONTRACT in bundle.user
    assert JSON_DETECTION_SCHEMA in bundle.user
    assert "1024" in bundle.user and "768" in bundle.user
    assert "finger" in bundle.cue.lower() or "gap" in bundle.cue.lower()
    assert "untilted" in bundle.user.lower() or "tilt=rot=srot=0" in bundle.user
    assert bundle.meta["prompt_version"] == LOCATE_PROMPT_VERSION


def test_locate_prompt_deterministic():
    spec = LocatePromptSpec(
        task_id="generic",
        briefing="Find the loose particle.",
        width_px=64,
        height_px=48,
        detectors=("ETD", "BSE"),
    )
    a = build_locate_prompts(spec)
    b = build_locate_prompts(spec)
    assert a.system == b.system
    assert a.user == b.user


def test_gap_cue_and_generic_cue():
    assert "gap" in cue_for_task("try-hunt-gap-particle").lower()
    assert "particle" in cue_for_task("generic").lower() or "bead" in cue_for_task("generic").lower()
    particle = cue_for_task("try-hunt-particle-find").lower()
    assert "loose particle" in particle or "large" in particle
    assert "corner" in particle or "reject" in particle


def test_wrapper_build_vision_prompts_still_json():
    system, user = build_vision_prompts(
        "Find the loose particle.",
        tile_meta={"shape": [768, 1024]},
        detectors=["ETD", "BSE"],
        task_id="try-hunt-particle-find",
    )
    assert "detections" in user
    assert "ETD" in user and "BSE" in user
    assert COORDINATE_CONTRACT in user
    assert LOCATE_PROMPT_VERSION in system


def test_from_tile_meta_adapter():
    bundle = build_locate_prompts_from_tile_meta(
        "brief",
        tile_meta={"view_width": 80, "view_height": 64, "mag": 500},
        detectors=["bse"],
        task_id="try-hunt-gap-particle",
    )
    assert bundle.meta["width_px"] == 80
    assert bundle.meta["height_px"] == 64
    assert "BSE" in bundle.user
