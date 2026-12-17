"""Locate prompt contract (locate-prompt-v2) golden checks."""

from __future__ import annotations

from sem_hunt.vision_prompts import (
    CLASSIFICATION_CONTRACT,
    CONTEXT_PROMPT_VERSION,
    COORDINATE_CONTRACT,
    JSON_DETECTION_SCHEMA,
    LOCATE_PROMPT_VERSION,
    MEASURE_PROMPT_VERSION,
    LocatePromptSpec,
    build_context_prompts,
    build_locate_prompts,
    build_locate_prompts_from_tile_meta,
    build_measure_prompts,
    build_vision_retry_notes,
    cue_for_task,
    parse_context_json,
    parse_measure_json,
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
    assert LOCATE_PROMPT_VERSION == "locate-prompt-v2"
    assert LOCATE_PROMPT_VERSION in bundle.system
    assert COORDINATE_CONTRACT in bundle.user
    assert CLASSIFICATION_CONTRACT in bundle.user
    assert JSON_DETECTION_SCHEMA in bundle.user
    assert "object_class" in bundle.user
    assert '"keep"' in bundle.user or "keep" in bundle.user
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
    assert "keep=true" in particle or "keep=false" in particle
    gap = cue_for_task("try-hunt-gap-particle").lower()
    assert "keep=true" in gap or "keep=false" in gap
    unetched = cue_for_task("try-hunt-patch-unetched").lower()
    assert "unetched" in unetched
    assert "no pillars" in unetched
    assert "largest compact" not in unetched
    etched = cue_for_task("try-hunt-patch-etched").lower()
    assert "missing" in etched
    assert "dust" in etched
    assert "substrate" in etched
    assert etched != unetched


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


def test_vision_retry_notes_in_user_prompt():
    notes = build_vision_retry_notes(
        [
            {
                "u": 12.0,
                "v": 34.0,
                "object_class": "geometry",
                "morphology": "elongated",
                "keep": False,
                "filtered": "keep_false",
                "note": "finger tip",
            }
        ],
        task_id="try-hunt-particle-find",
    )
    assert "RETRY (same frame)" in notes
    assert "finger tip" in notes
    bundle = build_locate_prompts(
        LocatePromptSpec(
            task_id="try-hunt-particle-find",
            width_px=64,
            height_px=64,
            extra_notes=notes,
        )
    )
    assert "RETRY (same frame)" in bundle.user
    assert "keep_false" in bundle.user


def test_falsecolor_view_line_keeps_contract_version():
    bundle = build_locate_prompts(
        LocatePromptSpec(
            task_id="try-hunt-particle-find",
            width_px=64,
            height_px=48,
            detectors=("etd", "bse"),
            fusion="falsecolor",
        )
    )
    assert bundle.version == "locate-prompt-v2"
    assert LOCATE_PROMPT_VERSION in bundle.system
    assert "red = ETD" in bundle.user
    assert "green = BSE" in bundle.user
    assert "blue = 0" in bundle.user
    assert "Coordinates are on this image grid" in bundle.user
    assert "aligned views" not in bundle.user.lower()
    assert "first (primary)" not in bundle.user
    assert bundle.meta["fusion"] == "falsecolor"
    assert COORDINATE_CONTRACT in bundle.user


def test_dual_png_view_line_unchanged_without_fusion():
    bundle = build_locate_prompts(
        LocatePromptSpec(
            task_id="try-hunt-particle-find",
            width_px=64,
            height_px=48,
            detectors=("ETD", "BSE"),
        )
    )
    assert "aligned views in order" in bundle.user
    assert bundle.meta["fusion"] == ""
    assert "red = ETD" not in bundle.user


def test_context_prompt_is_a_keep_check():
    bundle = build_context_prompts(width_px=1024, height_px=768)
    assert bundle.version == CONTEXT_PROMPT_VERSION
    assert CONTEXT_PROMPT_VERSION == "context-prompt-v1"
    assert "keep" in bundle.system
    parsed = parse_context_json(
        '{"keep": false, "u": 10, "v": 20, "radius_px": 4, "note": "disc"}'
    )
    assert parsed["keep"] is False
    assert parsed["radius_px"] == 4.0


def test_measure_prompt_is_separate_from_locate():
    bundle = build_measure_prompts(width_px=1024, height_px=768, pixel_m=1.2e-7)
    assert bundle.version == MEASURE_PROMPT_VERSION
    assert MEASURE_PROMPT_VERSION == "measure-prompt-v2"
    trio = build_measure_prompts(
        width_px=1024, height_px=768, pixel_m=1.2e-7, n_frames=3
    )
    assert "3 repeats" in trio.system
    assert "scan noise" in trio.system
    assert LOCATE_PROMPT_VERSION == "locate-prompt-v2"
    assert "edge_u0" in bundle.system
    parsed = parse_measure_json(
        '```json\n{"edge_u1": 700, "edge_u0": 200, "error_px": 0.2, "note": "film"}\n```'
    )
    assert parsed["edge_u0"] == 200.0
    assert parsed["edge_u1"] == 700.0
    assert parsed["error_px"] == 1.0
