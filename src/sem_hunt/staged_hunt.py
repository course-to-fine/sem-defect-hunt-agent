"""Vision-led staged locate hunt for sandbox adversity rehearsal.

Stages: recover → coarse grid (stack + Claude) → slew → refine → propose.
Never submits. Never starts a challenge. Autos stay off.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

import numpy as np

from sem_hunt.budget import PRACTICE_BUDGET, Budget, assert_within
from sem_hunt.geometry import assert_untilted_for_geometry, hit_to_stage, pose_is_untilted
from sem_hunt.imaging import acquire_stack, save_png16
from sem_hunt.recovery import recover_pose
from sem_hunt.trace import TraceLogger
from sem_hunt.vision_detect import (
    VisionHit,
    add_usage,
    parse_vision_json,
    prepare_gray_for_vision,
    rgb8_to_png_b64,
    scale_hits_to_full,
)
from sem_hunt.vision_prompts import (
    LOCATE_PROMPT_VERSION,
    LocatePromptSpec,
    build_locate_prompts,
)

DEFAULT_COARSE_MAG = 600.0
DEFAULT_REFINE_MAG = 2500.0
DEFAULT_STACK_FRAMES = 2
DEFAULT_GRID_HALF = 1  # 3×3
DEFAULT_MODEL = "claude-sonnet-5-5"


class _HuntSession(Protocol):
    @property
    def actions_used(self) -> int: ...

    @property
    def time_s_used(self) -> float: ...

    def set(self, **controls: Any) -> None: ...

    def act(self, name: str) -> None: ...

    def acquire(self) -> tuple[np.ndarray, Mapping[str, float]]: ...

    def get_controls(self) -> Mapping[str, Any]: ...

    def close(self) -> None: ...


VisionFn = Callable[
    [np.ndarray, LocatePromptSpec, Mapping[str, Any]],
    tuple[list[VisionHit], dict[str, int], str],
]
"""(gray, prompt_spec, readouts) → (hits_full_res, usage, raw_text)."""


@dataclass
class StagedHuntConfig:
    task_id: str = "try-hunt-gap-particle"
    budget: Budget = PRACTICE_BUDGET
    coarse_mag: float = DEFAULT_COARSE_MAG
    refine_mag: float = DEFAULT_REFINE_MAG
    stack_frames: int = DEFAULT_STACK_FRAMES
    grid_half: int = DEFAULT_GRID_HALF
    detector: str = "etd"
    hv: float = 15000.0
    dwell_s: float = 1.0e-6
    model: str = DEFAULT_MODEL
    beam_shift_reset: bool = True
    briefing: str = ""
    out_dir: Path | None = None


@dataclass
class StageMeter:
    name: str
    actions_start: int
    time_start: float
    actions_end: int = 0
    time_end: float = 0.0
    notes: dict[str, Any] = field(default_factory=dict)

    def close(self, session: _HuntSession) -> None:
        self.actions_end = session.actions_used
        self.time_end = session.time_s_used

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "actions": self.actions_end - self.actions_start,
            "instrument_s": self.time_end - self.time_start,
            "actions_start": self.actions_start,
            "actions_end": self.actions_end,
            "time_start": self.time_start,
            "time_end": self.time_end,
            "notes": dict(self.notes),
        }


def _start_meter(session: _HuntSession, name: str) -> StageMeter:
    return StageMeter(
        name=name,
        actions_start=session.actions_used,
        time_start=session.time_s_used,
    )


def plan_coarse_grid(
    *,
    centre_x: float,
    centre_y: float,
    hfw: float,
    grid_half: int,
    step_hfw: float = 0.75,
) -> list[tuple[float, float]]:
    """Stage centres for a square grid around ``centre``."""
    half = max(0, int(grid_half))
    step = float(hfw) * float(step_hfw)
    pts: list[tuple[float, float]] = []
    for iy in range(-half, half + 1):
        for ix in range(-half, half + 1):
            pts.append((centre_x + ix * step, centre_y + iy * step))
    return pts


def mock_planted_vision(
    truth_xy: tuple[float, float],
) -> VisionFn:
    """Dry-run vision: project planted stage into FOV with twin geometry."""

    def _fn(
        gray: np.ndarray,
        spec: LocatePromptSpec,
        readouts: Mapping[str, Any],
    ) -> tuple[list[VisionHit], dict[str, int], str]:
        h, w = int(gray.shape[0]), int(gray.shape[1])
        pixel = float(readouts.get("pixel") or spec.pixel_m or 1e-7)
        sx = float(readouts.get("stageX", spec.stage_x_m or 0.0))
        sy = float(readouts.get("stageY", spec.stage_y_m or 0.0))
        tx, ty = truth_xy
        # Twin inverse: u = uc - (x - x0)/pixel
        uc, vc = w / 2.0, h / 2.0
        u = uc - (tx - sx) / pixel
        v = vc - (ty - sy) / pixel
        if u < 0 or u >= w or v < 0 or v >= h:
            raw = json.dumps({"detections": []})
            return [], {"input_tokens": 0, "output_tokens": 0}, raw
        hit = VisionHit(
            u=float(u),
            v=float(v),
            radius_px=8.0,
            label="planted",
            confidence=0.99,
            note="mock_planted_vision",
        )
        raw = json.dumps({"detections": [hit.as_dict()]})
        return [hit], {"input_tokens": 0, "output_tokens": 0}, raw

    return _fn


def live_claude_vision(*, model: str = DEFAULT_MODEL, api_key: str | None = None) -> VisionFn:
    """Claude Messages vision backend (requires vision group + API key)."""

    from sem_hunt.vision_detect import call_anthropic_vision

    def _fn(
        gray: np.ndarray,
        spec: LocatePromptSpec,
        readouts: Mapping[str, Any],
    ) -> tuple[list[VisionHit], dict[str, int], str]:
        del readouts  # geometry already in spec
        rgb, meta = prepare_gray_for_vision(gray)
        spec_view = LocatePromptSpec(
            task_id=spec.task_id,
            cue_variant=spec.cue_variant,
            briefing=spec.briefing,
            width_px=int(meta["view_width"]),
            height_px=int(meta["view_height"]),
            detectors=spec.detectors,
            mag=spec.mag,
            hfw_m=spec.hfw_m,
            pixel_m=spec.pixel_m,
            stage_x_m=spec.stage_x_m,
            stage_y_m=spec.stage_y_m,
            extra_notes=spec.extra_notes,
        )
        bundle = build_locate_prompts(spec_view)
        b64 = rgb8_to_png_b64(rgb)
        text, usage = call_anthropic_vision(
            system=bundle.system,
            user=bundle.user,
            image_b64=b64,
            model=model,
            api_key=api_key,
        )
        hits_view = parse_vision_json(text)
        hits = scale_hits_to_full(
            hits_view,
            scale_u=float(meta["scale_u"]),
            scale_v=float(meta["scale_v"]),
        )
        return hits, usage, text

    return _fn


def run_staged_hunt(
    session: _HuntSession,
    *,
    config: StagedHuntConfig | None = None,
    vision: VisionFn | None = None,
    logger: TraceLogger | None = None,
    schema: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute recover → coarse → slew → refine → propose (no submit)."""
    cfg = config or StagedHuntConfig()
    log = logger or TraceLogger(also_stdout=False)
    if vision is None:
        raise ValueError("vision backend required (live_claude_vision or mock_planted_vision)")

    budget = cfg.budget
    stages: list[StageMeter] = []
    usage_total: dict[str, int] = {}
    conversions: list[dict[str, Any]] = []
    out_dir = Path(cfg.out_dir) if cfg.out_dir else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    def _within() -> None:
        assert_within(
            session.actions_used,
            session.time_s_used,
            budget,
            reserve_submit=0,
        )

    # --- Stage 1: recover ---
    m = _start_meter(session, "recover")
    _within()
    recovery = recover_pose(
        session, beam_shift_reset=cfg.beam_shift_reset, schema=schema
    )
    m.notes = recovery.as_dict()
    m.close(session)
    stages.append(m)
    log.event("recover", recovery.as_dict(), actions_used=session.actions_used, time_s_used=session.time_s_used)
    if not recovery.untilted:
        controls = dict(session.get_controls())
        if not pose_is_untilted(controls):
            return _result(
                ok=False,
                error="recovery left FOV tilted; refusing vision→stage",
                stages=stages,
                usage=usage_total,
                conversions=conversions,
                session=session,
                config=cfg,
            )

    # --- Stage 2: coarse ---
    m = _start_meter(session, "coarse")
    controls0 = dict(session.get_controls())
    cx0 = float(controls0.get("stageX", 0.0) or 0.0)
    cy0 = float(controls0.get("stageY", 0.0) or 0.0)
    # Beam for coarse survey (one batched set).
    _within()
    session.set(
        mag=float(cfg.coarse_mag),
        detector=cfg.detector,
        hv=float(cfg.hv),
        dwell=float(cfg.dwell_s),
        stageX=cx0,
        stageY=cy0,
    )
    # Probe HFW at centre for grid spacing.
    img0, ro0 = session.acquire()
    hfw0 = float(ro0.get("hfw") or (0.127 / cfg.coarse_mag))
    grid = plan_coarse_grid(
        centre_x=cx0, centre_y=cy0, hfw=hfw0, grid_half=cfg.grid_half
    )
    best: dict[str, Any] | None = None
    coarse_hits: list[dict[str, Any]] = []

    for i, (gx, gy) in enumerate(grid):
        try:
            _within()
        except RuntimeError as exc:
            m.notes["soft_stop"] = str(exc)
            break
        session.set(
            stageX=float(gx),
            stageY=float(gy),
            mag=float(cfg.coarse_mag),
            detector=cfg.detector,
        )
        stack = acquire_stack(session, cfg.stack_frames, method="median")
        gray = stack.combined
        ro = dict(stack.readouts)
        if out_dir is not None:
            save_png16(out_dir / f"coarse_{i:02d}.png", gray)

        assert_untilted_for_geometry(session.get_controls())
        h, w = int(gray.shape[0]), int(gray.shape[1])
        pixel = float(ro.get("pixel") or (float(ro.get("hfw", hfw0)) / w))
        spec = LocatePromptSpec(
            task_id=cfg.task_id,
            briefing=cfg.briefing,
            width_px=w,
            height_px=h,
            detectors=(cfg.detector,),
            mag=float(cfg.coarse_mag),
            hfw_m=float(ro.get("hfw", hfw0)),
            pixel_m=pixel,
            stage_x_m=float(ro.get("stageX", gx)),
            stage_y_m=float(ro.get("stageY", gy)),
        )
        hits, usage, raw = vision(gray, spec, ro)
        usage_total = add_usage(usage_total, usage)
        log.event(
            "vision_coarse",
            {
                "cell": i,
                "stage": [gx, gy],
                "n_hits": len(hits),
                "usage": usage,
                "prompt_version": LOCATE_PROMPT_VERSION,
            },
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        if out_dir is not None:
            (out_dir / f"coarse_{i:02d}_raw.json").write_text(
                json.dumps({"raw": raw, "usage": usage, "hits": [h.as_dict() for h in hits]}, indent=2)
                + "\n",
                encoding="utf-8",
            )
        for hit in hits:
            conv = hit_to_stage(
                hit.u,
                hit.v,
                stage_x=float(ro.get("stageX", gx)),
                stage_y=float(ro.get("stageY", gy)),
                pixel=pixel,
                width=w,
                height=h,
                pose=session.get_controls(),
            )
            conv["confidence"] = hit.confidence
            conv["label"] = hit.label
            conv["radius_px"] = hit.radius_px
            conv["prompt_version"] = LOCATE_PROMPT_VERSION
            conv["cell"] = i
            conversions.append(conv)
            coarse_hits.append(conv)
            if best is None or float(hit.confidence) > float(best.get("confidence", 0)):
                best = conv

    m.notes = {"grid_n": len(grid), "n_hits": len(coarse_hits)}
    m.close(session)
    stages.append(m)

    if best is None:
        return _result(
            ok=False,
            error="no vision hits on coarse grid",
            stages=stages,
            usage=usage_total,
            conversions=conversions,
            session=session,
            config=cfg,
            proposed=None,
        )

    # --- Stage 3: slew ---
    m = _start_meter(session, "slew")
    _within()
    session.set(stageX=float(best["stage_x"]), stageY=float(best["stage_y"]))
    m.notes = {"target": {"x": best["stage_x"], "y": best["stage_y"]}}
    m.close(session)
    stages.append(m)
    log.event(
        "slew",
        m.notes,
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )

    # --- Stage 4: refine ---
    m = _start_meter(session, "refine")
    proposed: dict[str, float] | None = None
    try:
        _within()
        session.set(
            mag=float(cfg.refine_mag),
            detector=cfg.detector,
            hv=float(cfg.hv),
            dwell=float(cfg.dwell_s),
        )
        stack = acquire_stack(session, cfg.stack_frames, method="median")
        gray = stack.combined
        ro = dict(stack.readouts)
        if out_dir is not None:
            save_png16(out_dir / "refine.png", gray)
        assert_untilted_for_geometry(session.get_controls())
        h, w = int(gray.shape[0]), int(gray.shape[1])
        pixel = float(ro.get("pixel") or (float(ro.get("hfw", 0.127 / cfg.refine_mag)) / w))
        spec = LocatePromptSpec(
            task_id=cfg.task_id,
            briefing=cfg.briefing,
            width_px=w,
            height_px=h,
            detectors=(cfg.detector,),
            mag=float(cfg.refine_mag),
            hfw_m=float(ro.get("hfw") or (0.127 / cfg.refine_mag)),
            pixel_m=pixel,
            stage_x_m=float(ro.get("stageX", best["stage_x"])),
            stage_y_m=float(ro.get("stageY", best["stage_y"])),
        )
        hits, usage, raw = vision(gray, spec, ro)
        usage_total = add_usage(usage_total, usage)
        log.event(
            "vision_refine",
            {
                "n_hits": len(hits),
                "usage": usage,
                "prompt_version": LOCATE_PROMPT_VERSION,
            },
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        if out_dir is not None:
            (out_dir / "refine_raw.json").write_text(
                json.dumps({"raw": raw, "usage": usage, "hits": [h.as_dict() for h in hits]}, indent=2)
                + "\n",
                encoding="utf-8",
            )
        refine_best: dict[str, Any] | None = None
        for hit in hits:
            conv = hit_to_stage(
                hit.u,
                hit.v,
                stage_x=float(ro.get("stageX", best["stage_x"])),
                stage_y=float(ro.get("stageY", best["stage_y"])),
                pixel=pixel,
                width=w,
                height=h,
                pose=session.get_controls(),
            )
            conv["confidence"] = hit.confidence
            conv["label"] = hit.label
            conv["radius_px"] = hit.radius_px
            conv["prompt_version"] = LOCATE_PROMPT_VERSION
            conv["phase"] = "refine"
            conversions.append(conv)
            if refine_best is None or hit.confidence > float(refine_best.get("confidence", 0)):
                refine_best = conv
        if refine_best is not None:
            _within()
            session.set(
                stageX=float(refine_best["stage_x"]),
                stageY=float(refine_best["stage_y"]),
            )
            proposed = {
                "x": float(refine_best["stage_x"]),
                "y": float(refine_best["stage_y"]),
            }
            m.notes["refine_hit"] = refine_best
        else:
            # Fall back to coarse centre.
            proposed = {"x": float(best["stage_x"]), "y": float(best["stage_y"])}
            m.notes["fallback"] = "coarse_best"
    except RuntimeError as exc:
        m.notes["soft_stop"] = str(exc)
        if proposed is None:
            proposed = {"x": float(best["stage_x"]), "y": float(best["stage_y"])}
    m.close(session)
    stages.append(m)

    # --- Stage 5: propose ---
    m = _start_meter(session, "propose")
    log.event(
        "proposed_answer",
        {"answer": proposed, "prompt_version": LOCATE_PROMPT_VERSION},
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )
    m.notes = {"answer": proposed}
    m.close(session)
    stages.append(m)

    return _result(
        ok=True,
        error=None,
        stages=stages,
        usage=usage_total,
        conversions=conversions,
        session=session,
        config=cfg,
        proposed=proposed,
        recovery=recovery.as_dict(),
    )


def _result(
    *,
    ok: bool,
    error: str | None,
    stages: Sequence[StageMeter],
    usage: Mapping[str, int],
    conversions: Sequence[Mapping[str, Any]],
    session: _HuntSession,
    config: StagedHuntConfig,
    proposed: Mapping[str, float] | None = None,
    recovery: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    stage_dicts = [s.as_dict() for s in stages]
    return {
        "ok": ok,
        "proposed": True if proposed else False,
        "answer": dict(proposed) if proposed else None,
        "error": error,
        "engine": "staged-vision",
        "task_id": config.task_id,
        "prompt_version": LOCATE_PROMPT_VERSION,
        "actions_used": session.actions_used,
        "instrument_s_used": session.time_s_used,
        "stages": stage_dicts,
        "vision_usage": dict(usage),
        "conversions": [dict(c) for c in conversions],
        "recovery": dict(recovery) if recovery else None,
        "budget": {
            "time_s": config.budget.time_s,
            "actions": config.budget.actions,
            "attempts": config.budget.attempts,
        },
    }
