"""Unit tests for vision_detect (no live API unless marked vision)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from sem_hunt.survey_map import composite_overlapping_grid
from sem_hunt.vision_detect import (
    VisionHit,
    add_usage,
    build_vision_prompts,
    downscale_rgb8,
    falsecolor_etd_bse,
    load_challenge_briefing,
    locate_views,
    main,
    package_tile_rgb8,
    parse_anthropic_key_from_keys_md,
    parse_vision_json,
    stitch_overview_with_vision,
    pixel_to_stage,
    prepare_gray_for_vision,
    resolve_anthropic_api_key,
    run_vision_detect,
    run_vision_image_probe,
    scale_hits_to_full,
    usage_from_message,
)
from sem_hunt.vision_prompts import LocatePromptSpec


def test_load_challenge_briefing_particle_find():
    text = load_challenge_briefing("try-hunt-particle-find")
    assert "Loose particle" in text or "particle" in text.lower()
    assert "try-hunt-particle-find" in text or "stage" in text.lower()


def test_load_challenge_generic():
    text = load_challenge_briefing("generic")
    assert "loose particle" in text.lower() or "bead" in text.lower()


def test_build_vision_prompts_json_contract():
    system, user = build_vision_prompts(
        "Find the loose particle.",
        tile_meta={"shape": [768, 1024]},
    )
    assert "JSON" in system or "JSON" in user
    assert "detections" in user
    assert "1024" in user and "768" in user
    assert "u" in user and "v" in user


def test_build_vision_prompts_dual_detectors():
    _, user = build_vision_prompts(
        "Find the particle.",
        tile_meta={"shape": [64, 80]},
        detectors=["ETD", "BSE"],
    )
    assert "ETD" in user and "BSE" in user
    assert "topograph" in user.lower() or "Z" in user


def test_parse_vision_json_plain_and_fenced():
    plain = '{"detections":[{"u":10,"v":20,"radius_px":5,"label":"bead","confidence":0.9}]}'
    hits = parse_vision_json(plain)
    assert len(hits) == 1
    assert hits[0].u == 10 and hits[0].v == 20
    assert hits[0].keep is None
    assert hits[0].object_class == ""

    fenced = "```json\n" + plain + "\n```\nThanks."
    hits2 = parse_vision_json(fenced)
    assert len(hits2) == 1
    assert hits2[0].label == "bead"


def test_parse_vision_json_structured_v2():
    raw = (
        '{"detections":[{"u":1,"v":2,"radius_px":8,"label":"bead","confidence":0.8,'
        '"object_class":"particle","morphology":"compact","on_geometry":true,"keep":true,'
        '"note":"ok"}]}'
    )
    hits = parse_vision_json(raw)
    assert len(hits) == 1
    assert hits[0].object_class == "particle"
    assert hits[0].morphology == "compact"
    assert hits[0].on_geometry is True
    assert hits[0].keep is True


def test_parse_vision_json_empty():
    assert parse_vision_json('{"detections":[]}') == []
    assert parse_vision_json("") == []


def test_pixel_to_stage_centre_and_left():
    # Centre pixel → stage centre.
    sx, sy = pixel_to_stage(
        512, 384, stage_x=1e-4, stage_y=-2e-4, pixel=1e-6, width=1024, height=768
    )
    assert abs(sx - 1e-4) < 1e-12
    assert abs(sy - (-2e-4)) < 1e-12
    # Image left (u=0) → +stage X relative to centre.
    sx_l, _ = pixel_to_stage(
        0, 384, stage_x=0.0, stage_y=0.0, pixel=1e-6, width=1024, height=768
    )
    assert sx_l > 0


def test_scale_hits_to_full():
    hits = [
        VisionHit(
            u=100,
            v=50,
            radius_px=10,
            label="bead",
            confidence=0.8,
            object_class="particle",
            morphology="compact",
            on_geometry=False,
            keep=True,
        )
    ]
    scaled = scale_hits_to_full(hits, scale_u=2.0, scale_v=2.0)
    assert scaled[0].u == 200 and scaled[0].v == 100
    assert scaled[0].radius_px == 20
    assert scaled[0].object_class == "particle"
    assert scaled[0].keep is True


def test_package_tile_downscale():
    gray = np.zeros((2000, 3000), dtype=np.uint16)
    rgb, meta = package_tile_rgb8(gray, max_edge=512)
    assert max(rgb.shape[0], rgb.shape[1]) == 512
    assert meta["full_width"] == 3000
    assert abs(meta["scale_u"] * meta["view_width"] - 3000) < 2


def test_parse_anthropic_key_from_keys_md(tmp_path: Path):
    path = tmp_path / "keys.md"
    path.write_text(
        "Team code:\nABC\n\nClaude API Key (dev):\nsk-ant-test-key-value\n",
        encoding="utf-8",
    )
    assert parse_anthropic_key_from_keys_md(path) == "sk-ant-test-key-value"
    assert parse_anthropic_key_from_keys_md(tmp_path / "missing.md") is None


def test_resolve_anthropic_api_key_prefers_env(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
    keys = tmp_path / "keys.md"
    keys.write_text("Claude API Key:\nsk-ant-from-file\n", encoding="utf-8")
    assert resolve_anthropic_api_key(keys_md=keys, load_env=False) == "from-env"


def test_resolve_anthropic_api_key_falls_back_to_keys_md(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    keys = tmp_path / "keys.md"
    keys.write_text("Claude API Key:\nsk-ant-from-file\n", encoding="utf-8")
    assert resolve_anthropic_api_key(keys_md=keys, load_env=False) == "sk-ant-from-file"


def test_usage_from_message_and_add():
    msg = SimpleNamespace(
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=20,
            cache_read_input_tokens=5,
        )
    )
    u = usage_from_message(msg)
    assert u["input_tokens"] == 100
    assert u["output_tokens"] == 20
    assert u["total_tokens"] == 120
    assert u["cache_read_input_tokens"] == 5
    summed = add_usage(u, {"input_tokens": 10, "output_tokens": 1})
    assert summed["input_tokens"] == 110
    assert summed["total_tokens"] == 131


def test_run_vision_detect_dry_run(tmp_path: Path):
    # Minimal mosaic-like run dir.
    tiles_dir = tmp_path / "tiles"
    tiles_dir.mkdir()
    img = np.full((64, 80), 20000, dtype=np.uint16)
    Image.fromarray(img).save(tiles_dir / "t0000_hires.png")
    map_data = {
        "specimen": "mems",
        "seed": 1,
        "tiles": [
            {
                "index": 0,
                "path": "tiles/t0000_hires.png",
                "stage_x": 0.0,
                "stage_y": 0.0,
                "mag": 500,
                "hfw": 2.54e-4,
                "pixel": 2.54e-4 / 80,
                "hv": 15000,
                "detector": "etd",
                "shape": [64, 80],
                "phase": "hires",
            }
        ],
        "candidates": [],
        "notes": [],
        "overview_meta": {
            "mode": "stage_stitch",
            "width": 80,
            "height": 64,
            "x_min": -1e-4,
            "x_max": 1e-4,
            "y_min": -8e-5,
            "y_max": 8e-5,
            "m_per_px": 2.5e-6,
        },
    }
    (tmp_path / "map.json").write_text(json.dumps(map_data), encoding="utf-8")
    # Tiny overview for mosaic paint.
    Image.fromarray(np.full((64, 80), 18000, dtype=np.uint16)).save(tmp_path / "overview.png")

    fake = [
        VisionHit(u=40, v=32, radius_px=6, label="bead", confidence=0.95, note="test")
    ]
    summary = run_vision_detect(
        tmp_path,
        challenge_id="generic",
        phase="hires",
        max_tiles=4,
        dry_run=True,
        fake_hits=fake,
        update_map=True,
    )
    assert summary["ok"]
    assert summary["n_hits"] == 1
    assert "usage" in summary
    vision_dir = tmp_path / "vision"
    assert (vision_dir / "candidates.json").is_file()
    assert (vision_dir / "gallery.html").is_file()
    assert (vision_dir / "t0000_highlight.png").is_file()
    assert (vision_dir / "mosaic_highlight.png").is_file()
    updated = json.loads((tmp_path / "map.json").read_text(encoding="utf-8"))
    assert any(str(c.get("label", "")).startswith("vision:") for c in updated["candidates"])


def test_run_vision_image_probe_dry_run(tmp_path: Path):
    img_path = tmp_path / "frame.png"
    Image.fromarray(np.full((48, 64), 12000, dtype=np.uint16)).save(img_path)
    out = tmp_path / "probe"
    fake = [VisionHit(u=10, v=12, radius_px=4, label="bead", confidence=0.8)]
    summary = run_vision_image_probe(
        img_path,
        challenge_id="generic",
        out_dir=out,
        dry_run=True,
        fake_hits=fake,
        prepared=True,
    )
    assert summary["ok"]
    assert summary["n_hits"] == 1
    assert summary["usage"] == {}
    assert summary["prepared"] is True
    assert (out / "probe.json").is_file()
    assert (out / "raw_response.json").is_file()
    assert (out / "highlight.png").is_file()


def test_run_vision_image_probe_dual_dry_run(tmp_path: Path):
    etd = tmp_path / "etd.png"
    bse = tmp_path / "bse.png"
    Image.fromarray(np.full((32, 40), 10000, dtype=np.uint16)).save(etd)
    Image.fromarray(np.full((32, 40), 11000, dtype=np.uint16)).save(bse)
    out = tmp_path / "dual"
    summary = run_vision_image_probe(
        etd_path=etd,
        bse_path=bse,
        challenge_id="generic",
        out_dir=out,
        dry_run=True,
        prepared=True,
    )
    assert summary["ok"]
    assert "ETD" in summary["images"] and "BSE" in summary["images"]
    gray = np.asarray(Image.open(etd))
    _, meta = prepare_gray_for_vision(gray, max_edge=64)
    assert meta["view_width"] <= 64


def test_cli_dry_run(tmp_path: Path):
    tiles_dir = tmp_path / "tiles"
    tiles_dir.mkdir()
    Image.fromarray(np.zeros((32, 32), dtype=np.uint16)).save(tiles_dir / "t.png")
    (tmp_path / "map.json").write_text(
        json.dumps(
            {
                "tiles": [
                    {
                        "index": 0,
                        "path": "tiles/t.png",
                        "stage_x": 0,
                        "stage_y": 0,
                        "mag": 500,
                        "pixel": 1e-6,
                        "shape": [32, 32],
                        "phase": "hires",
                    }
                ],
                "candidates": [],
                "notes": [],
            }
        ),
        encoding="utf-8",
    )
    assert main(["--from-map", str(tmp_path), "--challenge", "generic", "--dry-run"]) == 0


def test_cli_image_dry_run(tmp_path: Path):
    img = tmp_path / "f.png"
    Image.fromarray(np.zeros((16, 16), dtype=np.uint16)).save(img)
    out = tmp_path / "out"
    assert (
        main(
            [
                "--image",
                str(img),
                "--challenge",
                "generic",
                "--out-dir",
                str(out),
                "--dry-run",
                "--prepared",
            ]
        )
        == 0
    )
    assert (out / "probe.json").is_file()


def test_cli_dual_etd_bse_dry_run(tmp_path: Path):
    etd = tmp_path / "e.png"
    bse = tmp_path / "b.png"
    Image.fromarray(np.zeros((16, 16), dtype=np.uint16)).save(etd)
    Image.fromarray(np.zeros((16, 16), dtype=np.uint16)).save(bse)
    out = tmp_path / "dual-out"
    assert (
        main(
            [
                "--etd",
                str(etd),
                "--bse",
                str(bse),
                "--challenge",
                "generic",
                "--out-dir",
                str(out),
                "--dry-run",
                "--prepared",
            ]
        )
        == 0
    )
    probe = json.loads((out / "probe.json").read_text(encoding="utf-8"))
    assert probe["prepared"] is True


def test_falsecolor_channels_and_shape_refuse():
    etd = np.array([[0, 10], [20, 100]], dtype=np.uint8)
    bse = np.array([[100, 0], [0, 50]], dtype=np.uint8)
    rgb = falsecolor_etd_bse(etd, bse)
    assert rgb.shape == (2, 2, 3)
    assert int(rgb[..., 2].sum()) == 0
    assert int(rgb[1, 1, 0]) >= int(rgb[0, 0, 0])
    assert int(rgb[0, 0, 1]) >= int(rgb[0, 1, 1])
    with pytest.raises(ValueError, match="shapes differ"):
        falsecolor_etd_bse(etd, bse[:1])


def test_downscale_rgb8_keeps_channels():
    rgb = np.zeros((2000, 1000, 3), dtype=np.uint8)
    rgb[..., 0] = 200
    rgb[..., 1] = 10
    view, meta = downscale_rgb8(rgb, max_edge=100)
    assert max(view.shape[:2]) <= 100
    assert float(view[..., 0].mean()) > float(view[..., 1].mean())
    assert int(view[..., 2].max()) == 0
    assert meta["scale_u"] > 1


def test_locate_views_falsecolor_is_not_restretched(monkeypatch):
    import base64
    import io

    seen: dict[str, object] = {}

    def _fake(**kwargs):
        seen["images"] = kwargs["images"]
        seen["user"] = kwargs["user"]
        return '{"detections":[]}', {"input_tokens": 1, "output_tokens": 1}

    monkeypatch.setattr("sem_hunt.vision_detect.call_anthropic_vision", _fake)
    rgb = np.zeros((8, 8, 3), dtype=np.uint8)
    rgb[..., 0] = 255
    rgb[..., 1] = 10
    hits, usage, _raw = locate_views(
        [("", rgb)],
        LocatePromptSpec(
            task_id="try-hunt-particle-find",
            detectors=("etd", "bse"),
            fusion="falsecolor",
            width_px=8,
            height_px=8,
        ),
        model="claude-sonnet-5-5",
        api_key="sk-test",
    )
    assert hits == []
    assert usage["input_tokens"] == 1
    user = str(seen["user"])
    assert "red = ETD" in user
    assert "aligned views" not in user.lower()
    images = seen["images"]
    assert isinstance(images, list) and len(images) == 1
    blob = base64.standard_b64decode(images[0][1])
    sent = np.asarray(Image.open(io.BytesIO(blob)))
    assert float(sent[..., 0].mean()) > 200
    assert float(sent[..., 1].mean()) < 30
    assert int(sent[..., 2].max()) == 0


def test_truncated_stitch_reply_keeps_the_steps():
    from sem_hunt.vision_prompts import parse_stitch_json

    text = '{"step_u_px":596,"step_v_px":624,"note":"Estimated from the edge'
    parsed = parse_stitch_json(text)
    assert parsed["step_u_px"] == 596
    assert parsed["step_v_px"] == 624


def test_overlapping_grid_joins_a_shared_edge():
    left = np.zeros((20, 40), dtype=np.uint16)
    right = np.zeros((20, 40), dtype=np.uint16)
    left[:, 30] = 40000
    right[:, 5] = 40000
    canvas, meta = composite_overlapping_grid(
        [left, right],
        [(0.0, 0.0), (-1.0, 0.0)],
        step_u_px=25,
        step_v_px=20,
        max_dim=0,
    )
    assert canvas is not None and meta is not None
    row = canvas[10]
    peaks = np.where(row > 20000)[0]
    assert peaks.size >= 1
    assert int(peaks.max()) - int(peaks.min()) <= 2


def test_vision_stitch_uses_the_model_step(tmp_path: Path, monkeypatch):
    run = tmp_path / "survey"
    tiles = run / "tiles"
    tiles.mkdir(parents=True)
    origin = np.zeros((32, 48), dtype=np.uint16)
    neighbour = np.zeros((32, 48), dtype=np.uint16)
    origin[:, 36] = 50000
    neighbour[:, 6] = 50000
    Image.fromarray(origin).save(tiles / "a.png")
    Image.fromarray(neighbour).save(tiles / "b.png")
    (run / "map.json").write_text(
        json.dumps(
            {
                "tiles": [
                    {
                        "phase": "overview",
                        "path": "tiles/a.png",
                        "stage_x": 0.0,
                        "stage_y": 0.0,
                        "pixel": 1e-5,
                        "index": 0,
                    },
                    {
                        "phase": "overview",
                        "path": "tiles/b.png",
                        "stage_x": -3e-4,
                        "stage_y": 0.0,
                        "pixel": 1e-5,
                        "index": 1,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    def _fake(**kwargs):
        assert kwargs["images"]
        assert "step_u_px" in kwargs["system"]
        return ('{"step_u_px": 30, "step_v_px": 20, "note": "edge meets"}', {"input_tokens": 1})

    monkeypatch.setattr("sem_hunt.vision_detect.call_anthropic_vision", _fake)
    meta = stitch_overview_with_vision(run, caller=_fake)
    assert meta["step_u_px"] == 30
    assert (run / "overview.png").is_file()
    assert "edge meets" in (run / "stitch.json").read_text(encoding="utf-8")


@pytest.mark.vision
def test_live_anthropic_optional():
    key = resolve_anthropic_api_key()
    if not key:
        pytest.skip("ANTHROPIC_API_KEY not set (.env or .local/keys.md)")
    # Smoke only: resolve key without spending tokens in CI.
    assert key.startswith("sk-")
