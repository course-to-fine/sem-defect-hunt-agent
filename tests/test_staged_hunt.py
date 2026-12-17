"""Staged vision hunt dry-run (mock vision; no Anthropic)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sem_hunt.adversity import apply_adversity, sample_start_adversity
from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.budget import PRACTICE_BUDGET
from sem_hunt.budget_estimate import estimate_vision_hunt
from sem_hunt.sandbox_adversity import run_trial
from sem_hunt.staged_hunt import (
    StagedHuntConfig,
    _contrast_quality,
    mock_planted_vision,
    plan_coarse_grid,
    run_staged_hunt,
)
from sem_hunt.trace import TraceLogger
from sem_hunt.vision_prompts import LOCATE_PROMPT_VERSION
import numpy as np


def test_plan_coarse_grid_3x3():
    pts = plan_coarse_grid(centre_x=0.0, centre_y=0.0, hfw=100e-6, grid_half=1)
    assert len(pts) == 9


def test_estimate_vision_hunt_formula():
    est = estimate_vision_hunt(grid_half=1, stack_frames=2)
    assert est.kind == "vision_hunt"
    assert est.n_tiles == 9
    assert est.actions > 0
    assert est.assumptions["vision_calls"] == 9 + 1
    assert est.as_dict()["vs_practice"]["actions_frac"] < 1.0


def test_staged_hunt_mock_proposes(tmp_path: Path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-gap-particle", particle_xy=plant)
    # Mild adversity then recover path inside staged hunt.
    session.set(tilt=0.35, rot=0.8, srot=-0.4, focus=0.010, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "trace.jsonl", also_stdout=False)
    result = run_staged_hunt(
        session,
        config=StagedHuntConfig(
            task_id="try-hunt-gap-particle",
            budget=PRACTICE_BUDGET,
            grid_half=1,
            stack_frames=2,
            out_dir=tmp_path / "staged",
        ),
        vision=mock_planted_vision(plant),
        logger=log,
        submit=False,
    )
    session.close()
    assert result["ok"] is True
    assert result["submitted"] is False
    assert result["answer"] is not None
    assert "x" in result["answer"] and "y" in result["answer"]
    assert result["prompt_version"] == LOCATE_PROMPT_VERSION
    assert result["vision_usage"] is not None
    assert any(s["name"] == "recover" for s in result["stages"])
    assert session.last_submit is None
    assert abs(result["answer"]["x"] - plant[0]) < 5e-6
    assert abs(result["answer"]["y"] - plant[1]) < 5e-6


def test_deep_hunt_config_defaults():
    from sem_hunt.staged_hunt import deep_hunt_config

    cfg = deep_hunt_config(task_id="try-hunt-particle-find")
    assert cfg.profile == "deep"
    assert cfg.manual_focus is True
    assert cfg.coarse_mag == 200.0
    assert cfg.coarse_coverage is True
    assert cfg.grid_half == 2
    assert cfg.min_radius_px == 4.0
    assert cfg.min_confidence == 0.25
    assert cfg.burn_to_target is False
    assert cfg.reject_geometry is True
    assert cfg.vision_retry_max == 1
    assert cfg.governor is not None
    assert cfg.keep_rule == "compact_particle"


def test_vision_retry_recovers_after_geometry_reject(tmp_path: Path):
    """First pass keep=false → same-frame retry with critique → keep=true."""
    from sem_hunt.staged_hunt import (
        StagedHuntConfig,
        _locate_filtered_with_retry,
    )
    from sem_hunt.vision_detect import VisionHit
    from sem_hunt.vision_prompts import LocatePromptSpec

    calls: list[str] = []

    def vision_retry_once(gray, spec: LocatePromptSpec, readouts):
        del gray, readouts
        calls.append(spec.extra_notes or "")
        if "RETRY (same frame)" in (spec.extra_notes or ""):
            hit = VisionHit(
                u=64.0,
                v=64.0,
                radius_px=12.0,
                label="bead",
                confidence=0.9,
                note="compact foreign bead",
                object_class="particle",
                morphology="compact",
                on_geometry=False,
                keep=True,
            )
        else:
            hit = VisionHit(
                u=10.0,
                v=10.0,
                radius_px=40.0,
                label="finger tip",
                confidence=0.9,
                note="bare finger tip",
                object_class="geometry",
                morphology="elongated",
                on_geometry=True,
                keep=False,
            )
        return [hit], {"input_tokens": 1, "output_tokens": 1}, "{}"

    log = TraceLogger(tmp_path / "retry.jsonl", also_stdout=False)

    class _Sess:
        actions_used = 0
        time_s_used = 0.0

    gray = np.zeros((128, 128), dtype=np.uint16)
    spec = LocatePromptSpec(
        task_id="try-hunt-particle-find",
        width_px=128,
        height_px=128,
        detectors=("etd",),
        mag=100.0,
        pixel_m=1e-6,
        stage_x_m=0.0,
        stage_y_m=0.0,
    )
    cfg = StagedHuntConfig(
        task_id="try-hunt-particle-find",
        reject_geometry=True,
        vision_retry_max=1,
        min_radius_px=4.0,
        min_confidence=0.25,
    )
    hits, filtered, raw, usage, _raw, meta = _locate_filtered_with_retry(
        gray=gray,
        spec=spec,
        readouts={"pixel": 1e-6, "stageX": 0.0, "stageY": 0.0},
        vision=vision_retry_once,
        cfg=cfg,
        log=log,
        session=_Sess(),  # type: ignore[arg-type]
        phase="vision_coarse",
        stage_x=0.0,
        stage_y=0.0,
        pixel=1e-6,
        width=128,
        height=128,
        pose={"tilt": 0.0, "rot": 0.0, "srot": 0.0},
        usage_total={},
    )
    assert len(calls) == 2
    assert "RETRY (same frame)" in calls[1]
    assert meta["retries_used"] == 1
    assert len(filtered) == 1
    assert filtered[0]["keep"] is True
    assert filtered[0]["object_class"] == "particle"
    assert usage.get("input_tokens", 0) >= 2
    assert len(hits) == 1
    assert len(raw) == 1
    text = (tmp_path / "retry.jsonl").read_text(encoding="utf-8")
    assert "vision_coarse_retry" in text


def test_vision_retry_skipped_when_disabled(tmp_path: Path):
    from sem_hunt.staged_hunt import StagedHuntConfig, _locate_filtered_with_retry
    from sem_hunt.vision_detect import VisionHit
    from sem_hunt.vision_prompts import LocatePromptSpec

    calls = {"n": 0}

    def vision_geo(gray, spec: LocatePromptSpec, readouts):
        del gray, readouts, spec
        calls["n"] += 1
        hit = VisionHit(
            u=10.0,
            v=10.0,
            radius_px=40.0,
            label="pad corner",
            confidence=0.9,
            note="geometry",
            object_class="geometry",
            morphology="unknown",
            on_geometry=True,
            keep=False,
        )
        return [hit], {"input_tokens": 1, "output_tokens": 1}, "{}"

    log = TraceLogger(tmp_path / "no_retry.jsonl", also_stdout=False)

    class _Sess:
        actions_used = 0
        time_s_used = 0.0

    gray = np.zeros((64, 64), dtype=np.uint16)
    spec = LocatePromptSpec(task_id="try-hunt-particle-find", width_px=64, height_px=64)
    cfg = StagedHuntConfig(
        task_id="try-hunt-particle-find",
        reject_geometry=True,
        vision_retry_max=0,
        min_radius_px=4.0,
        min_confidence=0.25,
    )
    _hits, filtered, _raw, _usage, _txt, meta = _locate_filtered_with_retry(
        gray=gray,
        spec=spec,
        readouts={"pixel": 1e-6, "stageX": 0.0, "stageY": 0.0},
        vision=vision_geo,
        cfg=cfg,
        log=log,
        session=_Sess(),  # type: ignore[arg-type]
        phase="vision_mid",
        stage_x=0.0,
        stage_y=0.0,
        pixel=1e-6,
        width=64,
        height=64,
        pose={"tilt": 0.0, "rot": 0.0, "srot": 0.0},
        usage_total={},
    )
    assert calls["n"] == 1
    assert meta["retries_used"] == 0
    assert filtered == []


def test_search_with_no_kept_hit_refuses(tmp_path: Path):
    """An empty search does not invent a locate answer or burn instrument time."""
    from sem_hunt.budget_governor import make_governor
    from sem_hunt.staged_hunt import deep_hunt_config

    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(tilt=0.0, rot=0.0, srot=0.0, focus=0.0112, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "refuse.jsonl", also_stdout=False)

    def vision_empty(gray, spec, readouts):
        del gray, spec, readouts
        return [], {"input_tokens": 0, "output_tokens": 0}, '{"detections":[]}'

    cfg = deep_hunt_config(
        task_id="try-hunt-particle-find",
        grid_half=1,
        coarse_coverage=False,
        manual_focus=False,
        governor=make_governor(use_phase2_prior=False),
        out_dir=tmp_path / "refuse_staged",
    )
    result = run_staged_hunt(
        session,
        config=cfg,
        vision=vision_empty,
        logger=log,
        submit=True,
    )
    session.close()
    assert result["submitted"] is False
    assert result["answer"] is None
    sharp = result.get("sharp") or {}
    assert sharp.get("gate_ok") is False
    stage_names = [s["name"] for s in result["stages"]]
    assert "burn_snr" not in stage_names
    assert "mid_refine" not in stage_names
    assert "refine" not in stage_names


def test_first_kept_hit_centres_without_a_consensus_gate(tmp_path: Path):
    """One kept class hit is enough to centre. There is no mid stage and no burn."""
    from sem_hunt.budget_governor import make_governor
    from sem_hunt.staged_hunt import deep_hunt_config
    from sem_hunt.vision_detect import VisionHit
    from sem_hunt.vision_prompts import LocatePromptSpec

    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(tilt=0.0, rot=0.0, srot=0.0, focus=0.0112, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "weak.jsonl", also_stdout=False)
    calls = {"n": 0}

    def vision_scattered(gray, spec: LocatePromptSpec, readouts):
        import json

        calls["n"] += 1
        # Distinct pixel per call → distinct stage; small radius → not singleton-large.
        u = 10.0 + 40.0 * (calls["n"] % 7)
        v = 10.0 + 30.0 * (calls["n"] % 5)
        hit = VisionHit(
            u=u,
            v=v,
            radius_px=5.0,  # below singleton floor (8); radius filter off in this test
            label="loose particle",
            confidence=0.4,
            note="Compact oval bead",
        )
        raw = json.dumps({"detections": [hit.as_dict()]})
        return [hit], {"input_tokens": 0, "output_tokens": 0}, raw

    cfg = deep_hunt_config(
        task_id="try-hunt-particle-find",
        grid_half=1,
        refine_stack_frames=2,
        burn_to_target=False,
        dual_detector_confirm=False,
        manual_focus=False,
        min_radius_px=0.0,  # isolate consensus gate from radius filter
        governor=make_governor(use_phase2_prior=False),
        out_dir=tmp_path / "weak_staged",
    )
    result = run_staged_hunt(
        session,
        config=cfg,
        vision=vision_scattered,
        logger=log,
        submit=False,
    )
    session.close()
    stage_names = [s["name"] for s in result["stages"]]
    assert "centre" in stage_names
    assert "burn_snr" not in stage_names
    assert "mid_refine" not in stage_names
    assert "refine" not in stage_names


def test_deep_singleton_large_allows_slew(tmp_path: Path):
    """One large coarse hit with weak consensus still slews (singleton-large)."""
    from sem_hunt.budget_governor import make_governor
    from sem_hunt.staged_hunt import deep_hunt_config
    from sem_hunt.vision_detect import VisionHit
    from sem_hunt.vision_prompts import LocatePromptSpec

    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(tilt=0.0, rot=0.0, srot=0.0, focus=0.0112, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "singleton.jsonl", also_stdout=False)
    calls = {"n": 0}

    def vision_one_large(gray, spec: LocatePromptSpec, readouts):
        import json

        calls["n"] += 1
        # Only centre-ish cell returns a large hit; others empty → weak consensus.
        if calls["n"] != 5:
            return [], {"input_tokens": 0, "output_tokens": 0}, '{"detections":[]}'
        h, w = int(gray.shape[0]), int(gray.shape[1])
        hit = VisionHit(
            u=w / 2.0,
            v=h / 2.0,
            radius_px=16.0,
            label="loose particle",
            confidence=0.7,
            note="Compact oval bead",
        )
        return [hit], {"input_tokens": 0, "output_tokens": 0}, json.dumps(
            {"detections": [hit.as_dict()]}
        )

    cfg = deep_hunt_config(
        task_id="try-hunt-particle-find",
        grid_half=1,
        refine_stack_frames=2,
        burn_to_target=False,
        dual_detector_confirm=False,
        manual_focus=False,
        allow_singleton_large=True,  # deep default is False; exercise the exception
        governor=make_governor(use_phase2_prior=False),
        out_dir=tmp_path / "singleton_staged",
    )
    result = run_staged_hunt(
        session,
        config=cfg,
        vision=vision_one_large,
        logger=log,
        submit=False,
    )
    session.close()
    stage_names = [s["name"] for s in result["stages"]]
    assert "centre" in stage_names
    assert "burn_snr" not in stage_names


def test_low_confidence_hit_does_not_centre(tmp_path: Path):
    """A hit under the confidence floor is not a slew target."""
    from sem_hunt.budget_governor import make_governor
    from sem_hunt.staged_hunt import deep_hunt_config
    from sem_hunt.vision_detect import VisionHit
    from sem_hunt.vision_prompts import LocatePromptSpec

    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(tilt=0.0, rot=0.0, srot=0.0, focus=0.0112, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "lowconf.jsonl", also_stdout=False)
    calls = {"n": 0}

    def vision_low_conf(gray, spec: LocatePromptSpec, readouts):
        import json

        calls["n"] += 1
        if calls["n"] != 5:
            return [], {"input_tokens": 0, "output_tokens": 0}, '{"detections":[]}'
        h, w = int(gray.shape[0]), int(gray.shape[1])
        hit = VisionHit(
            u=w / 2.0,
            v=h / 2.0,
            radius_px=28.0,
            label="loose particle",
            confidence=0.1,
            note="Compact oval bead",
        )
        return [hit], {"input_tokens": 0, "output_tokens": 0}, json.dumps(
            {"detections": [hit.as_dict()]}
        )

    cfg = deep_hunt_config(
        task_id="try-hunt-particle-find",
        grid_half=1,
        refine_stack_frames=2,
        burn_to_target=False,
        dual_detector_confirm=False,
        manual_focus=False,
        vision_retry_max=0,
        governor=make_governor(use_phase2_prior=False),
        out_dir=tmp_path / "lowconf_staged",
    )
    result = run_staged_hunt(
        session,
        config=cfg,
        vision=vision_low_conf,
        logger=log,
        submit=False,
    )
    session.close()
    stage_names = [s["name"] for s in result["stages"]]
    assert "centre" not in stage_names
    assert result["answer"] is None
    assert "burn_snr" not in stage_names


def test_deep_max_radius_filter_drops_fov_blob(tmp_path: Path):
    """FOV-wide radius hits are dropped by max_radius_px before ranking."""
    from sem_hunt.staged_hunt import StagedHuntConfig, _apply_hit_filters

    cfg = StagedHuntConfig(max_radius_px=80.0, min_radius_px=8.0, min_confidence=0.0)
    hits = [
        {"radius_px": 300.0, "confidence": 0.9, "label": "loose particle", "note": "bead"},
        {"radius_px": 12.0, "confidence": 0.6, "label": "loose particle", "note": "bead"},
    ]
    kept = _apply_hit_filters(hits, cfg=cfg, pixel=1e-7, apply_max_radius=True)
    assert len(kept) == 1
    assert kept[0]["radius_px"] == 12.0
    # Mid/refine must not apply the coarse max-radius cap.
    mid = _apply_hit_filters(
        [{"radius_px": 85.0, "confidence": 0.6, "label": "loose particle", "note": "bead"}],
        cfg=cfg,
        pixel=1e-7,
        apply_max_radius=False,
    )
    assert len(mid) == 1


def test_speck_on_the_disc_is_not_the_film_square():
    from sem_hunt.staged_hunt import choose_unetched_search_hit

    speck = {"u": 209.5, "v": 373.0, "radius_px": 17.5, "keep": True}
    film = {"u": 462.0, "v": 243.0, "radius_px": 47.0, "keep": False}
    chosen = choose_unetched_search_hit([speck, film], width=1024, height=768)
    assert chosen is not None
    assert chosen["radius_px"] == 47.0


def test_square_near_the_edge_beats_the_disc():
    from sem_hunt.staged_hunt import choose_unetched_search_hit

    square = {
        "u": 993.0,
        "v": 342.0,
        "radius_px": 24.5,
        "keep": True,
        "label": "unetched film square",
    }
    disc = {"u": 774.0, "v": 408.0, "radius_px": 163.0, "keep": False, "label": "pillar disc"}
    chosen = choose_unetched_search_hit([square, disc], width=1024, height=768)
    assert chosen is not None
    assert chosen["label"] == "unetched film square"


def test_partial_film_is_not_a_kept_square():
    from sem_hunt.staged_hunt import square_box_in_frame

    partial = {"u": 405.0, "v": 283.0, "radius_px": 405.0}
    claimed = {"u": 537.0, "v": 294.0, "radius_px": 271.0}
    whole = {"u": 509.0, "v": 253.0, "radius_px": 48.0}
    assert square_box_in_frame(partial, width=1024, height=768) is False
    assert square_box_in_frame(claimed, width=1024, height=768) is False
    assert square_box_in_frame(whole, width=1024, height=768) is True


def test_staged_hunt_deep_dry_proposes(tmp_path: Path):
    from sem_hunt.budget_governor import make_governor
    from sem_hunt.staged_hunt import deep_hunt_config

    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(tilt=0.1, rot=0.0, srot=0.0, focus=0.010, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "deep.jsonl", also_stdout=False)
    cfg = deep_hunt_config(
        task_id="try-hunt-particle-find",
        grid_half=1,
        refine_stack_frames=2,
        burn_to_target=False,
        dual_detector_confirm=False,
        require_strong_consensus=False,
        governor=make_governor(use_phase2_prior=False),
        out_dir=tmp_path / "deep_staged",
    )
    # Shrink focus for FakeSEM action budget.
    result = run_staged_hunt(
        session,
        config=cfg,
        vision=mock_planted_vision(plant),
        logger=log,
        submit=False,
    )
    session.close()
    assert result["answer"] is not None
    assert result["profile"] == "deep"
    assert any(s["name"] == "focus" for s in result["stages"])
    assert all(s["name"] not in ("burn_snr", "mid_refine", "refine") for s in result["stages"])


def test_staged_hunt_mock_submits(tmp_path: Path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=plant)
    session.set(tilt=0.1, rot=0.0, srot=0.0, focus=0.010, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "trace_submit.jsonl", also_stdout=False)
    result = run_staged_hunt(
        session,
        config=StagedHuntConfig(
            task_id="try-hunt-particle-find",
            budget=PRACTICE_BUDGET,
            grid_half=1,
            stack_frames=2,
            out_dir=tmp_path / "staged_submit",
        ),
        vision=mock_planted_vision(plant),
        logger=log,
        submit=True,
    )
    session.close()
    assert result["ok"] is True
    assert result["submitted"] is True
    assert result["submit_result"] is not None
    assert session.last_submit is not None
    assert any(s["name"] == "submit" for s in result["stages"])


def test_run_trial_staged_dry(tmp_path: Path):
    result = run_trial(
        task_id="try-hunt-gap-particle",
        specimen="soimems",
        twin_seed=3,
        master_rng=np.random.default_rng(99),
        budget=PRACTICE_BUDGET,
        max_proposals=1,
        trial_dir=tmp_path / "trial",
        dry_run=True,
        quiet=True,
        engine="staged-vision",
        grid_half=1,
        stack_frames=2,
    )
    assert result["engine"] == "staged-vision"
    assert result["ok"] is True
    assert result["answer"] is not None
    assert result["budget_delta"] is not None
    assert (tmp_path / "trial" / "result.json").is_file()
    assert result.get("prompt_version") == LOCATE_PROMPT_VERSION


def test_unetched_dry_run_proposes_a_length(tmp_path: Path):
    result = run_trial(
        task_id="try-hunt-patch-unetched",
        specimen="metalens",
        twin_seed=7,
        master_rng=np.random.default_rng(7),
        budget=PRACTICE_BUDGET,
        max_proposals=1,
        trial_dir=tmp_path / "unetched",
        dry_run=True,
        quiet=True,
        engine="staged-vision",
        grid_half=1,
        stack_frames=1,
        profile="default",
    )
    answer = result["answer"]
    assert answer is not None
    assert answer["value"] > 0
    assert "x" not in answer and "y" not in answer
    assert result["dry_run"] is True
    estimate = result["estimate"]
    assert estimate["estimator"] == "vision_measure"
    assert estimate["frame"] == "fine_zoom_00.png"
    assert estimate["edge_u0"] >= 32.0
    assert estimate["clipped"] is False
    span = estimate["edge_u1"] - estimate["edge_u0"]
    assert abs(answer["value"] - span * estimate["pixel_m"]) < 1e-12
    assert abs(estimate["tolerance_px"] - 0.03 * span) < 1e-9
    assert abs(answer["value"] - 2.0 * 40.0 * estimate["pixel_m"]) > 1e-9
    assert all(s["name"] not in ("burn_snr", "mid_refine") for s in result["stages"])
    mags = {
        s["name"]: s["notes"]["mag"]
        for s in result["stages"]
        if s["name"] in ("coarse", "mid", "fine")
    }
    assert mags["coarse"] < mags["mid"]
    if "fine" in mags:
        assert mags["mid"] < mags["fine"]
    wide = float(estimate["frame_width_px"])
    assert 0.40 <= span / wide <= 0.60


def test_etched_dry_run_proposes_a_centre(tmp_path: Path):
    result = run_trial(
        task_id="try-hunt-patch-etched",
        specimen="metalens",
        twin_seed=8,
        master_rng=np.random.default_rng(8),
        budget=PRACTICE_BUDGET,
        max_proposals=1,
        trial_dir=tmp_path / "etched",
        dry_run=True,
        quiet=True,
        engine="staged-vision",
        grid_half=1,
        stack_frames=1,
        profile="default",
    )
    answer = result["answer"]
    assert answer is not None
    assert "x" in answer and "y" in answer
    assert "value" not in answer


def test_gate_refuses_answer_on_blank_view(tmp_path: Path):
    """Vision names a spot with nothing there: no structure at the answer pose."""
    session = FakeSEMSession(task="try-hunt-particle-find", particle_xy=(3.0e-4, 3.0e-4))
    log = TraceLogger(tmp_path / "blank.jsonl", also_stdout=False)
    result = run_staged_hunt(
        session,
        config=StagedHuntConfig(
            task_id="try-hunt-particle-find",
            budget=PRACTICE_BUDGET,
            grid_half=1,
            stack_frames=2,
        ),
        vision=mock_planted_vision((12e-6, -35e-6)),
        logger=log,
        submit=True,
    )
    session.close()
    assert result["answer"] is not None
    assert result["submitted"] is False
    assert session.last_submit is None
    assert result["sharp"]["answer_resolved"] is False
    assert result["sharp"]["gate_ok"] is False
    assert any("no resolved structure" in r for r in result["sharp"]["gate_reasons"])


class _DefocusFakeSEM(FakeSEMSession):
    """FakeSEM whose frames blur with ``|focus - best_focus|``."""

    best_focus = 0.0111

    def acquire(self):
        image, readouts = super().acquire()
        width = 1 + 2 * int(abs(float(self._controls["focus"]) - self.best_focus) / 25e-6)
        if width > 1:
            kernel = np.ones(width) / width
            blurred = np.apply_along_axis(
                lambda r: np.convolve(r, kernel, mode="same"), 1, image.astype(np.float64)
            )
            image = np.clip(blurred, 0, 65535).astype(np.uint16)
        return image, readouts


def test_deep_hunt_parks_in_focus_before_answer(tmp_path: Path):
    from sem_hunt.budget_governor import make_governor
    from sem_hunt.staged_hunt import deep_hunt_config

    plant = (12e-6, -35e-6)
    session = _DefocusFakeSEM(task="try-hunt-particle-find", particle_xy=plant)
    # Sample surface 100 um above the stage reference; start 600 um defocused.
    session.set(focus=0.0118, wd=0.0112)
    session.set(stageX=plant[0], stageY=plant[1])
    log = TraceLogger(tmp_path / "defocus.jsonl", also_stdout=False)
    result = run_staged_hunt(
        session,
        config=deep_hunt_config(
            task_id="try-hunt-particle-find",
            coarse_coverage=False,
            grid_half=1,
            refine_stack_frames=2,
            burn_to_target=False,
            dual_detector_confirm=False,
            require_strong_consensus=False,
            governor=make_governor(use_phase2_prior=False),
        ),
        vision=mock_planted_vision(plant),
        logger=log,
        submit=False,
    )
    focus = float(session.get_controls()["focus"])
    session.close()
    assert result["answer"] is not None
    assert abs(focus - _DefocusFakeSEM.best_focus) < 60e-6
    assert result["sharp"]["answer_resolved"] is True
    assert result["sharp"]["focus_at_peak"] is True
    assert result["sharp"]["gate_ok"] is True


def test_contrast_quality_rejects_a_washed_frame():
    clean = np.full((64, 96), 8000, dtype=np.uint16)
    clean[:, 24:72] = 40000
    washed = np.full((64, 96), 42000, dtype=np.uint16)
    washed[:, 24:72] = 52000
    washed[::8, :] = 62000
    clipped = clean.copy()
    clipped[:, 24:72] = 65535
    assert _contrast_quality(clean) > 0.0
    assert _contrast_quality(washed) < 0.0
    assert _contrast_quality(clipped) < 0.0
