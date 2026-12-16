"""Vision-led staged locate hunt.

Stages: recover → coarse grid (stack + Claude) → slew → refine → propose
(or submit when ``submit=True``). Sandbox adversity keeps ``submit=False``.
Practice live path may submit. Never starts a challenge itself. Autos stay off.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

import numpy as np

from sem_hunt.budget import PRACTICE_BUDGET, Budget, assert_within
from sem_hunt.budget_governor import BudgetGovernor, make_governor
from sem_hunt.geometry import (
    StageLimits,
    assert_untilted_for_geometry,
    hit_to_stage,
    pose_is_untilted,
    stage_limits_from_schema,
    stage_xy_from_readouts,
)
from sem_hunt.imaging import acquire_stack, save_png16
from sem_hunt.manual_focus import (
    FocusSweepResult,
    ManualFocusConfig,
    ManualFocusSweep,
    cross_gradient_energy,
    is_significant,
)
from sem_hunt.recovery import recover_pose
from sem_hunt.task_profile import (
    KeepRule,
    profile_for,
    side_length_m,
)
from sem_hunt.tasks import AnswerKind, get_task
from sem_hunt.trace import TraceLogger
from sem_hunt.vision_filter import (
    cluster_consensus,
    filter_identity_hits,
    hit_rank_physical,
    is_singleton_large,
    is_unique_largest,
)
from sem_hunt.vision_detect import (
    VisionHit,
    add_usage,
    parse_vision_json,
    prepare_gray_for_vision,
    rgb8_to_png_b64,
    scale_hits_to_full,
)
from sem_hunt.vision_judge import (
    DEFAULT_JUDGE_MODEL,
    apply_judge_filter,
    judge_hits,
)
from sem_hunt.vision_prompts import (
    LOCATE_PROMPT_VERSION,
    LocatePromptSpec,
    build_locate_prompts,
    build_vision_retry_notes,
    cue_for_task,
)

DEFAULT_COARSE_MAG = 600.0
DEFAULT_REFINE_MAG = 2500.0
DEFAULT_MID_MAG = 1000.0
DEFAULT_STACK_FRAMES = 2
DEFAULT_GRID_HALF = 1  # 3×3
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_MIN_RADIUS_PX = 8.0
# Focus touch-up after a sweep has resolved a peak: 50 um steps over +-200 um.
TOUCH_UP_ABS_M = 200.0e-6
TOUCH_UP_STEPS = 9


class _HuntSession(Protocol):
    @property
    def actions_used(self) -> int: ...

    @property
    def time_s_used(self) -> float: ...

    def set(self, **controls: Any) -> None: ...

    def act(self, name: str) -> None: ...

    def acquire(self) -> tuple[np.ndarray, Mapping[str, float]]: ...

    def get_controls(self) -> Mapping[str, Any]: ...

    def submit(self, **answer: float) -> Mapping[str, Any]: ...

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
    profile: str = "default"  # or "deep"
    coarse_mag: float = DEFAULT_COARSE_MAG
    mid_mag: float = DEFAULT_MID_MAG
    refine_mag: float = DEFAULT_REFINE_MAG
    stack_frames: int = DEFAULT_STACK_FRAMES
    refine_stack_frames: int = DEFAULT_STACK_FRAMES
    grid_half: int = DEFAULT_GRID_HALF
    detector: str = "etd"
    hv: float = 15000.0
    dwell_s: float = 1.0e-6
    refine_dwell_s: float = 5.0e-6
    model: str = DEFAULT_MODEL
    beam_shift_reset: bool = True
    briefing: str = ""
    out_dir: Path | None = None
    manual_focus: bool = False
    prefer_largest: bool = False
    min_radius_px: float = DEFAULT_MIN_RADIUS_PX
    max_radius_px: float = 0.0  # 0 = no max; deep uses a cap to drop FOV-wide FPs
    min_confidence: float = 0.35
    min_extent_px: float = 15.0  # twin accept: ≥15 px across at submit
    burn_to_target: bool = False
    governor: BudgetGovernor | None = None
    reject_geometry: bool = False
    require_mid_hit: bool = False
    require_refine_hit: bool = False
    require_strong_consensus: bool = False
    allow_singleton_large: bool = True
    singleton_size_ratio: float = 1.5
    # Slew-alone floor. Kept above the coarse keep-filter so a low-confidence
    # singleton cannot slew (a12 conf 0.3) while noisy tiles can still cluster.
    singleton_min_confidence: float = 0.45
    consensus_um: float = 5.0
    dual_detector_confirm: bool = False
    # Abort mid when FOV is blank — vision otherwise hallucinates beads (seed100).
    mid_min_std: float = 5.0
    # Text-only Haiku judge on mid/refine top-N (when reject_geometry / deep).
    judge_top_n: int = 3
    judge_model: str = DEFAULT_JUDGE_MODEL
    judge_enabled: bool | None = None  # None → follow reject_geometry
    # Same-frame Claude re-ask when identity filter empties a non-empty raw list.
    vision_retry_max: int = 0
    # Tile the whole reachable stage range at ``coarse_mag`` (needs the schema
    # stage limits). False: ``grid_half`` cells around the start position.
    coarse_coverage: bool = False
    # Fraction of a view shared with its neighbour (and hung past the range edge).
    coarse_overlap: float = 0.10
    # A slew counts as reached when the stage reads back within this distance.
    slew_tol_m: float = 0.5e-6
    # Focus step to either side of the parked value when confirming the answer.
    focus_check_m: float = 100.0e-6
    # Filled by ``config_for_task``. Defaults match the particle-find deep profile.
    keep_rule: str = KeepRule.COMPACT_PARTICLE.value
    allow_classes: tuple[str, ...] = ("particle",)
    require_compact: bool = True


def deep_hunt_config(**overrides: Any) -> StagedHuntConfig:
    """Budgeted sharp-locate profile (~80–90% practice envelope)."""
    base = dict(
        profile="deep",
        # Stage travel is ±0.6 mm, so 3×3 views at 200× (HFW 0.635 mm) cover all
        # of it with overlap, wherever the run starts. A ~10 µm particle is then
        # ~16 px across instead of ~8 px at 100× (a13b missed it at conf 0.2).
        coarse_mag=200.0,
        coarse_coverage=True,
        # Wider mid FOV than 1000× so a slightly-wrong slew still sees structure.
        mid_mag=400.0,
        # 2000× refine often lands on pure-white FOVs after mid slew (seed90
        # trial-001: mid std 14, refine std 0). 1000× keeps ~2× HFW while a
        # ~3 µm bead is still ≥15 px for the twin size gate.
        refine_mag=1000.0,
        grid_half=2,
        stack_frames=2,
        refine_stack_frames=6,
        dwell_s=0.5e-6,
        refine_dwell_s=5.0e-6,
        manual_focus=True,
        prefer_largest=True,
        burn_to_target=True,
        # Coarse at mag 100: a ~5 µm bead is only ~4 px (a9). Keep px floor low;
        # singleton_large still requires ≥8 px so a8-style dust cannot slew alone.
        min_radius_px=4.0,
        max_radius_px=80.0,
        # Noisy/defocused coarse often reports the large particle at 0.25–0.30.
        min_confidence=0.25,
        min_extent_px=15.0,
        reject_geometry=True,
        require_mid_hit=True,
        require_refine_hit=True,
        require_strong_consensus=True,
        # Overlapping views can re-detect one particle and agree within
        # consensus_um. A lone hit still slews when large and confident enough;
        # mid corroboration follows. Ratio 1.0 = no uniqueness veto.
        allow_singleton_large=True,
        singleton_size_ratio=1.0,
        singleton_min_confidence=0.45,
        consensus_um=25.0,
        dual_detector_confirm=True,
        # One same-frame identity re-ask before slew / mid_miss (API cost only).
        vision_retry_max=1,
        governor=make_governor(use_phase2_prior=True),
    )
    base.update(overrides)
    return StagedHuntConfig(**base)


def _apply_task_profile(cfg: StagedHuntConfig, *, use_ladder: bool) -> None:
    """Overlay the task profile. Particle-find deep ladder matches ``deep_hunt_config``."""
    spec = profile_for(cfg.task_id)
    cfg.keep_rule = spec.keep_rule.value
    cfg.allow_classes = spec.allow_classes
    cfg.require_compact = spec.require_compact
    if not use_ladder:
        return
    cfg.coarse_mag = spec.coarse_mag
    cfg.mid_mag = spec.mid_mag
    cfg.refine_mag = spec.refine_mag
    cfg.prefer_largest = spec.prefer_largest
    cfg.reject_geometry = spec.reject_geometry
    cfg.dual_detector_confirm = spec.dual_detector
    cfg.max_radius_px = spec.max_radius_px


def config_for_task(
    task_id: str,
    *,
    profile: str = "default",
    **overrides: Any,
) -> StagedHuntConfig:
    """Shared loop config. Deep particle-find stays ``deep_hunt_config``.

    Other tasks do not inherit bead gates. Square tasks always take their mag
    ladder so a side measurement sees the whole square.
    """
    spec = profile_for(task_id)
    if profile == "deep":
        cfg = deep_hunt_config(task_id=task_id)
    else:
        cfg = StagedHuntConfig(
            task_id=task_id,
            budget=PRACTICE_BUDGET,
            beam_shift_reset=True,
        )
    square = spec.keep_rule is KeepRule.ANOMALOUS_SQUARE
    _apply_task_profile(cfg, use_ladder=(profile == "deep" or square))
    for key, value in overrides.items():
        if value is not None:
            setattr(cfg, key, value)
    return cfg


def _public_answer(
    proposed: Mapping[str, float] | None,
    cfg: StagedHuntConfig,
) -> dict[str, float] | None:
    """Locate sends x, y. A length measurement sends value only."""
    if not proposed:
        return None
    kind = get_task(cfg.task_id).kind
    if kind is AnswerKind.MEASURE and profile_for(cfg.task_id).measures_length():
        if "value" not in proposed:
            return None
        return {"value": float(proposed["value"])}
    if "x" not in proposed or "y" not in proposed:
        return None
    return {"x": float(proposed["x"]), "y": float(proposed["y"])}


def _pose_from_hit(hit: Mapping[str, Any], cfg: StagedHuntConfig) -> dict[str, float] | None:
    """Stage centre for the slew, plus a length when this task measures one."""
    if "stage_x" not in hit or "stage_y" not in hit:
        return None
    pose: dict[str, float] = {
        "x": float(hit["stage_x"]),
        "y": float(hit["stage_y"]),
    }
    spec = profile_for(cfg.task_id)
    if spec.measures_length():
        pixel = float(hit.get("pixel") or 0.0)
        radius = float(hit.get("radius_px") or 0.0)
        if pixel <= 0.0 or radius <= 0.0:
            return None
        pose["value"] = side_length_m(radius, pixel)
    return pose


def _hit_rank(conv: Mapping[str, Any], *, prefer_largest: bool) -> float:
    size, conf = hit_rank_physical(conv, prefer_largest=prefer_largest)
    # Single float for comparisons: size dominates when prefer_largest.
    if prefer_largest:
        return size * 1e12 + conf
    return conf * 1e6 + size * 1e12


def _extent_px(conv: Mapping[str, Any]) -> float:
    return 2.0 * float(conv.get("radius_px") or 0.0)


def _annotate_conv_from_hit(conv: dict[str, Any], hit: VisionHit) -> None:
    """Copy locate-v2 classification fields from a VisionHit onto a stage conv."""
    conv["confidence"] = hit.confidence
    conv["label"] = hit.label
    conv["note"] = hit.note
    conv["radius_px"] = hit.radius_px
    conv["object_class"] = hit.object_class
    conv["morphology"] = hit.morphology
    conv["on_geometry"] = hit.on_geometry
    conv["keep"] = hit.keep


def _judge_enabled(cfg: StagedHuntConfig) -> bool:
    if cfg.judge_enabled is not None:
        return bool(cfg.judge_enabled)
    return bool(cfg.reject_geometry)


def _apply_text_judge(
    hits: Sequence[Mapping[str, Any]],
    *,
    cfg: StagedHuntConfig,
    log: TraceLogger,
    session: _HuntSession,
    phase: str,
    out_dir: Path | None,
    usage_total: dict[str, int],
    vision: VisionFn | None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Judge top-N mid/refine survivors; skip for mock / judge disabled."""
    if not _judge_enabled(cfg) or cfg.judge_top_n <= 0 or not hits:
        return [dict(h) for h in hits], usage_total
    # Dry-run mock path: no API spend.
    if vision is not None and getattr(vision, "is_mock_vision", False):
        return [dict(h) for h in hits], usage_total

    ranked = sorted(
        (dict(h) for h in hits),
        key=lambda h: hit_rank_physical(h, prefer_largest=cfg.prefer_largest),
        reverse=True,
    )
    top_n = ranked[: int(cfg.judge_top_n)]
    rest = ranked[int(cfg.judge_top_n) :]
    try:
        judged, meta = judge_hits(
            top_n,
            task_id=cfg.task_id,
            cue=cue_for_task(cfg.task_id),
            model=str(cfg.judge_model or DEFAULT_JUDGE_MODEL),
        )
    except RuntimeError as exc:
        # Missing API key / package: keep enum-filtered hits, log soft fail.
        log.event(
            "vision_judge",
            {"phase": phase, "error": str(exc), "skipped": True},
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        return [dict(h) for h in hits], usage_total

    usage_total = add_usage(usage_total, dict(meta.get("usage") or {}))
    kept = apply_judge_filter(judged)
    log.event(
        "vision_judge",
        {
            "phase": phase,
            "n_in": len(top_n),
            "n_keep": len(kept),
            "usage": meta.get("usage"),
            "decisions": meta.get("decisions"),
            "model": meta.get("model"),
        },
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )
    if out_dir is not None:
        (out_dir / f"{phase}_judge.json").write_text(
            json.dumps(
                {
                    "phase": phase,
                    "raw": meta.get("raw"),
                    "usage": meta.get("usage"),
                    "decisions": meta.get("decisions"),
                    "hits_in": top_n,
                    "hits_out": kept,
                },
                indent=2,
                default=str,
            )
            + "\n",
            encoding="utf-8",
        )
    return kept + rest, usage_total


def _apply_hit_filters(
    hits: Sequence[Mapping[str, Any]],
    *,
    cfg: StagedHuntConfig,
    pixel: float | None = None,
    apply_max_radius: bool = False,
) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    for h in hits:
        d = dict(h)
        if pixel is not None and d.get("pixel") is None:
            d["pixel"] = float(pixel)
        enriched.append(d)
    if cfg.reject_geometry:
        enriched = filter_identity_hits(
            enriched,
            task_id=cfg.task_id,
            reject_geometry=True,
            allowlist=frozenset(cfg.allow_classes),
            require_compact=cfg.require_compact,
        )
    if cfg.min_confidence > 0:
        kept: list[dict[str, Any]] = []
        for d in enriched:
            if float(d.get("confidence") or 0.0) < float(cfg.min_confidence):
                d = dict(d)
                d["filtered"] = "confidence"
                continue
            kept.append(d)
        enriched = kept
    if cfg.min_radius_px > 0:
        kept_r: list[dict[str, Any]] = []
        for d in enriched:
            if float(d.get("radius_px") or 0.0) < float(cfg.min_radius_px):
                d = dict(d)
                d["filtered"] = "radius"
                continue
            kept_r.append(d)
        enriched = kept_r
    # Max radius is a coarse FOV-wide FP guard only — mid/refine legitimately grow.
    if apply_max_radius and cfg.max_radius_px > 0:
        kept_m: list[dict[str, Any]] = []
        for d in enriched:
            if float(d.get("radius_px") or 0.0) > float(cfg.max_radius_px):
                d = dict(d)
                d["filtered"] = "radius_max"
                continue
            kept_m.append(d)
        enriched = kept_m
    return enriched


def _hits_to_stage_convs(
    hits: Sequence[VisionHit],
    *,
    stage_x: float,
    stage_y: float,
    pixel: float,
    width: int,
    height: int,
    pose: Mapping[str, Any],
    extra: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Convert vision hits to stage-annotated conversion dicts."""
    out: list[dict[str, Any]] = []
    for hit in hits:
        conv = hit_to_stage(
            hit.u,
            hit.v,
            stage_x=stage_x,
            stage_y=stage_y,
            pixel=pixel,
            width=width,
            height=height,
            pose=pose,
        )
        _annotate_conv_from_hit(conv, hit)
        conv["u"] = hit.u
        conv["v"] = hit.v
        conv["pixel"] = pixel
        if extra:
            conv.update(dict(extra))
        out.append(conv)
    return out


def _locate_filtered_with_retry(
    *,
    gray: np.ndarray,
    spec: LocatePromptSpec,
    readouts: Mapping[str, Any],
    vision: VisionFn,
    cfg: StagedHuntConfig,
    log: TraceLogger,
    session: _HuntSession,
    phase: str,
    stage_x: float,
    stage_y: float,
    pixel: float,
    width: int,
    height: int,
    pose: Mapping[str, Any],
    apply_max_radius: bool = False,
    conv_extra: Mapping[str, Any] | None = None,
    out_path: Path | None = None,
    usage_total: dict[str, int],
    event_extra: Mapping[str, Any] | None = None,
    limits: StageLimits | None = None,
) -> tuple[
    list[VisionHit],
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, int],
    str,
    dict[str, Any],
]:
    """Vision → stage convert → identity filter; one same-frame retry if emptied.

    Returns ``(hits, filtered, raw_convs, usage_total, raw, meta)``.

    ``stage_x`` / ``stage_y`` must be the position the stage actually reports.
    With ``limits``, hits whose stage position is outside the reachable range
    are dropped: they cannot be centred, so they cannot be the answer.

    Retry triggers only when the first pass produced raw hits but filters kept
    none, and ``cfg.vision_retry_max >= 1``. Re-asks on the same PNG with critique
    notes — no instrument actions.
    """
    retries_used = 0
    critique = ""
    work_spec = spec
    hits: list[VisionHit] = []
    usage: dict[str, int] = {}
    raw = ""
    raw_convs: list[dict[str, Any]] = []
    filtered: list[dict[str, Any]] = []

    max_passes = 1 + max(0, int(cfg.vision_retry_max))
    for attempt in range(max_passes):
        hits, usage, raw = vision(gray, work_spec, readouts)
        usage_total = add_usage(usage_total, usage)
        raw_convs = _hits_to_stage_convs(
            hits,
            stage_x=stage_x,
            stage_y=stage_y,
            pixel=pixel,
            width=width,
            height=height,
            pose=pose,
            extra=conv_extra,
        )
        filtered = _apply_hit_filters(
            raw_convs, cfg=cfg, pixel=pixel, apply_max_radius=apply_max_radius
        )
        n_out_of_range = 0
        if limits is not None:
            reachable = [
                c
                for c in filtered
                if limits.contains(
                    float(c["stage_x"]), float(c["stage_y"]), tol_m=cfg.slew_tol_m
                )
            ]
            n_out_of_range = len(filtered) - len(reachable)
            filtered = reachable
        event_name = phase if attempt == 0 else f"{phase}_retry"
        payload: dict[str, Any] = {
            "n_hits": len(hits),
            "n_kept": len(filtered),
            "usage": usage,
            "prompt_version": LOCATE_PROMPT_VERSION,
            "attempt": attempt,
            "retries_used": retries_used,
        }
        if n_out_of_range:
            payload["n_out_of_range"] = n_out_of_range
        if event_extra:
            payload.update(dict(event_extra))
        if attempt > 0:
            payload["critique_chars"] = len(critique)
        log.event(
            event_name,
            payload,
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        if out_path is not None:
            suffix = "" if attempt == 0 else f"_retry{attempt}"
            path = out_path
            if attempt > 0:
                path = out_path.with_name(
                    f"{out_path.stem}{suffix}{out_path.suffix}"
                )
            path.write_text(
                json.dumps(
                    {
                        "raw": raw,
                        "usage": usage,
                        "hits": [h.as_dict() for h in hits],
                        "n_kept": len(filtered),
                        "attempt": attempt,
                        "critique": critique or None,
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        # Re-ask only for identity rejects, not for hits that are out of reach.
        if filtered or n_out_of_range or not hits or attempt + 1 >= max_passes:
            break
        # Same-frame identity re-ask (filter copies drop reason tags).
        kept_uv = {
            (round(float(c.get("u") or 0.0), 2), round(float(c.get("v") or 0.0), 2))
            for c in filtered
        }
        rejected: list[dict[str, Any]] = []
        for c in raw_convs:
            key = (
                round(float(c.get("u") or 0.0), 2),
                round(float(c.get("v") or 0.0), 2),
            )
            if key in kept_uv:
                continue
            d = dict(c)
            if d.get("keep") is False:
                d["filtered"] = "keep_false"
            elif str(d.get("object_class") or "").lower() in {
                "geometry",
                "elongated",
                "other",
            }:
                d["filtered"] = "object_class"
            elif str(d.get("morphology") or "").lower() == "elongated":
                d["filtered"] = "elongated"
            else:
                d["filtered"] = "filtered"
            rejected.append(d)
        if not rejected:
            rejected = [dict(c) for c in raw_convs]
        critique = build_vision_retry_notes(rejected, task_id=cfg.task_id)
        base_notes = (spec.extra_notes or "").strip()
        work_spec = LocatePromptSpec(
            task_id=spec.task_id,
            cue_variant=spec.cue_variant,
            briefing=spec.briefing,
            width_px=spec.width_px,
            height_px=spec.height_px,
            detectors=spec.detectors,
            mag=spec.mag,
            hfw_m=spec.hfw_m,
            pixel_m=spec.pixel_m,
            stage_x_m=spec.stage_x_m,
            stage_y_m=spec.stage_y_m,
            fusion=spec.fusion,
            extra_notes=(
                f"{base_notes}\n{critique}".strip() if base_notes else critique
            ),
        )
        retries_used += 1

    meta = {
        "retries_used": retries_used,
        "n_raw": len(hits),
        "n_kept": len(filtered),
        "critique": critique or None,
    }
    return hits, filtered, raw_convs, usage_total, raw, meta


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
    limits: StageLimits | None = None,
) -> list[tuple[float, float]]:
    """Stage centres for a square grid around ``centre``.

    With ``limits``, centres are clamped to the reachable range and cells that
    land on the same position are dropped: the twin clamps a stage request
    silently, so those cells would re-image one view.
    """
    half = max(0, int(grid_half))
    step = float(hfw) * float(step_hfw)
    pts: list[tuple[float, float]] = []
    seen: set[tuple[int, int]] = set()
    for iy in range(-half, half + 1):
        for ix in range(-half, half + 1):
            x, y = centre_x + ix * step, centre_y + iy * step
            if limits is not None:
                x, y = limits.clamp(x, y)
                key = (round(x * 1e9), round(y * 1e9))
                if key in seen:
                    continue
                seen.add(key)
            pts.append((x, y))
    return pts


def _axis_centres(lo: float, hi: float, fov: float, overlap: float) -> list[float]:
    """View centres along one axis so the views cover ``[lo, hi]``."""
    span = float(hi) - float(lo)
    mid = 0.5 * (float(lo) + float(hi))
    if span <= 0 or fov <= 0:
        return [mid]
    ov = min(max(float(overlap), 0.0), 0.5)
    n = max(1, math.ceil(span / (fov * (1.0 - ov)) - 1e-9))
    if n == 1:
        return [mid]
    # Outer views hang ov·fov/2 past the range edge, so an object on the edge
    # is not on a frame border; neighbours then share at least ov·fov.
    first = float(lo) + 0.5 * fov * (1.0 - ov)
    last = float(hi) - 0.5 * fov * (1.0 - ov)
    return [first + (last - first) * i / (n - 1) for i in range(n)]


def plan_coverage_grid(
    limits: StageLimits,
    *,
    hfw: float,
    vfw: float,
    overlap: float = 0.10,
) -> list[tuple[float, float]]:
    """Stage centres whose views tile the whole reachable stage range.

    Independent of where the stage starts. Row-major order.
    """
    xs = _axis_centres(limits.x_min, limits.x_max, float(hfw), overlap)
    ys = _axis_centres(limits.y_min, limits.y_max, float(vfw), overlap)
    return [limits.clamp(x, y) for y in ys for x in xs]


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
        object_class = "particle"
        morphology = "compact"
        radius_px = 8.0
        try:
            spec_prof = profile_for(spec.task_id)
        except KeyError:
            spec_prof = None
        if spec_prof is not None and spec_prof.allow_classes:
            object_class = spec_prof.allow_classes[0]
            if spec_prof.keep_rule is KeepRule.COMPACT_PARTICLE:
                morphology = "compact"
            else:
                morphology = "unknown"
            if spec_prof.keep_rule is KeepRule.ANOMALOUS_SQUARE:
                radius_px = 40.0
        hit = VisionHit(
            u=float(u),
            v=float(v),
            radius_px=radius_px,
            label="planted",
            confidence=0.99,
            note="mock_planted_vision",
            object_class=object_class,
            morphology=morphology,
            on_geometry=object_class == "geometry",
            keep=True,
        )
        raw = json.dumps({"detections": [hit.as_dict()]})
        return [hit], {"input_tokens": 0, "output_tokens": 0}, raw

    _fn.is_mock_vision = True  # type: ignore[attr-defined]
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
            fusion=spec.fusion,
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
    submit: bool = False,
) -> dict[str, Any]:
    """Execute recover → coarse → slew → refine → propose (or submit).

    When ``submit`` is False (sandbox rehearsal), only log ``proposed_answer``.
    When True, reserve one action and call ``session.submit(x=…, y=…)``.
    Deep profile adds manual focus, mid-mag pass, sharpness gate, and budget burn.
    """
    cfg = config or StagedHuntConfig()
    log = logger or TraceLogger(also_stdout=False)
    if vision is None:
        raise ValueError("vision backend required (live_claude_vision or mock_planted_vision)")

    budget = cfg.budget
    gov = cfg.governor
    reserve = 1 if submit else 0
    stages: list[StageMeter] = []
    usage_total: dict[str, int] = {}
    conversions: list[dict[str, Any]] = []
    focus_notes: dict[str, Any] = {}
    sharp_notes: dict[str, Any] = {}
    out_dir = Path(cfg.out_dir) if cfg.out_dir else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    def _total_a() -> int:
        return gov.total_actions(session.actions_used) if gov else session.actions_used

    def _total_t() -> float:
        return gov.total_time_s(session.time_s_used) if gov else session.time_s_used

    def _within() -> None:
        # Absolute practice envelope (prior+session when governor present).
        assert_within(
            _total_a() if gov else session.actions_used,
            _total_t() if gov else session.time_s_used,
            budget,
            reserve_submit=reserve,
        )
        if gov is not None and gov.past_hard(session.actions_used, session.time_s_used):
            raise RuntimeError(
                f"past hard budget band: actions={_total_a()} time={_total_t():.1f}s"
            )

    def _can_focus_step() -> bool:
        if gov is None:
            return True
        return gov.can_spend(
            session.actions_used,
            session.time_s_used,
            extra_actions=1,
            reserve_submit=reserve,
        ) and not gov.past_hard(session.actions_used, session.time_s_used)

    # Reachable stage range. Ask the session when the caller had no schema.
    limits = stage_limits_from_schema(schema)
    if limits is None:
        schema_fn = getattr(session, "schema", None)
        if callable(schema_fn):
            try:
                limits = stage_limits_from_schema(schema_fn())
            except Exception:  # noqa: BLE001 — limits stay unknown
                limits = None

    focus_found = False

    def _sweep(
        *, coarse_steps: int, fine_steps: int, do_stig: bool, dwell_s: float
    ) -> FocusSweepResult:
        """Run a focus sweep; the session is left parked on its result.

        Each step costs two frames, and challenge time is wall time. Once a
        sweep has resolved a sharpness peak, later ones only touch it up with
        a short ladder around the parked focus.
        """
        nonlocal focus_found
        if focus_found:
            config = ManualFocusConfig(
                coarse_steps=0,
                fine_steps=TOUCH_UP_STEPS,
                fine_abs=TOUCH_UP_ABS_M,
                do_stig=False,
                dwell_s=dwell_s,
            )
        else:
            config = ManualFocusConfig(
                coarse_steps=coarse_steps,
                fine_steps=fine_steps,
                do_stig=do_stig,
                dwell_s=dwell_s,
            )
        swept = ManualFocusSweep(
            config=config, logger=log, can_continue=_can_focus_step
        ).run(session)
        focus_found = focus_found or swept.peak_focus is not None
        return swept

    def _stage_now(readouts: Mapping[str, Any] | None = None) -> tuple[float, float]:
        """Position the stage reports. Never the position that was requested."""
        xy = stage_xy_from_readouts(readouts)
        if xy is None:
            xy = stage_xy_from_readouts(session.get_controls())
        if xy is None:
            raise RuntimeError("stage position missing from readouts and controls")
        return xy

    def _slew(x: float, y: float, *, phase: str) -> bool:
        """Move the stage and confirm it arrived. False when it was clamped."""
        session.set(stageX=float(x), stageY=float(y))
        ax, ay = _stage_now()
        reached = math.hypot(ax - float(x), ay - float(y)) <= float(cfg.slew_tol_m)
        if not reached:
            log.event(
                "stage_clamped",
                {
                    "phase": phase,
                    "target": {"x": float(x), "y": float(y)},
                    "actual": {"x": ax, "y": ay},
                },
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
        return reached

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
    cx0, cy0 = _stage_now()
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
    # Probe the field size at the coarse mag for grid spacing.
    img0, ro0 = session.acquire()
    hfw0 = float(ro0.get("hfw") or (0.127 / cfg.coarse_mag))
    h0, w0 = int(np.asarray(img0).shape[0]), int(np.asarray(img0).shape[1])
    vfw0 = hfw0 * h0 / w0
    if cfg.coarse_coverage and limits is not None:
        grid_mode = "coverage"
        grid = plan_coverage_grid(
            limits, hfw=hfw0, vfw=vfw0, overlap=float(cfg.coarse_overlap)
        )
    else:
        grid_mode = "centred"
        grid = plan_coarse_grid(
            centre_x=cx0,
            centre_y=cy0,
            hfw=hfw0,
            grid_half=cfg.grid_half,
            limits=limits,
        )
    log.event(
        "coarse_plan",
        {
            "mode": grid_mode,
            "n_cells": len(grid),
            "mag": float(cfg.coarse_mag),
            "hfw": hfw0,
            "vfw": vfw0,
            "stage_limits": limits.as_dict() if limits is not None else None,
        },
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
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
        # Where the frame was actually taken; the request may have been clamped.
        sx, sy = _stage_now(ro)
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
            stage_x_m=sx,
            stage_y_m=sy,
        )
        _hits, filtered, raw_convs, usage_total, _raw, _retry = (
            _locate_filtered_with_retry(
                gray=gray,
                spec=spec,
                readouts=ro,
                vision=vision,
                cfg=cfg,
                log=log,
                session=session,
                phase="vision_coarse",
                stage_x=sx,
                stage_y=sy,
                pixel=pixel,
                width=w,
                height=h,
                pose=session.get_controls(),
                apply_max_radius=True,
                conv_extra={
                    "prompt_version": LOCATE_PROMPT_VERSION,
                    "cell": i,
                },
                out_path=(out_dir / f"coarse_{i:02d}_raw.json") if out_dir else None,
                usage_total=usage_total,
                event_extra={"cell": i, "stage": [sx, sy], "requested": [gx, gy]},
                limits=limits,
            )
        )
        conversions.extend(raw_convs)
        coarse_hits.extend(filtered)

    weak_consensus = False
    if coarse_hits:
        best, strong, cluster = cluster_consensus(
            coarse_hits, consensus_um=float(cfg.consensus_um)
        )
        weak_consensus = not strong
        if best is not None:
            best = dict(best)
            best["weak_consensus"] = weak_consensus
            best["consensus_n"] = len(cluster)

    m.notes = {
        "grid_n": len(grid),
        "grid_mode": grid_mode,
        "n_hits": len(coarse_hits),
        "prefer_largest": cfg.prefer_largest,
        "reject_geometry": cfg.reject_geometry,
        "weak_consensus": weak_consensus,
        "require_strong_consensus": cfg.require_strong_consensus,
    }
    m.close(session)
    stages.append(m)

    if best is None:
        return _result(
            ok=False,
            error="no vision hits on coarse grid (after geometry filter)",
            stages=stages,
            usage=usage_total,
            conversions=conversions,
            session=session,
            config=cfg,
            proposed=None,
            governor=gov,
            stage_limits=limits,
        )

    proposed: dict[str, float] | None = None
    refine_best: dict[str, Any] | None = None
    identity_fail: str | None = None
    early_abort: str | None = None

    if cfg.require_strong_consensus and weak_consensus:
        unique_ok = best is not None and is_unique_largest(
            coarse_hits,
            best,
            size_ratio=float(cfg.singleton_size_ratio),
        )
        _floor = float(cfg.min_radius_px) if float(cfg.min_radius_px) > 0 else 8.0
        large_ok = best is not None and is_singleton_large(
            best,
            min_conf=float(cfg.singleton_min_confidence),
            min_radius_px=12.0,
            # Mag-100 ~5 µm beads are ≈4 px; mid_miss still blocks bad slews.
            min_radius_m=4e-6,
            min_radius_px_floor=_floor,
        )
        if cfg.allow_singleton_large and unique_ok and large_ok:
            log.event(
                "singleton_large",
                {
                    "stage_x": best.get("stage_x"),
                    "stage_y": best.get("stage_y"),
                    "radius_px": best.get("radius_px"),
                    "confidence": best.get("confidence"),
                    "physical_m": float(best.get("radius_px") or 0)
                    * float(best.get("pixel") or 0),
                    "size_ratio": float(cfg.singleton_size_ratio),
                },
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
        else:
            identity_fail = "weak coarse consensus (need ≥2 agreeing cells)"
            early_abort = "weak_consensus"
            log.event(
                "early_abort",
                {
                    "reason": early_abort,
                    "identity_fail": identity_fail,
                    "singleton_unique": unique_ok,
                    "singleton_large": large_ok,
                },
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )

    # --- Stage 3: slew to coarse best ---
    if early_abort is None:
        m = _start_meter(session, "slew")
        _within()
        reached = _slew(best["stage_x"], best["stage_y"], phase="coarse")
        m.notes = {
            "target": {"x": best["stage_x"], "y": best["stage_y"]},
            "weak_consensus": weak_consensus,
            "reached": reached,
        }
        m.close(session)
        stages.append(m)
        log.event(
            "slew",
            m.notes,
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        if not reached:
            identity_fail = "stage did not reach the coarse target (clamped)"
            early_abort = "stage_clamped"
            log.event(
                "early_abort",
                {"reason": early_abort, "identity_fail": identity_fail},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )

    # --- Stage 3b: manual focus at candidate (deep) ---
    if early_abort is None and cfg.manual_focus:
        m = _start_meter(session, "focus_coarse")
        try:
            _within()
            session.set(mag=float(cfg.coarse_mag), dwell=float(cfg.dwell_s))
            focus_result = _sweep(
                coarse_steps=9 if cfg.profile == "deep" else 7,
                fine_steps=9 if cfg.profile == "deep" else 5,
                do_stig=cfg.profile == "deep",
                dwell_s=float(cfg.dwell_s),
            )
            focus_notes["coarse"] = focus_result.as_dict()
            m.notes = focus_result.as_dict()
        except RuntimeError as exc:
            m.notes["soft_stop"] = str(exc)
        m.close(session)
        stages.append(m)

    # --- Stage 4a: optional mid-mag relocate (deep) ---
    mid_miss = False
    if early_abort is None and cfg.profile == "deep":
        m = _start_meter(session, "mid_refine")
        try:
            _within()
            session.set(
                mag=float(cfg.mid_mag),
                detector=cfg.detector,
                hv=float(cfg.hv),
                dwell=float(cfg.dwell_s),
            )
            stack = acquire_stack(session, cfg.stack_frames, method="median")
            gray = stack.combined
            ro = dict(stack.readouts)
            if out_dir is not None:
                save_png16(out_dir / "mid_refine.png", gray)
            assert_untilted_for_geometry(session.get_controls())
            h, w = int(gray.shape[0]), int(gray.shape[1])
            gray_f = np.asarray(gray, dtype=np.float64)
            if float(gray_f.max()) > 255.0:
                gray_f = gray_f / 256.0
            mid_std = float(gray_f.std())
            m.notes["mid_frame_std"] = mid_std
            if float(cfg.mid_min_std) > 0 and mid_std < float(cfg.mid_min_std):
                mid_miss = True
                identity_fail = (
                    f"mid frame blank/low-std ({mid_std:.2f} < {cfg.mid_min_std})"
                )
                early_abort = "mid_miss"
                m.notes["mid_miss"] = True
            pixel = float(ro.get("pixel") or (float(ro.get("hfw", 0.127 / cfg.mid_mag)) / w))
            if not mid_miss:
                mx, my = _stage_now(ro)
                spec = LocatePromptSpec(
                    task_id=cfg.task_id,
                    briefing=cfg.briefing,
                    width_px=w,
                    height_px=h,
                    detectors=(cfg.detector,),
                    mag=float(cfg.mid_mag),
                    hfw_m=float(ro.get("hfw") or (0.127 / cfg.mid_mag)),
                    pixel_m=pixel,
                    stage_x_m=mx,
                    stage_y_m=my,
                )
                _hits, mid_filtered, mid_raw, usage_total, _raw, mid_retry = (
                    _locate_filtered_with_retry(
                        gray=gray,
                        spec=spec,
                        readouts=ro,
                        vision=vision,
                        cfg=cfg,
                        log=log,
                        session=session,
                        phase="vision_mid",
                        stage_x=mx,
                        stage_y=my,
                        pixel=pixel,
                        width=w,
                        height=h,
                        pose=session.get_controls(),
                        conv_extra={"phase": "mid"},
                        out_path=(out_dir / "mid_refine_raw.json") if out_dir else None,
                        usage_total=usage_total,
                        event_extra={"stage": [mx, my]},
                        limits=limits,
                    )
                )
                m.notes["vision_retry"] = mid_retry
                conversions.extend(mid_raw)
                mid_filtered, usage_total = _apply_text_judge(
                    mid_filtered,
                    cfg=cfg,
                    log=log,
                    session=session,
                    phase="mid",
                    out_dir=out_dir,
                    usage_total=usage_total,
                    vision=vision,
                )
                mid_best, _, _ = cluster_consensus(
                    mid_filtered, consensus_um=float(cfg.consensus_um)
                )
                # Dual-detector confirm at mid FOV (ETD then BSE).
                if cfg.dual_detector_confirm and _can_focus_step():
                    alt = "bse" if str(cfg.detector).lower() != "bse" else "etd"
                    session.set(detector=alt, mag=float(cfg.mid_mag))
                    stack_b = acquire_stack(session, cfg.stack_frames, method="median")
                    gray_b = stack_b.combined
                    ro_b = dict(stack_b.readouts)
                    if out_dir is not None:
                        save_png16(out_dir / f"mid_refine_{alt}.png", gray_b)
                    hb, wb = int(gray_b.shape[0]), int(gray_b.shape[1])
                    pix_b = float(
                        ro_b.get("pixel")
                        or (float(ro_b.get("hfw", 0.127 / cfg.mid_mag)) / wb)
                    )
                    bx, by = _stage_now(ro_b)
                    spec_b = LocatePromptSpec(
                        task_id=cfg.task_id,
                        briefing=cfg.briefing,
                        width_px=wb,
                        height_px=hb,
                        detectors=(alt,),
                        mag=float(cfg.mid_mag),
                        hfw_m=float(ro_b.get("hfw") or (0.127 / cfg.mid_mag)),
                        pixel_m=pix_b,
                        stage_x_m=bx,
                        stage_y_m=by,
                    )
                    _hits_b, dual_f, dual_raw, usage_total, _raw_b, dual_retry = (
                        _locate_filtered_with_retry(
                            gray=gray_b,
                            spec=spec_b,
                            readouts=ro_b,
                            vision=vision,
                            cfg=cfg,
                            log=log,
                            session=session,
                            phase="vision_mid_dual",
                            stage_x=bx,
                            stage_y=by,
                            pixel=pix_b,
                            width=wb,
                            height=hb,
                            pose=session.get_controls(),
                            conv_extra={"phase": f"mid_{alt}"},
                            out_path=(
                                (out_dir / f"mid_refine_{alt}_raw.json")
                                if out_dir
                                else None
                            ),
                            usage_total=usage_total,
                            event_extra={"detector": alt, "stage": [bx, by]},
                            limits=limits,
                        )
                    )
                    m.notes["vision_retry_dual"] = dual_retry
                    conversions.extend(dual_raw)
                    dual_f, usage_total = _apply_text_judge(
                        dual_f,
                        cfg=cfg,
                        log=log,
                        session=session,
                        phase=f"mid_{alt}",
                        out_dir=out_dir,
                        usage_total=usage_total,
                        vision=vision,
                    )
                    dual_best, _, _ = cluster_consensus(
                        dual_f, consensus_um=float(cfg.consensus_um)
                    )
                    m.notes["dual_detector"] = alt
                    m.notes["dual_hit"] = dual_best
                    # Prefer primary mid_best; if missing, use dual.
                    if mid_best is None and dual_best is not None:
                        mid_best = dual_best
                    session.set(detector=cfg.detector)

                if mid_best is not None:
                    best = mid_best
                    m.notes["mid_hit"] = mid_best
                    if not _slew(mid_best["stage_x"], mid_best["stage_y"], phase="mid"):
                        mid_miss = True
                        identity_fail = "stage did not reach the mid target (clamped)"
                        early_abort = "stage_clamped"
                elif cfg.require_mid_hit:
                    m.notes["mid_miss"] = True
                    mid_miss = True
                    identity_fail = "mid vision returned no particle-like hit"
                    early_abort = "mid_miss"

                # Mid focus only when corroboration succeeded.
                if (
                    not mid_miss
                    and cfg.manual_focus
                    and _can_focus_step()
                ):
                    fr = _sweep(
                        coarse_steps=7,
                        fine_steps=9,
                        do_stig=True,
                        dwell_s=float(cfg.dwell_s),
                    )
                    focus_notes["mid"] = fr.as_dict()
                    m.notes["focus"] = fr.as_dict()
        except RuntimeError as exc:
            m.notes["soft_stop"] = str(exc)
        if early_abort in ("mid_miss", "stage_clamped"):
            m.notes["early_abort"] = early_abort
            log.event(
                "early_abort",
                {"reason": early_abort, "identity_fail": identity_fail},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
        m.close(session)
        stages.append(m)

    # --- Stage 4b: fine refine (skipped on mid_miss / weak consensus) ---
    if early_abort is None:
        m = _start_meter(session, "refine")
        try:
            _within()
            refine_dwell = float(
                cfg.refine_dwell_s if cfg.profile == "deep" else cfg.dwell_s
            )
            refine_n = int(
                cfg.refine_stack_frames if cfg.profile == "deep" else cfg.stack_frames
            )
            session.set(
                mag=float(cfg.refine_mag),
                detector=cfg.detector,
                hv=float(cfg.hv),
                dwell=refine_dwell,
            )
            if cfg.manual_focus and _can_focus_step():
                fr = _sweep(
                    coarse_steps=9 if cfg.profile == "deep" else 5,
                    fine_steps=11 if cfg.profile == "deep" else 5,
                    do_stig=cfg.profile == "deep",
                    dwell_s=min(refine_dwell, 1.0e-6),
                )
                focus_notes["fine"] = fr.as_dict()
                m.notes["focus"] = fr.as_dict()
                # The sweep used fast frames; image at the refine dwell.
                session.set(dwell=refine_dwell)

            stack = acquire_stack(session, refine_n, method="median")
            gray = stack.combined
            ro = dict(stack.readouts)
            if out_dir is not None:
                save_png16(out_dir / "refine.png", gray)
            assert_untilted_for_geometry(session.get_controls())
            h, w = int(gray.shape[0]), int(gray.shape[1])
            pixel = float(
                ro.get("pixel") or (float(ro.get("hfw", 0.127 / cfg.refine_mag)) / w)
            )
            rx, ry = _stage_now(ro)
            spec = LocatePromptSpec(
                task_id=cfg.task_id,
                briefing=cfg.briefing,
                width_px=w,
                height_px=h,
                detectors=(cfg.detector,),
                mag=float(cfg.refine_mag),
                hfw_m=float(ro.get("hfw") or (0.127 / cfg.refine_mag)),
                pixel_m=pixel,
                stage_x_m=rx,
                stage_y_m=ry,
            )
            _hits, refine_filtered, refine_raw, usage_total, _raw, refine_retry = (
                _locate_filtered_with_retry(
                    gray=gray,
                    spec=spec,
                    readouts=ro,
                    vision=vision,
                    cfg=cfg,
                    log=log,
                    session=session,
                    phase="vision_refine",
                    stage_x=rx,
                    stage_y=ry,
                    pixel=pixel,
                    width=w,
                    height=h,
                    pose=session.get_controls(),
                    conv_extra={
                        "prompt_version": LOCATE_PROMPT_VERSION,
                        "phase": "refine",
                    },
                    out_path=(out_dir / "refine_raw.json") if out_dir else None,
                    usage_total=usage_total,
                    event_extra={"stage": [rx, ry]},
                    limits=limits,
                )
            )
            m.notes["vision_retry"] = refine_retry
            conversions.extend(refine_raw)
            refine_filtered, usage_total = _apply_text_judge(
                refine_filtered,
                cfg=cfg,
                log=log,
                session=session,
                phase="refine",
                out_dir=out_dir,
                usage_total=usage_total,
                vision=vision,
            )
            refine_best, _, _ = cluster_consensus(
                refine_filtered, consensus_um=float(cfg.consensus_um)
            )
            if refine_best is not None:
                _within()
                m.notes["refine_hit"] = refine_best
                if _slew(
                    refine_best["stage_x"], refine_best["stage_y"], phase="refine"
                ):
                    proposed = _pose_from_hit(refine_best, cfg)
                    if proposed is None:
                        identity_fail = (
                            identity_fail
                            or "refine hit has no pixel length for this measure task"
                        )
                else:
                    identity_fail = (
                        identity_fail
                        or "stage did not reach the refine target (clamped)"
                    )
                    proposed = None
            else:
                # Never fall back to coarse for submit when require_refine_hit.
                if cfg.require_refine_hit:
                    identity_fail = (
                        identity_fail
                        or "refine vision returned no particle-like hit"
                    )
                    m.notes["fallback"] = "refused_no_refine_hit"
                    proposed = None
                else:
                    proposed = _pose_from_hit(best, cfg)
                    m.notes["fallback"] = "coarse_best"
        except RuntimeError as exc:
            m.notes["soft_stop"] = str(exc)
            if proposed is None and not cfg.require_refine_hit:
                proposed = _pose_from_hit(best, cfg)
        m.close(session)
        stages.append(m)

    # --- Confirm the answer pose ---
    # The twin accepts a locate only with the target in view and sharp. Park on
    # the answer and score pairs of frames there: structure must survive noise
    # cancelling, and a focus step to either side must not score clearly better.
    if proposed is not None and early_abort is None:
        m = _start_meter(session, "confirm")
        gain = float(ManualFocusConfig().gain_sigma)

        def _pair() -> tuple[np.ndarray, float, float]:
            frame_a, _ = session.acquire()
            frame_b, _ = session.acquire()
            sc, sg = cross_gradient_energy(frame_a, frame_b)
            mean = (np.asarray(frame_a, dtype=np.float64) + np.asarray(frame_b)) / 2.0
            return mean, sc, sg

        try:
            _within()
            ax, ay = _stage_now()
            at_answer = math.hypot(
                ax - float(proposed["x"]), ay - float(proposed["y"])
            ) <= float(cfg.slew_tol_m)
            if not at_answer:
                at_answer = _slew(proposed["x"], proposed["y"], phase="confirm")
            sharp_notes["at_answer"] = at_answer
            view, signal, sigma = _pair()
            focus_at_peak: bool | None = None
            f0 = session.get_controls().get("focus")
            if cfg.manual_focus and f0 is not None and _can_focus_step():
                better: tuple[float, float] | None = None
                side_scores: list[dict[str, float]] = []
                for delta in (float(cfg.focus_check_m), -float(cfg.focus_check_m)):
                    session.set(focus=float(f0) + delta)
                    _, sc, sg = _pair()
                    side_scores.append({"delta": delta, "score": sc, "sigma": sg})
                    if sc > signal + gain * math.hypot(sg, sigma) and (
                        better is None or sc > better[0]
                    ):
                        better = (sc, sg)
                session.set(focus=float(f0))
                sharp_notes["focus_check"] = side_scores
                focus_at_peak = better is None
                if better is not None and _can_focus_step():
                    # Focus is off the peak. Sweep once more with the target centred.
                    focuser = ManualFocusSweep(
                        config=ManualFocusConfig(
                            coarse_steps=9,
                            fine_steps=11,
                            do_stig=False,
                            dwell_s=min(float(cfg.refine_dwell_s), 1.0e-6),
                        ),
                        logger=log,
                        can_continue=_can_focus_step,
                    )
                    fr = focuser.run(session)
                    focus_notes["answer"] = fr.as_dict()
                    view, signal, sigma = _pair()
                    focus_at_peak = signal >= better[0] - gain * math.hypot(
                        sigma, better[1]
                    )
            sharp_notes["answer_signal"] = signal
            sharp_notes["answer_sigma"] = sigma
            sharp_notes["answer_resolved"] = is_significant(signal, sigma)
            sharp_notes["focus_at_peak"] = focus_at_peak
            if out_dir is not None:
                save_png16(out_dir / "answer.png", view)
            m.notes = {
                "stage": [ax, ay],
                **{
                    key: sharp_notes.get(key)
                    for key in (
                        "at_answer",
                        "answer_signal",
                        "answer_sigma",
                        "answer_resolved",
                        "focus_at_peak",
                        "focus_check",
                    )
                },
            }
            log.event(
                "answer_confirm",
                m.notes,
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
        except RuntimeError as exc:
            m.notes["soft_stop"] = str(exc)
        m.close(session)
        stages.append(m)

    # --- Answer gate: reachable, parked, resolved, identity, size ---
    gate_ok = True
    gate_reasons: list[str] = []
    baseline = 0.0
    best_focus_score = 0.0
    for key in ("fine", "mid", "coarse"):
        block = focus_notes.get(key) or {}
        if block:
            baseline = float(block.get("baseline_score") or 0.0)
            best_focus_score = float(block.get("best_score") or 0.0)
            break
    sharp_notes["focus_moved"] = {
        key: bool((focus_notes.get(key) or {}).get("moved"))
        for key in ("coarse", "mid", "fine")
        if key in focus_notes
    }
    if proposed is not None:
        if limits is not None and not limits.contains(
            float(proposed["x"]), float(proposed["y"]), tol_m=float(cfg.slew_tol_m)
        ):
            gate_ok = False
            gate_reasons.append("answer is outside the stage range")
        if not sharp_notes.get("at_answer", False):
            gate_ok = False
            gate_reasons.append("stage is not parked on the answer")
        if not sharp_notes.get("answer_resolved", False):
            gate_ok = False
            gate_reasons.append(
                "no resolved structure at the answer pose "
                f"(signal={float(sharp_notes.get('answer_signal') or 0.0):.3g}, "
                f"sigma={float(sharp_notes.get('answer_sigma') or 0.0):.3g})"
            )
        if sharp_notes.get("focus_at_peak") is False:
            gate_ok = False
            gate_reasons.append("focus is off the sharpness peak at the answer pose")
    if identity_fail:
        gate_ok = False
        gate_reasons.append(identity_fail)
    if cfg.require_refine_hit and refine_best is None:
        gate_ok = False
        gate_reasons.append("require_refine_hit but refine_best is None")
    if cfg.require_mid_hit and cfg.profile == "deep" and identity_fail and "mid" in identity_fail:
        gate_ok = False
    if refine_best is not None:
        if float(refine_best.get("radius_px") or 0) < cfg.min_radius_px:
            gate_ok = False
            gate_reasons.append(
                f"radius {refine_best.get('radius_px')} < min {cfg.min_radius_px}"
            )
        if _extent_px(refine_best) < float(cfg.min_extent_px):
            gate_ok = False
            gate_reasons.append(
                f"extent {_extent_px(refine_best):.1f}px < min {cfg.min_extent_px}"
            )
        if float(refine_best.get("confidence") or 0) < cfg.min_confidence:
            gate_ok = False
            gate_reasons.append(
                f"confidence {refine_best.get('confidence')} < min {cfg.min_confidence}"
            )
    if weak_consensus and cfg.profile == "deep":
        sharp_notes["weak_consensus"] = True
    if early_abort is not None:
        sharp_notes["early_abort"] = early_abort
        gate_ok = False
    sharp_notes["gate_ok"] = gate_ok
    sharp_notes["gate_reasons"] = gate_reasons
    sharp_notes["baseline"] = baseline
    sharp_notes["best_focus_score"] = best_focus_score
    sharp_notes["identity_fail"] = identity_fail
    log.event(
        "sharp_gate",
        sharp_notes,
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )

    # Burn remaining time/actions toward 80% if gated and under target (deep).
    if (
        cfg.burn_to_target
        and gate_ok
        and gov is not None
        and gov.under_target(session.actions_used, session.time_s_used)
        and not gov.past_soft(session.actions_used, session.time_s_used)
    ):
        m = _start_meter(session, "burn_snr")
        try:
            while (
                gov.under_target(session.actions_used, session.time_s_used)
                and not gov.past_soft(session.actions_used, session.time_s_used)
                and _can_focus_step()
            ):
                session.set(dwell=float(cfg.refine_dwell_s), mag=float(cfg.refine_mag))
                acquire_stack(session, 2, method="median")
                if gov.past_soft(session.actions_used, session.time_s_used):
                    break
        except RuntimeError as exc:
            m.notes["soft_stop"] = str(exc)
        m.notes["governor"] = gov.as_dict(session.actions_used, session.time_s_used)
        m.close(session)
        stages.append(m)

    # --- Stage 5: propose or submit ---
    submit_result: Mapping[str, Any] | None = None
    submitted = False
    m = _start_meter(session, "submit" if submit else "propose")
    refuse_submit = False
    refuse_reason = ""
    public = _public_answer(proposed, cfg)
    if submit and public is not None:
        if not gate_ok:
            refuse_submit = True
            refuse_reason = "; ".join(gate_reasons) or "sharpness/size gate failed"
        elif gov is not None:
            ok_sub, reason = gov.allow_submit(session.actions_used, session.time_s_used)
            if not ok_sub:
                refuse_submit = True
                refuse_reason = reason
        if refuse_submit:
            log.event(
                "submit_refused",
                {"answer": public, "reason": refuse_reason, "sharp": sharp_notes},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
            m.notes = {"answer": public, "refused": refuse_reason}
        else:
            assert_within(
                _total_a() if gov else session.actions_used,
                _total_t() if gov else session.time_s_used,
                budget,
                for_submit=True,
            )
            submit_result = session.submit(**public)
            submitted = True
            log.event(
                "submit",
                {
                    "answer": public,
                    "result": dict(submit_result),
                    "prompt_version": LOCATE_PROMPT_VERSION,
                    "sharp": sharp_notes,
                },
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
            m.notes = {"answer": public, "result": dict(submit_result)}
    else:
        log.event(
            "proposed_answer",
            {
                "answer": public,
                "prompt_version": LOCATE_PROMPT_VERSION,
                "sharp": sharp_notes,
                "gate_ok": gate_ok,
            },
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        m.notes = {"answer": public, "gate_ok": gate_ok, "gate_reasons": gate_reasons}
    m.close(session)
    stages.append(m)

    return _result(
        ok=True if (not submit or submitted or not refuse_submit) else False,
        error=refuse_reason or None,
        stages=stages,
        usage=usage_total,
        conversions=conversions,
        session=session,
        config=cfg,
        proposed=public,
        recovery=recovery.as_dict(),
        submitted=submitted,
        submit_result=submit_result,
        governor=gov,
        focus=focus_notes,
        sharp=sharp_notes,
        stage_limits=limits,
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
    submitted: bool = False,
    submit_result: Mapping[str, Any] | None = None,
    governor: BudgetGovernor | None = None,
    focus: Mapping[str, Any] | None = None,
    sharp: Mapping[str, Any] | None = None,
    stage_limits: StageLimits | None = None,
) -> dict[str, Any]:
    stage_dicts = [s.as_dict() for s in stages]
    gov_dict = None
    if governor is not None:
        gov_dict = governor.as_dict(session.actions_used, session.time_s_used)
    return {
        "ok": ok,
        "proposed": True if proposed else False,
        "submitted": submitted,
        "answer": dict(proposed) if proposed else None,
        "submit_result": dict(submit_result) if submit_result else None,
        "error": error,
        "engine": "staged-vision",
        "profile": config.profile,
        "task_id": config.task_id,
        "prompt_version": LOCATE_PROMPT_VERSION,
        "actions_used": session.actions_used,
        "instrument_s_used": session.time_s_used,
        "stages": stage_dicts,
        "vision_usage": dict(usage),
        "conversions": [dict(c) for c in conversions],
        "recovery": dict(recovery) if recovery else None,
        "focus": dict(focus) if focus else None,
        "sharp": dict(sharp) if sharp else None,
        "governor": gov_dict,
        "stage_limits": stage_limits.as_dict() if stage_limits is not None else None,
        "budget": {
            "time_s": config.budget.time_s,
            "actions": config.budget.actions,
            "attempts": config.budget.attempts,
        },
    }
