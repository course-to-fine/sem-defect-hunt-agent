"""Shared observe-act measurement loop.

States: recover → search → centre → focus → acquire → estimate → propose
(or submit when ``submit=True``). Magnification changes only while that
shrinks the estimator's uncertainty. Sandbox adversity keeps ``submit=False``.
Never starts a challenge itself. Autos stay off.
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
from sem_hunt.estimators import (
    LOCATE_MIN_EXTENT_PX,
    MEASURE_DWELL_S,
    SEARCH_MAG,
    SHORT_STACK_FRAMES,
    EdgeFit,
    combine_span_repeats,
    contract_for,
    etched_answer_from_square,
    etched_may_raise_mag,
    etched_may_zoom,
    etched_verify_mag,
    feature_centre_and_extent,
    fit_edges,
    fit_sidewall,
    fit_span_along,
    length_axis,
    mag_for_square_frame,
    next_square_mag,
    tolerance_px,
)
from sem_hunt.geometry import (
    StageLimits,
    assert_untilted_for_geometry,
    hit_to_stage,
    pose_is_untilted,
    schema_control_catalog,
    stage_delta_to_centre,
    stage_limits_from_schema,
    stage_xy_from_readouts,
)
from sem_hunt.imaging import acquire_stack, combine_stack, destripe_rows, save_png16
from sem_hunt.operator_log import LoggingSession, OperatorLog, OperatorStop
from sem_hunt.manual_focus import (
    DEFAULT_GAIN_SIGMA,
    cross_gradient_energy,
    is_significant,
    laplacian_variance,
)
from sem_hunt.recovery import recover_pose
from sem_hunt.task_profile import (
    KeepRule,
    profile_for,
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
    build_context_prompts,
    build_locate_prompts,
    build_measure_prompts,
    build_vision_retry_notes,
    cue_for_task,
    parse_context_json,
    parse_measure_json,
)

DEFAULT_COARSE_MAG = 600.0
DEFAULT_REFINE_MAG = 2500.0
DEFAULT_MID_MAG = 1000.0
DEFAULT_STACK_FRAMES = 2
DEFAULT_GRID_HALF = 1  # 3×3
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_MIN_RADIUS_PX = 8.0
# One focus climb. Coarse step, then a short fine step. Stop when the next
# step is not a significant gain. Cap matches the scored-residue budget.
_FOCUS_COARSE_STEP_M = 200.0e-6
_FOCUS_COARSE_HALF_M = 800.0e-6
_FOCUS_FINE_STEP_M = 50.0e-6
_FOCUS_MAX_WRITES = 12
_STIG_STEP = 0.02
# Live mag wheel minimum. A request below this is clamped to 100.
_MAG_FLOOR = 100.0
# Step down from the working contrast. Higher values clip the square to white.
_CONTRAST_FACTORS = (1.0, 0.75, 0.55, 0.4, 0.28, 0.18)
_CONTRAST_FLOOR = 5.0
_FOCUS_FINE_DELTAS_M = (0.0, 50.0e-6, -50.0e-6, 100.0e-6, -100.0e-6, 150.0e-6, -150.0e-6)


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
    # When set, vision waits for a person and submit is forced off.
    operator: OperatorLog | None = None
    # Scan rotations [rad] for the unetched length. Empty keeps the vision measure.
    # Each angle is a pixel span times pixel size. No rotated stage map.
    srot_angles: tuple[float, ...] = ()


def deep_hunt_config(**overrides: Any) -> StagedHuntConfig:
    """Shared loop with a wide coverage search and one focus climb.

    There is no per-task magnification ladder and no burn after the estimate.
    """
    task_id = str(overrides.pop("task_id", "try-hunt-particle-find"))
    return config_for_task(task_id, profile="deep", **overrides)


def _apply_task_cue(cfg: StagedHuntConfig) -> None:
    """Copy the specimen cue. Magnification stays a loop action."""
    spec = profile_for(cfg.task_id)
    cfg.keep_rule = spec.keep_rule.value
    cfg.allow_classes = spec.allow_classes
    cfg.require_compact = spec.require_compact
    cfg.reject_geometry = "geometry" not in spec.allow_classes


def config_for_task(
    task_id: str,
    *,
    profile: str = "default",
    **overrides: Any,
) -> StagedHuntConfig:
    """One loop config. ``profile='deep'`` adds coverage, focus, and a retry.

    It does not load a coarse/mid/refine magnification triple.
    """
    cfg = StagedHuntConfig(
        task_id=task_id,
        budget=PRACTICE_BUDGET,
        beam_shift_reset=True,
        coarse_mag=SEARCH_MAG,
        coarse_coverage=True,
        dwell_s=0.5e-6,
        stack_frames=1,
        manual_focus=True,
        burn_to_target=False,
        profile="deep" if profile == "deep" else "default",
    )
    if profile == "deep":
        cfg.min_confidence = 0.25
        cfg.min_radius_px = 4.0
        cfg.vision_retry_max = 1
        cfg.grid_half = 2
        if cfg.governor is None and "governor" not in overrides:
            cfg.governor = make_governor(use_phase2_prior=True)
    _apply_task_cue(cfg)
    for key, value in overrides.items():
        if value is not None:
            setattr(cfg, key, value)
    # Cue wins over a caller that still passes particle-ladder class flags
    # only when they did not set them. Explicit overrides above already applied.
    return cfg


def _public_answer(
    proposed: Mapping[str, float] | None,
    cfg: StagedHuntConfig,
) -> dict[str, float] | None:
    """Locate sends x, y. Measure (length or angle) sends value only."""
    if not proposed:
        return None
    kind = get_task(cfg.task_id).kind
    if kind is AnswerKind.MEASURE:
        if "value" not in proposed:
            return None
        return {"value": float(proposed["value"])}
    if "x" not in proposed or "y" not in proposed:
        return None
    return {"x": float(proposed["x"]), "y": float(proposed["y"])}


def _pose_from_hit(hit: Mapping[str, Any], cfg: StagedHuntConfig) -> dict[str, float] | None:
    """Stage centre for the slew. The vision box is not a measured length."""
    del cfg
    if "stage_x" not in hit or "stage_y" not in hit:
        return None
    return {"x": float(hit["stage_x"]), "y": float(hit["stage_y"])}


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


def square_box_in_frame(hit: Mapping[str, Any], *, width: int, height: int) -> bool:
    """True when the vision box lies inside the tile.

    A partial film whose edges leave the image is not the square. Stopping on
    it slews the stage onto the surrounding plateau. A box that is inside the
    image, even within a few pixels of the edge, still counts.
    """
    u = float(hit.get("u") or 0.0)
    v = float(hit.get("v") or 0.0)
    radius = float(hit.get("radius_px") or 0.0)
    if radius <= 1.0:
        return False
    # At the search magnification the square is a small box. A radius that
    # covers a quarter of the tile is the surrounding film, even when the
    # reported centre sits inside the frame.
    if radius > 0.22 * float(min(width, height)):
        return False
    margin = 1.0
    return (
        u - radius >= margin
        and u + radius <= float(width - 1) - margin
        and v - radius >= margin
        and v + radius <= float(height - 1) - margin
    )


def choose_unetched_search_hit(
    hits: Sequence[Mapping[str, Any]],
    *,
    width: int,
    height: int,
) -> dict[str, Any] | None:
    """The film square, not a speck on the pillar disc.

    Survey frames show the square at about 50 px radius. A 15 px box inside
    the disc is a different object. The model sometimes sets ``keep`` false
    on the film and true on the speck, so this looks at every detection.
    """
    sized: list[Mapping[str, Any]] = []
    for hit in hits:
        if not square_box_in_frame(hit, width=width, height=height):
            continue
        if float(hit.get("radius_px") or 0.0) < 24.0:
            continue
        sized.append(hit)
    if not sized:
        return None
    sized.sort(
        key=lambda hit: (
            bool(hit.get("keep")),
            float(hit.get("radius_px") or 0.0),
        ),
        reverse=True,
    )
    return dict(sized[0])


def choose_etched_verify_hit(
    hits: Sequence[Mapping[str, Any]],
    *,
    width: int,
    height: int,
) -> dict[str, Any] | None:
    """The hole on the tighter frame: bare-substrate box at least 15 px across."""
    kept: list[Mapping[str, Any]] = []
    for hit in hits:
        if not bool(hit.get("keep")):
            continue
        if not square_box_in_frame(hit, width=width, height=height):
            continue
        span = 2.0 * float(hit.get("radius_px") or 0.0)
        if span < LOCATE_MIN_EXTENT_PX:
            continue
        kept.append(hit)
    if not kept:
        return None
    kept.sort(key=lambda hit: float(hit.get("radius_px") or 0.0), reverse=True)
    return dict(kept[0])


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
        if cfg.operator is not None:
            raw_path = None
            if out_path is not None:
                suffix = "" if attempt == 0 else f"_retry{attempt}"
                raw_path = out_path.with_name(f"{out_path.stem}{suffix}{out_path.suffix}")
                raw_path.write_text(
                    json.dumps(
                        {
                            "raw": raw,
                            "usage": usage,
                            "hits": [h.as_dict() for h in hits],
                            "attempt": attempt,
                        },
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
            cfg.operator.confirm_response(hits, raw_path=raw_path)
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
    near: tuple[float, float] | None = None,
) -> list[tuple[float, float]]:
    """Stage centres whose views tile the whole reachable stage range.

    Default order is row-major from the low corner. ``near`` visits the cell
    closest to that stage first, so a survey that already holds the target is
    not walked off before it is searched.
    """
    xs = _axis_centres(limits.x_min, limits.x_max, float(hfw), overlap)
    ys = _axis_centres(limits.y_min, limits.y_max, float(vfw), overlap)
    cells = [limits.clamp(x, y) for y in ys for x in xs]
    if near is None:
        return cells
    nx, ny = float(near[0]), float(near[1])
    cells.sort(key=lambda p: (p[0] - nx) ** 2 + (p[1] - ny) ** 2)
    return cells


def mock_planted_vision(
    truth_xy: tuple[float, float],
    *,
    operator: OperatorLog | None = None,
) -> VisionFn:
    """Dry-run vision: project planted stage into FOV with twin geometry."""

    def _fn(
        gray: np.ndarray,
        spec: LocatePromptSpec,
        readouts: Mapping[str, Any],
    ) -> tuple[list[VisionHit], dict[str, int], str]:
        if operator is not None:
            bundle = build_locate_prompts(spec)
            operator.confirm_request(system=bundle.system, user=bundle.user, model="mock")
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


def live_claude_vision(
    *,
    model: str = DEFAULT_MODEL,
    api_key: str | None = None,
    operator: OperatorLog | None = None,
) -> VisionFn:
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
        if operator is not None:
            operator.confirm_request(system=bundle.system, user=bundle.user, model=model)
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


def _contrast_quality(gray: np.ndarray) -> float:
    """Score one instrument frame. Negative means do not park these controls.

    A washed frame sits in the bright half of the range, so horizontal bands
    read as white and the square step shrinks. Clipping onto the rails is
    the same kind of failure. The score uses the raw counts only to choose
    brightness and contrast; it does not rewrite the image.
    """
    arr = np.asarray(gray, dtype=np.float64)
    if arr.size == 0:
        return 0.0
    rails = float(((arr <= 32.0) | (arr >= 65000.0)).mean())
    p10, p90 = (float(v) for v in np.percentile(arr, [10.0, 90.0]))
    step = p90 - p10
    band = 0.0
    if arr.ndim == 2 and arr.shape[0] >= 31:
        row = arr.mean(axis=1)
        smooth = np.convolve(row, np.ones(31) / 31.0, mode="same")
        band = float(np.percentile(np.abs(row - smooth), 99))
    # The rejected measure frame had p10 about 43000. The centered frame
    # at the same mag had p10 about 21000.
    if p10 > 28000.0:
        return -1.0 - p10 / 65535.0
    if rails > 0.02:
        return -rails
    if band > max(step, 1.0):
        return -band / max(step, 1.0)
    return step - 0.5 * band


def _normal_sharpness(gray: np.ndarray) -> float:
    """Laplacian variance divided by brightness, so charge drift does not win."""
    arr = np.asarray(gray, dtype=np.float64)
    if arr.size == 0:
        return 0.0
    return laplacian_variance(arr) / max(float(np.mean(arr)), 1.0)


def park_fine_focus(session: Any, arm: Any, op: OperatorLog | None) -> float:
    """Park at the sharpest focus within ±150 µm of the current value."""
    controls0 = dict(session.get_controls())
    focus0 = float(controls0.get("focus") or controls0.get("wd") or 0.0112)
    best_focus = focus0
    best_score = -1.0
    start_score = 0.0
    for delta in _FOCUS_FINE_DELTAS_M:
        session.set(focus=float(focus0 + delta))
        arm("focus", "focus_fine.png")
        frame_a, _ro_a = session.acquire()
        frame_b, _ro_b = session.acquire()
        score = 0.5 * (_normal_sharpness(frame_a) + _normal_sharpness(frame_b))
        if delta == 0.0:
            start_score = score
        if op is not None:
            op.write(
                "focus",
                "focus",
                f"delta_m={delta:.6g} score={score:.6g} focus={focus0 + delta:.6g}",
            )
        if score > best_score:
            best_score = score
            best_focus = focus0 + delta
    # Leave the start only when a neighbour is clearly sharper.
    if best_focus != focus0 and best_score < start_score * 1.08:
        best_focus = focus0
    session.set(focus=float(best_focus))
    if op is not None:
        op.write("focus", "focus", f"parked focus={best_focus:.6g} score={best_score:.6g}")
    return float(best_focus)


def park_contrast_down(session: Any, arm: Any, op: OperatorLog | None) -> float:
    """Step contrast down until the frame is off the rails. Never raise it."""
    contrast0 = float(session.get_controls().get("contrast") or 0.0)
    if contrast0 <= 0.0:
        if op is not None:
            op.write("contrast", "contrast", "kept; no contrast set")
        return contrast0
    best_contrast = contrast0
    best_quality = -1.0e9
    for factor in _CONTRAST_FACTORS:
        trial = min(100.0, max(_CONTRAST_FLOOR, contrast0 * factor))
        arm("contrast", "contrast.png")
        session.set(contrast=float(trial))
        probed, _probe_ro = session.acquire()
        quality = _contrast_quality(probed)
        if op is not None:
            op.write(
                "contrast",
                "contrast",
                f"trial={trial:.4g} score={quality:.6g}",
            )
        if quality > 0.0:
            best_contrast = trial
            best_quality = quality
            break
        if quality > best_quality:
            best_quality = quality
            best_contrast = trial
    session.set(contrast=float(best_contrast))
    if op is not None:
        op.write(
            "contrast",
            "contrast",
            f"parked contrast={best_contrast:.4g} score={best_quality:.6g}",
        )
    return float(best_contrast)


def park_measure_cb(session: Any, arm: Any, op: OperatorLog | None) -> None:
    """Set brightness and contrast on the instrument before any software step.

    The current pair is kept when the raw frame is already usable. Otherwise
    brightness is stepped down and contrast is reduced, and the least-bad
    pair is parked. Fake sessions with no brightness or contrast are unchanged.
    """
    controls0 = dict(session.get_controls())
    contrast0 = float(controls0.get("contrast") or 0.0)
    if "brightness" not in controls0 or contrast0 <= 0.0:
        park_contrast_down(session, arm, op)
        return
    bright0 = float(controls0.get("brightness") or 0.0)
    best_quality = -1.0e9
    best_contrast = contrast0
    best_bright = bright0
    for bdelta in (0.0, -10.0, -20.0):
        bright = min(50.0, max(-50.0, bright0 + bdelta))
        for factor in (1.0, 0.7, 0.45):
            trial = min(100.0, max(_CONTRAST_FLOOR, contrast0 * factor))
            arm("contrast", "contrast.png")
            session.set(contrast=float(trial), brightness=float(bright))
            probed, _probe_ro = session.acquire()
            quality = _contrast_quality(probed)
            if op is not None:
                op.write(
                    "contrast",
                    "contrast",
                    f"trial contrast={trial:.4g} brightness={bright:.4g} "
                    f"score={quality:.6g}",
                )
            if quality > best_quality:
                best_quality = quality
                best_contrast = trial
                best_bright = bright
            if quality > 0.0 and bdelta == 0.0 and factor == 1.0:
                session.set(contrast=float(trial), brightness=float(bright))
                if op is not None:
                    op.write(
                        "contrast",
                        "contrast",
                        f"parked contrast={trial:.4g} brightness={bright:.4g} "
                        f"score={quality:.6g}",
                    )
                return
    session.set(contrast=float(best_contrast), brightness=float(best_bright))
    if op is not None:
        op.write(
            "contrast",
            "contrast",
            f"parked contrast={best_contrast:.4g} brightness={best_bright:.4g} "
            f"score={best_quality:.6g}",
        )


def frame_shift_px(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    """Translation of ``b`` relative to ``a``, in pixels ``(du, dv)``.

    A focus rock that only expands in place returns a shift near zero.
    """
    aa = np.asarray(a, dtype=np.float64)
    bb = np.asarray(b, dtype=np.float64)
    if aa.shape != bb.shape or aa.size == 0:
        return 0.0, 0.0
    step = max(1, int(max(aa.shape) // 96))
    aa = aa[::step, ::step]
    bb = bb[::step, ::step]
    aa = aa - float(aa.mean())
    bb = bb - float(bb.mean())
    cross = np.fft.rfft2(aa) * np.conj(np.fft.rfft2(bb))
    cross /= np.maximum(np.abs(cross), 1e-12)
    corr = np.fft.irfft2(cross, s=aa.shape)
    peak = np.unravel_index(int(np.argmax(corr)), corr.shape)
    dv = int(peak[0])
    du = int(peak[1])
    height, width = aa.shape
    if dv > height // 2:
        dv -= height
    if du > width // 2:
        du -= width
    return float(du * step), float(dv * step)


def _streaked(gray: np.ndarray) -> bool:
    """True when one image axis carries clearly more edge energy than the other."""
    image = np.asarray(gray, dtype=np.float64)
    if image.size < 16:
        return False
    height, width = image.shape
    image = image[height // 4 : 3 * height // 4, width // 4 : 3 * width // 4]
    if image.shape[0] < 2 or image.shape[1] < 2:
        return False
    horiz = float(np.mean(np.abs(np.diff(image, axis=1))))
    vert = float(np.mean(np.abs(np.diff(image, axis=0))))
    if horiz < 1.0 and vert < 1.0:
        return False
    ratio = horiz / max(vert, 1e-6)
    return ratio > 1.4 or ratio < (1.0 / 1.4)


def _knob_step(catalog: Mapping[str, Mapping[str, Any]], key: str) -> float | None:
    """One aperture step from the schema span. ``None`` when the range is unstated."""
    meta = catalog.get(key) or {}
    lo = meta.get("min", meta.get("minimum"))
    hi = meta.get("max", meta.get("maximum"))
    if lo is None or hi is None:
        return None
    span = float(hi) - float(lo)
    if span <= 0.0:
        return None
    return 0.05 * span


def etched_align_aperture(
    session: Any,
    *,
    arm: Any | None = None,
    can_continue: Any | None = None,
    rock_m: float = 80e-6,
) -> None:
    """Centre the aperture when a focus rock slides the image.

    No focus-wobble action is called. ``apX`` / ``apY`` are left alone when
    they are absent, the schema states no range, or the rock stays under 3 px.
    Each axis is tried once in each direction. Stigmation is not written.
    """
    controls = dict(session.get_controls())
    if "apX" not in controls or "apY" not in controls:
        return
    schema_fn = getattr(session, "schema", None)
    raw_schema = None
    if callable(schema_fn):
        try:
            raw_schema = schema_fn()
        except Exception:  # noqa: BLE001 — no range, so no aperture step
            return
    catalog = schema_control_catalog(raw_schema)
    if _knob_step(catalog, "apX") is None or _knob_step(catalog, "apY") is None:
        return
    focus0 = float(controls.get("focus") or controls.get("wd") or 0.011)

    def _ok() -> bool:
        return can_continue is None or bool(can_continue())

    def _rock() -> float:
        if not _ok():
            return 0.0
        if arm is not None:
            arm("focus", "wobble_hi.png")
        session.set(focus=float(focus0 + rock_m))
        hi, _ro_hi = session.acquire()
        if arm is not None:
            arm("focus", "wobble_lo.png")
        session.set(focus=float(focus0 - rock_m))
        lo, _ro_lo = session.acquire()
        session.set(focus=float(focus0))
        du, dv = frame_shift_px(np.asarray(hi), np.asarray(lo))
        return float(math.hypot(du, dv))

    shift = _rock()
    if shift < 3.0:
        return
    for key in ("apX", "apY"):
        if not _ok() or shift < 3.0:
            break
        step = _knob_step(catalog, key)
        if step is None:
            continue
        origin = float(session.get_controls().get(key) or 0.0)
        best_shift = shift
        best_value = origin
        for sign in (1.0, -1.0):
            if not _ok():
                break
            session.set(**{key: origin + sign * float(step)})
            trial = _rock()
            if trial < best_shift:
                best_shift = trial
                best_value = origin + sign * float(step)
                break
        session.set(**{key: float(best_value)})
        shift = best_shift


def etched_finish_sharp(
    session: Any,
    *,
    dwell_s: float,
    logger: TraceLogger | None = None,
    can_continue: Any | None = None,
) -> None:
    """Fine focus, then stigmation X, then Y, then one focus touch.

    Stigmation is not written until the focus ladder has parked. The two
    stigmation axes are never written in the same call. One extra X-then-Y
    pass runs only when the frame is still streaked. Dwell is restored.
    """
    del logger  # the focus events are the control writes themselves
    controls = dict(session.get_controls())
    focus = float(controls.get("focus") or controls.get("wd") or 0.011)
    stig_x = float(controls.get("stigX") or 0.0)
    stig_y = float(controls.get("stigY") or 0.0)
    dwell_prev = controls.get("dwell")
    try:
        session.set(dwell=float(dwell_s))
    except Exception:  # noqa: BLE001
        pass

    def _ok() -> bool:
        return can_continue is None or bool(can_continue())

    def _score() -> tuple[float, np.ndarray]:
        frame_a, _ro_a = session.acquire()
        frame_b, _ro_b = session.acquire()
        score, _sigma = cross_gradient_energy(frame_a, frame_b)
        return float(score), np.asarray(frame_a)

    def _park_focus(centre: float, half: float) -> float:
        best_f, best_s = float(centre), -1.0
        for index in range(3):
            if not _ok():
                break
            focus_i = float(centre) + (-float(half) + float(half) * index)
            session.set(focus=focus_i)
            score, _frame = _score()
            if score > best_s:
                best_f, best_s = focus_i, score
        session.set(focus=float(best_f))
        return float(best_f)

    def _park_axis(axis: str, centre: float) -> tuple[float, np.ndarray]:
        best_v, best_s, last = float(centre), -1.0, np.zeros((8, 8), dtype=np.uint16)
        for index in range(3):
            if not _ok():
                break
            value = float(centre) + (-0.02 + 0.02 * index)
            session.set(**{axis: value})
            score, frame = _score()
            if score > best_s:
                best_v, best_s, last = value, score, frame
        session.set(**{axis: float(best_v)})
        return float(best_v), last

    if _ok():
        focus = _park_focus(focus, 50e-6)
    if _ok():
        stig_x, _frame_x = _park_axis("stigX", stig_x)
    if _ok():
        stig_y, frame_y = _park_axis("stigY", stig_y)
    else:
        frame_y = np.zeros((8, 8), dtype=np.uint16)
    if _ok():
        focus = _park_focus(focus, 20e-6)
    if _ok() and _streaked(frame_y):
        if _ok():
            _park_axis("stigX", stig_x)
        if _ok():
            _park_axis("stigY", stig_y)
    if dwell_prev is not None:
        try:
            session.set(dwell=float(dwell_prev))
        except Exception:  # noqa: BLE001
            pass


def _context_from_vision(
    gray: np.ndarray,
    *,
    vision: VisionFn,
    operator: OperatorLog | None,
    model: str,
    out_dir: Path | None,
    found: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Ask whether the centered, zoomed-out candidate is the film square.

    A mock keeps the candidate that search already chose. A live reply with
    ``keep`` false returns None so the hunt continues. ``None`` is also the
    result when the reply cannot be parsed.
    """
    height, width = int(gray.shape[0]), int(gray.shape[1])
    bundle = build_context_prompts(width_px=width, height_px=height)
    if getattr(vision, "is_mock_vision", False):
        if operator is not None:
            operator.confirm_request(system=bundle.system, user=bundle.user, model="mock")
        parsed = {
            "keep": True,
            "u": float(width) / 2.0,
            "v": float(height) / 2.0,
            "radius_px": float(found.get("radius_px") or 0.0),
            "note": "mock keeps the centered candidate",
        }
        raw = json.dumps(parsed)
    else:
        from sem_hunt.vision_detect import call_anthropic_vision

        rgb, meta = prepare_gray_for_vision(gray)
        view_w = int(meta.get("view_width") or width)
        view_h = int(meta.get("view_height") or height)
        bundle = build_context_prompts(width_px=view_w, height_px=view_h)
        if operator is not None:
            operator.confirm_request(system=bundle.system, user=bundle.user, model=model)
        text, _usage = call_anthropic_vision(
            system=bundle.system,
            user=bundle.user,
            image_b64=rgb8_to_png_b64(rgb),
            model=model,
        )
        raw = text
        try:
            parsed = parse_context_json(text)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            parsed = None
        if parsed is not None:
            scale_u = float(meta.get("scale_u") or 1.0)
            scale_v = float(meta.get("scale_v") or 1.0)
            parsed = {
                "keep": bool(parsed["keep"]),
                "u": float(parsed["u"]) * scale_u,
                "v": float(parsed["v"]) * scale_v,
                "radius_px": float(parsed["radius_px"]) * scale_u,
                "note": str(parsed.get("note") or ""),
            }
    raw_path: Path | None = None
    if out_dir is not None:
        raw_path = out_dir / "context_raw.json"
        raw_path.write_text(raw, encoding="utf-8")
    if parsed is None:
        if operator is not None:
            operator.write("vision-response", "context", "unparsed; continuing the hunt")
        return None
    if operator is not None:
        operator.confirm_context(
            keep=bool(parsed["keep"]),
            note=str(parsed.get("note") or ""),
            raw_path=raw_path,
        )
    if not parsed["keep"]:
        if operator is not None:
            operator.write("hunt", "context", "feature was not the film square")
        return None
    return parsed


# Scan rotations for one length. Bands stay on image rows; the edges move.
SROT_MEASURE_RAD = (0.0, 0.35, -0.35)
# One axis when zoom-out and zoom-in both miss. Not a stage walk.
ROT_HUNT_RAD = (0.5, -0.5, 1.0, -1.0, 1.5, -1.5)
# A film edge and a square-sized box disagree by more than this.
_SPAN_BOX_FACTOR = 2.0
# Same band the length gate uses. Half the width, with room on either side.
_HALF_WIDTH_LO = 0.40
_HALF_WIDTH_HI = 0.60


def span_agrees_with_box(span_px: float | None, radius_px: float | None) -> bool:
    """True when the edge span and the vision diameter are the same object.

    Either side missing is a disagreement. The larger may be at most twice
    the smaller. A film edge cannot agree with a box the search filter keeps.
    """
    if span_px is None or radius_px is None:
        return False
    diameter = 2.0 * float(radius_px)
    span = float(span_px)
    if (
        diameter <= 1.0
        or span <= 1.0
        or not math.isfinite(diameter)
        or not math.isfinite(span)
    ):
        return False
    larger = max(span, diameter)
    smaller = min(span, diameter)
    return larger <= _SPAN_BOX_FACTOR * smaller


def span_in_half_width(span_px: float | None, width_px: float) -> bool:
    """True when the span is 40–60% of the frame width."""
    if span_px is None or float(width_px) <= 1.0:
        return False
    span = float(span_px)
    if span <= 1.0 or not math.isfinite(span):
        return False
    frac = span / float(width_px)
    return _HALF_WIDTH_LO <= frac <= _HALF_WIDTH_HI


def length_measure_problem(length: Mapping[str, Any] | None) -> str | None:
    """``fill`` or ``scatter`` when one more pass on this square can still help.

    ``None`` when the span is about half the width and the edge scatter is
    inside the allowance. A missing length is not a frame to correct.
    """
    if not isinstance(length, Mapping):
        return None
    span = length.get("span_px")
    width = length.get("frame_width_px")
    try:
        span_px = float(span) if span is not None else None
        width_px = float(width or 0.0)
    except (TypeError, ValueError):
        return None
    if not span_in_half_width(span_px, width_px):
        return "fill" if span_px is not None and span_px > 1.0 else None
    try:
        allowance = float(length.get("tolerance_px") or 0.0)
        sigma = max(float(length.get("sigma_px") or 0.0), 1.0)
    except (TypeError, ValueError):
        return None
    if allowance <= 0.0 or sigma >= allowance:
        return "scatter"
    return None


def publish_answer(
    public: dict[str, float] | None,
    *,
    gate_ok: bool,
    contract: str,
) -> dict[str, float] | None:
    """A failed measure gate is not a returned length.

    Locate still records the centre. The rejected fit stays on the estimate.
    """
    if not gate_ok and contract in ("length", "angle"):
        return None
    return public


def _normal_fits(
    gray: np.ndarray,
    *,
    normal: float,
    pixel_m: float,
    mag: float,
) -> list[EdgeFit]:
    """Both signs of ``normal``. The scan-rotation sign is not in the guide."""
    seen: set[int] = set()
    fits: list[EdgeFit] = []
    for signed in (float(normal), -float(normal)):
        key = int(round(signed * 1.0e6))
        if key in seen:
            continue
        seen.add(key)
        fit = fit_span_along(gray, angle_rad=signed, pixel_m=pixel_m, mag=mag)
        if fit is not None and not fit.clipped and fit.span_px >= 8.0:
            fits.append(fit)
    return fits


def _choose_span_fit(
    fits: Sequence[EdgeFit],
    reference_span: float | None,
) -> EdgeFit | None:
    if not fits:
        return None
    if reference_span is None:
        return fits[0]
    return min(fits, key=lambda fit: abs(fit.span_px - float(reference_span)))


def measure_at_scan_rotations(
    session: _HuntSession,
    *,
    angles: Sequence[float],
    grab: Callable[[], tuple[np.ndarray, Mapping[str, Any]]],
    arm: Callable[[str, str], None],
    geom: Callable[[np.ndarray, Mapping[str, Any]], tuple[int, int, float, float]],
    tolerance: float,
    base_angle: float = 0.0,
) -> dict[str, Any] | None:
    """Three frames at each scan rotation. Length is span times pixel size.

    ``base_angle`` is the specimen rotation already holding the feature in
    frame. The stage map is not used. ``srot`` is restored to 0. ``rot`` is
    left as it was.
    """
    values: list[float] = []
    errors: list[float] = []
    spans: list[float] = []
    per_angle: list[dict[str, Any]] = []
    width_px = 0
    height_px = 0
    pixel_m = 0.0
    mag = 0.0
    reference: float | None = None
    try:
        for angle in angles:
            session.set(srot=float(angle))
            tag = f"{float(angle):+.3f}".replace("+", "p").replace("-", "m").replace(".", "d")
            kept = 0
            for index in range(3):
                arm("repeat", f"srot_{tag}_{index:02d}.png")
                shot, ro = grab()
                height, width, mag, pixel_m = geom(np.asarray(shot), ro)
                height_px, width_px = height, width
                chosen = _choose_span_fit(
                    _normal_fits(
                        np.asarray(shot),
                        normal=float(base_angle) + float(angle),
                        pixel_m=pixel_m,
                        mag=mag,
                    ),
                    reference,
                )
                if chosen is None:
                    continue
                if reference is None:
                    reference = chosen.span_px
                values.append(chosen.value_m)
                errors.append(chosen.error_m())
                spans.append(chosen.span_px)
                kept += 1
            per_angle.append({"srot": float(angle), "n_fits": kept})
    finally:
        session.set(srot=0.0)
    combined = combine_span_repeats(values, errors, pixel_m=pixel_m)
    if combined is None or pixel_m <= 0.0 or not spans:
        return None
    value_m, error_m = combined
    span_px = float(np.median(spans))
    sigma_px = error_m / pixel_m
    return {
        "estimator": "srot_span",
        "axis": "u",
        "pixel_m": float(pixel_m),
        "mag": float(mag),
        "span_px": span_px,
        "sigma_px": float(sigma_px),
        "tolerance_px": tolerance_px(tolerance, span_px),
        "clipped": False,
        "filled": False,
        "frame": "srot_span",
        "value": float(value_m),
        "error_m": float(error_m),
        "frame_width_px": int(width_px),
        "frame_height_px": int(height_px),
        "angles": per_angle,
        "n_fits": len(values),
        "base_angle": float(base_angle),
    }


def rotation_axis_hunt(
    session: _HuntSession,
    *,
    angles: Sequence[float],
    vision: VisionFn,
    task_id: str,
    briefing: str,
    detector: str,
    arm: Callable[[str, str], None],
    within: Callable[[], None],
    out_dir: Path | None,
    log: TraceLogger,
    confirm: Callable[[np.ndarray, Mapping[str, Any]], bool] | None = None,
) -> dict[str, Any] | None:
    """Turn the specimen at a fixed stage until the square is in frame.

    One axis. The pixel→stage map is not used, and a keep does not slew.
    ``rot`` stays at the angle that worked. A miss restores the starting ``rot``.

    A vision box is not enough. Its diameter has to agree with the edge span,
    and ``confirm`` (the context question, with no slew) has to accept it.
    The raw reply is written beside the frame.
    """
    controls = session.get_controls()
    home_rot = float(controls.get("rot") or 0.0)
    home_srot = float(controls.get("srot") or 0.0)
    home_tilt = float(controls.get("tilt") or 0.0)
    kept: dict[str, Any] | None = None
    try:
        for angle in angles:
            within()
            session.set(rot=float(angle), srot=0.0, tilt=0.0)
            tag = (
                f"{float(angle):+.3f}".replace("+", "p").replace("-", "m").replace(".", "d")
            )
            arm("rot-search", f"rot_{tag}.png")
            frame, ro = session.acquire()
            gray = np.asarray(frame)
            if out_dir is not None:
                save_png16(out_dir / f"rot_{tag}.png", gray)
            height, width = int(gray.shape[0]), int(gray.shape[1])
            mag = float(ro.get("mag") or session.get_controls().get("mag") or 0.0)
            pixel = float(
                ro.get("pixel")
                or (float(ro.get("hfw") or 0.0) / max(width, 1))
            )
            span_fit = _choose_span_fit(
                _normal_fits(gray, normal=float(angle), pixel_m=pixel, mag=mag),
                None,
            )
            if span_fit is None:
                log.event(
                    "rot_search",
                    {
                        "rot": float(angle),
                        "span_px": None,
                        "radius_px": None,
                        "agreed": False,
                        "kept": False,
                    },
                    actions_used=session.actions_used,
                    time_s_used=session.time_s_used,
                )
                continue
            spec = LocatePromptSpec(
                task_id=task_id,
                briefing=briefing,
                width_px=width,
                height_px=height,
                detectors=(detector,),
                mag=mag,
                hfw_m=float(ro.get("hfw") or 0.0),
                pixel_m=pixel,
                stage_x_m=float(ro.get("stageX") or 0.0),
                stage_y_m=float(ro.get("stageY") or 0.0),
            )
            hits, usage, raw = vision(gray, spec, ro)
            if out_dir is not None:
                text = raw if isinstance(raw, str) else json.dumps(raw, default=str)
                (out_dir / f"rot_{tag}_raw.json").write_text(text, encoding="utf-8")
            chosen = choose_unetched_search_hit(
                [hit.as_dict() for hit in hits],
                width=width,
                height=height,
            )
            radius_px = None if chosen is None else float(chosen.get("radius_px") or 0.0)
            agreed = span_agrees_with_box(
                None if span_fit is None else span_fit.span_px,
                radius_px,
            )
            accept = False
            if chosen is not None and agreed:
                accept = True if confirm is None else bool(confirm(gray, chosen))
            log.event(
                "rot_search",
                {
                    "rot": float(angle),
                    "span_px": span_fit.span_px,
                    "radius_px": radius_px,
                    "agreed": agreed,
                    "n_hits": len(hits),
                    "kept": accept,
                    "usage": usage,
                },
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
            if not accept or chosen is None:
                continue
            chosen.pop("stage_x", None)
            chosen.pop("stage_y", None)
            chosen["rotation_hunt"] = True
            chosen["rot"] = float(angle)
            chosen["span_px"] = float(span_fit.span_px)
            chosen["width_px"] = width
            chosen["height_px"] = height
            chosen["search_pixel"] = pixel
            kept = chosen
            break
        return kept
    finally:
        if kept is None:
            session.set(rot=home_rot, srot=home_srot, tilt=home_tilt)


def _square_length_from_vision(
    gray: np.ndarray,
    *,
    pixel_m: float,
    mag: float,
    tolerance: float,
    vision: VisionFn,
    operator: OperatorLog | None,
    model: str,
    out_dir: Path | None,
    frame: str,
    frames: Sequence[np.ndarray] | None = None,
) -> dict[str, Any] | None:
    """Ask for the square's vertical edges. Mock uses the painted edge fit.

    ``frames`` are repeats of the same pose, sent together. The mock fits the
    first one. A single ``gray`` is the one-frame path.
    """
    group = [np.asarray(item) for item in frames] if frames else [np.asarray(gray)]
    gray = group[0]
    height, width = int(gray.shape[0]), int(gray.shape[1])
    scale_u = 1.0
    n_frames = len(group)
    if getattr(vision, "is_mock_vision", False):
        fit = fit_edges(gray, axis="u", pixel_m=pixel_m, mag=mag)
        if fit is None:
            return None
        parsed = {
            "edge_u0": float(min(fit.edge_a, fit.edge_b)),
            "edge_u1": float(max(fit.edge_a, fit.edge_b)),
            "error_px": float(fit.uncertainty_px()),
            "note": "mock fit of the painted edges",
        }
        raw = json.dumps(parsed)
        view_w, view_h = width, height
    else:
        from sem_hunt.vision_detect import call_anthropic_vision

        labeled: list[tuple[str, str]] = []
        view_w, view_h = width, height
        for index, shot in enumerate(group, start=1):
            rgb, meta = prepare_gray_for_vision(shot)
            if index == 1:
                scale_u = float(meta.get("scale_u") or 1.0)
                view_w = int(meta.get("view_width") or width)
                view_h = int(meta.get("view_height") or height)
            label = f"repeat {index} of {n_frames}" if n_frames > 1 else ""
            labeled.append((label, rgb8_to_png_b64(rgb)))
        bundle = build_measure_prompts(
            width_px=view_w,
            height_px=view_h,
            pixel_m=pixel_m,
            n_frames=n_frames,
        )
        if operator is not None:
            operator.confirm_request(system=bundle.system, user=bundle.user, model=model)
        text, _usage = call_anthropic_vision(
            system=bundle.system,
            user=bundle.user,
            image_b64=labeled[0][1] if n_frames == 1 else None,
            images=labeled if n_frames > 1 else None,
            model=model,
        )
        raw = text
        try:
            parsed = parse_measure_json(text)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None
    if getattr(vision, "is_mock_vision", False) and operator is not None:
        bundle = build_measure_prompts(
            width_px=view_w,
            height_px=view_h,
            pixel_m=pixel_m,
            n_frames=n_frames,
        )
        operator.confirm_request(system=bundle.system, user=bundle.user, model="mock")
    edge_u0 = float(parsed["edge_u0"]) * scale_u
    edge_u1 = float(parsed["edge_u1"]) * scale_u
    error_px = max(float(parsed["error_px"]) * scale_u, 1.0)
    span = edge_u1 - edge_u0
    if span <= 1.0:
        return None
    value_m = span * abs(pixel_m)
    error_m = error_px * abs(pixel_m)
    raw_path: Path | None = None
    if out_dir is not None:
        raw_path = out_dir / "measure_raw.json"
        raw_path.write_text(raw, encoding="utf-8")
    if operator is not None:
        operator.confirm_length(
            edge_u0=edge_u0,
            edge_u1=edge_u1,
            error_px=error_px,
            value_m=value_m,
            error_m=error_m,
            raw_path=raw_path,
        )
    margin = 8.0
    return {
        "estimator": "vision_measure",
        "axis": "u",
        "pixel_m": float(pixel_m),
        "mag": float(mag),
        "span_px": span,
        "sigma_px": error_px,
        "tolerance_px": tolerance_px(tolerance, span),
        "clipped": edge_u0 < margin or edge_u1 > (width - margin),
        "filled": False,
        "frame": frame,
        "value": value_m,
        "error_m": error_m,
        "edge_u0": edge_u0,
        "edge_u1": edge_u1,
        "note": str(parsed.get("note") or ""),
        "frame_width_px": width,
        "frame_height_px": height,
    }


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
    An attached operator log forces submit off and can stop the run before a
    vision call is sent or before its detections are used.
    """
    cfg = config or StagedHuntConfig()
    op = cfg.operator
    if op is not None:
        submit = False
        session = LoggingSession(session, op, cfg.out_dir)
    try:
        return _run_staged_hunt_body(
            session,
            config=cfg,
            vision=vision,
            logger=logger,
            schema=schema,
            submit=submit,
        )
    except OperatorStop:
        phase = op.phase if op is not None else "stop"
        if op is not None:
            op.write(
                "stop",
                phase,
                "operator-refused submit was not called; session left open",
            )
        return _result(
            ok=False,
            error="operator-refused",
            stages=[],
            usage={},
            conversions=[],
            session=session,
            config=cfg,
            submitted=False,
        )


def _run_staged_hunt_body(
    session: _HuntSession,
    *,
    config: StagedHuntConfig | None = None,
    vision: VisionFn | None = None,
    logger: TraceLogger | None = None,
    schema: Mapping[str, Any] | None = None,
    submit: bool = False,
) -> dict[str, Any]:
    cfg = config or StagedHuntConfig()
    if cfg.operator is not None:
        submit = False
    log = logger or TraceLogger(also_stdout=False)
    attach_trace = getattr(session, "attach_trace", None)
    if callable(attach_trace):
        attach_trace(log)
    if vision is None:
        raise ValueError("vision backend required (live_claude_vision or mock_planted_vision)")

    op = cfg.operator

    def _arm(phase: str, frame_name: str | None = None) -> None:
        if op is not None:
            op.arm(phase, frame_name)

    def _fit(
        gray: np.ndarray,
        *,
        axis: str,
        pixel_m: float,
        mag: float,
        phase: str,
    ) -> EdgeFit | None:
        fit = fit_edges(gray, axis=axis, pixel_m=pixel_m, mag=mag)
        if op is not None and fit is not None:
            op.write(
                "fit",
                phase,
                f"span_px={fit.span_px:.4g} value_m={fit.value_m:.6e} "
                f"error_m={fit.error_m():.6e}",
            )
        return fit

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

    # Unetched only: coarse map, mid zoom, fine edge fit. Other tasks stay on
    # the single estimate loop. Set before search so a partial film is not kept.
    square_zoom = cfg.task_id == "try-hunt-patch-unetched"
    # Missing-film square. Grid on a miss. No specimen turn. The answer is
    # the box centre, not the bright pillar mass.
    etched_locate = cfg.task_id == "try-hunt-patch-etched"
    zoom_mags: dict[str, float] = {}
    zoom_pixels: dict[str, float] = {}

    # --- Stage 1: recover ---
    _arm("start", "start.png")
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

    # --- Stage 2: search (wide field, stop at the first kept class) ---
    contract = contract_for(cfg.task_id)
    task_spec = get_task(cfg.task_id)
    tolerance = float(task_spec.max_error)
    m = _start_meter(session, "search")
    m.notes = {"bucket": "search"}
    best: dict[str, Any] | None = None
    search_fail = ""
    try:
        _within()
        cx0, cy0 = _stage_now()
        session.set(
            mag=float(cfg.coarse_mag),
            detector=cfg.detector,
            hv=float(cfg.hv),
            dwell=float(cfg.dwell_s),
            stageX=cx0,
            stageY=cy0,
        )
        _arm("start", "start.png")
        img0, ro0 = session.acquire()
        hfw0 = float(ro0.get("hfw") or (0.127 / max(float(cfg.coarse_mag), 1.0)))
        h0, w0 = int(np.asarray(img0).shape[0]), int(np.asarray(img0).shape[1])
        vfw0 = hfw0 * h0 / max(w0, 1)
        if cfg.coarse_coverage and limits is not None:
            grid_mode = "coverage"
            grid = plan_coverage_grid(
                limits,
                hfw=hfw0,
                vfw=vfw0,
                overlap=float(cfg.coarse_overlap),
                near=(cx0, cy0),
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
        # One BSE pass only when an ETD search never put a metal bridge in frame.
        detectors = [str(cfg.detector)]
        if cfg.task_id == "try-hunt-track-short" and str(cfg.detector) != "bse":
            detectors.append("bse")

        def _focus_local() -> None:
            """Park focus with the local cross-gradient score. No vision call."""
            controls = dict(session.get_controls())
            focus0 = float(controls.get("focus") or controls.get("wd") or 0.011)
            best_focus, best_score, best_sigma = focus0, 0.0, 0.0
            scored = False

            def _score(focus: float) -> tuple[float, float]:
                session.set(focus=float(focus))
                _arm("focus", "focus_probe_a.png")
                frame_a, _ro_a = session.acquire()
                _arm("focus", "focus_probe_b.png")
                frame_b, _ro_b = session.acquire()
                return cross_gradient_energy(frame_a, frame_b)

            for focus in (focus0, focus0 + _FOCUS_COARSE_STEP_M, focus0 - _FOCUS_COARSE_STEP_M):
                try:
                    _within()
                except RuntimeError:
                    break
                score, sigma = _score(focus)
                if not scored or score > best_score + DEFAULT_GAIN_SIGMA * math.hypot(sigma, best_sigma):
                    best_focus, best_score, best_sigma = focus, score, sigma
                    scored = True
            session.set(focus=float(best_focus))
            if op is not None:
                op.write(
                    "focus",
                    "focus",
                    f"local score={best_score:.6g} sigma={best_sigma:.6g} focus={best_focus:.6g}",
                )

        def _prepared_gray(ro_hint: Mapping[str, Any]) -> tuple[np.ndarray, dict[str, Any]]:
            """Median of a short stack at the parked focus. This is the vision frame."""
            frames: list[np.ndarray] = []
            ro: dict[str, Any] = dict(ro_hint)
            for i in range(3):
                _arm("denoise", f"denoise_{i:02d}.png")
                frame, got = session.acquire()
                frames.append(np.asarray(frame))
                ro = dict(got)
            return destripe_rows(combine_stack(frames, "median")), ro

        def _vision_at(
            *,
            stage_x: float,
            stage_y: float,
            mag: float,
            detector: str,
            phase: str,
            frame_name: str,
            cell: int,
        ) -> tuple[dict[str, Any] | None, int]:
            """Focus and denoise at one stage pose, then one vision call. Returns (hit, n_raw)."""
            session.set(
                stageX=float(stage_x),
                stageY=float(stage_y),
                mag=float(mag),
                detector=detector,
            )
            _focus_local()
            gray, ro = _prepared_gray({})
            sx, sy = _stage_now(ro)
            if out_dir is not None:
                save_png16(out_dir / frame_name, gray)
            _arm(phase, frame_name)
            if op is not None:
                png = (out_dir / frame_name) if out_dir is not None else None
                op.log_acquire(gray, ro, dict(session.get_controls()), png)
            assert_untilted_for_geometry(session.get_controls())
            h, w = int(gray.shape[0]), int(gray.shape[1])
            pixel = float(ro.get("pixel") or (float(ro.get("hfw", hfw0)) / max(w, 1)))
            spec = LocatePromptSpec(
                task_id=cfg.task_id,
                briefing=cfg.briefing,
                width_px=w,
                height_px=h,
                detectors=(detector,),
                mag=float(ro.get("mag") or mag),
                hfw_m=float(ro.get("hfw", hfw0)),
                pixel_m=pixel,
                stage_x_m=sx,
                stage_y_m=sy,
            )
            _hits, _filtered, raw_convs, usage_total_box, _raw, _retry = (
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
                    apply_max_radius=False,
                    conv_extra={"prompt_version": LOCATE_PROMPT_VERSION, "cell": cell},
                    out_path=(out_dir / f"{Path(frame_name).stem}_raw.json") if out_dir else None,
                    usage_total=usage_total,
                    event_extra={"cell": cell, "stage": [sx, sy], "detector": detector},
                    limits=limits,
                )
            )
            usage_total.clear()
            usage_total.update(usage_total_box)
            chosen = choose_unetched_search_hit(raw_convs, width=w, height=h)
            if chosen is not None:
                chosen["search_pixel"] = pixel
            return chosen, len(raw_convs)

        def _search_pass(detector: str) -> dict[str, Any] | None:
            def _confirm_etched_texture(
                chosen: dict[str, Any],
                readouts: Mapping[str, Any],
                pixel_m: float,
                width: int,
                height: int,
                cell: int,
            ) -> dict[str, Any] | None:
                """Raise mag until the hole is ≥15 px and still the box.

                A failed re-read is a miss. The aim is never half the frame.
                """
                current: dict[str, Any] | None = chosen
                pixel_now = float(pixel_m)
                width_now, height_now = int(width), int(height)
                ro_now = dict(readouts)
                texture_checked = False
                for step in range(2):
                    if current is None:
                        return None
                    span = 2.0 * float(current.get("radius_px") or 0.0)
                    mag_now = float(ro_now.get("mag") or cfg.coarse_mag)
                    if not etched_may_raise_mag(span, texture_checked=texture_checked):
                        break
                    aimed = etched_verify_mag(
                        mag=mag_now,
                        span_px=span,
                        texture_checked=texture_checked,
                    )
                    if (
                        aimed is None
                        or abs(float(aimed) - mag_now) / max(mag_now, 1.0) < 0.05
                    ):
                        break
                    dx, dy = stage_delta_to_centre(
                        float(current.get("u") or 0.0),
                        float(current.get("v") or 0.0),
                        pixel=pixel_now,
                        width=width_now,
                        height=height_now,
                    )
                    sx0, sy0 = _stage_now(ro_now)
                    _slew(sx0 + dx, sy0 + dy, phase="centre")
                    session.set(mag=float(aimed), dwell=float(cfg.dwell_s))
                    name = f"verify_{cell:02d}_{step}.png"
                    _arm(f"coarse-cell-{cell}", name)
                    frame_v, ro_v = session.acquire()
                    gray_v = np.asarray(frame_v)
                    ro_now = dict(ro_v)
                    if out_dir is not None:
                        save_png16(out_dir / name, gray_v)
                    sx1, sy1 = _stage_now(ro_now)
                    height_now, width_now = int(gray_v.shape[0]), int(gray_v.shape[1])
                    pixel_now = float(
                        ro_now.get("pixel")
                        or (float(ro_now.get("hfw", hfw0)) / max(width_now, 1))
                    )
                    spec_v = LocatePromptSpec(
                        task_id=cfg.task_id,
                        briefing=cfg.briefing,
                        width_px=width_now,
                        height_px=height_now,
                        detectors=(detector,),
                        mag=float(ro_now.get("mag") or aimed),
                        hfw_m=float(ro_now.get("hfw", hfw0)),
                        pixel_m=pixel_now,
                        stage_x_m=sx1,
                        stage_y_m=sy1,
                    )
                    _hits_v, _filtered_v, raw_v, usage_v, _raw_v, _retry_v = (
                        _locate_filtered_with_retry(
                            gray=gray_v,
                            spec=spec_v,
                            readouts=ro_now,
                            vision=vision,
                            cfg=cfg,
                            log=log,
                            session=session,
                            phase="vision_coarse",
                            stage_x=sx1,
                            stage_y=sy1,
                            pixel=pixel_now,
                            width=width_now,
                            height=height_now,
                            pose=session.get_controls(),
                            apply_max_radius=False,
                            conv_extra={
                                "prompt_version": LOCATE_PROMPT_VERSION,
                                "cell": cell,
                            },
                            out_path=(out_dir / f"{Path(name).stem}_raw.json") if out_dir else None,
                            usage_total=usage_total,
                            event_extra={
                                "cell": cell,
                                "stage": [sx1, sy1],
                                "detector": detector,
                            },
                            limits=limits,
                        )
                    )
                    usage_total.clear()
                    usage_total.update(usage_v)
                    conversions.extend(raw_v)
                    texture_checked = True
                    current = choose_etched_verify_hit(
                        raw_v, width=width_now, height=height_now
                    )
                    if current is None:
                        return None
                    current["search_pixel"] = pixel_now
                return current

            found: dict[str, Any] | None = None
            for i, (gx, gy) in enumerate(grid):
                try:
                    _within()
                except RuntimeError as exc:
                    m.notes["soft_stop"] = str(exc)
                    break
                # One fast frame. A stack here does not change the slew target.
                _arm(f"coarse-cell-{i}", f"coarse_{i:02d}.png")
                session.set(
                    stageX=float(gx),
                    stageY=float(gy),
                    mag=float(cfg.coarse_mag),
                    detector=detector,
                )
                frame, ro = session.acquire()
                gray = np.asarray(frame)
                sx, sy = _stage_now(ro)
                if out_dir is not None:
                    save_png16(out_dir / f"coarse_{i:02d}.png", gray)
                assert_untilted_for_geometry(session.get_controls())
                h, w = int(gray.shape[0]), int(gray.shape[1])
                pixel = float(
                    ro.get("pixel") or (float(ro.get("hfw", hfw0)) / max(w, 1))
                )
                spec = LocatePromptSpec(
                    task_id=cfg.task_id,
                    briefing=cfg.briefing,
                    width_px=w,
                    height_px=h,
                    detectors=(detector,),
                    mag=float(cfg.coarse_mag),
                    hfw_m=float(ro.get("hfw", hfw0)),
                    pixel_m=pixel,
                    stage_x_m=sx,
                    stage_y_m=sy,
                )
                _hits, filtered, raw_convs, usage_total_box, _raw, _retry = (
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
                        apply_max_radius=False,
                        conv_extra={
                            "prompt_version": LOCATE_PROMPT_VERSION,
                            "cell": i,
                        },
                        out_path=(out_dir / f"coarse_{i:02d}_raw.json") if out_dir else None,
                        usage_total=usage_total,
                        event_extra={"cell": i, "stage": [sx, sy], "detector": detector},
                        limits=limits,
                    )
                )
                usage_total.clear()
                usage_total.update(usage_total_box)
                conversions.extend(raw_convs)
                if square_zoom or etched_locate:
                    chosen = choose_unetched_search_hit(raw_convs, width=w, height=h)
                    if etched_locate and chosen is not None:
                        chosen = _confirm_etched_texture(chosen, ro, pixel, w, h, i)
                    if chosen is not None:
                        found = chosen
                        found["search_pixel"] = float(chosen.get("search_pixel") or pixel)
                        found["framed"] = True
                        break
                    continue
                if filtered:
                    found = dict(filtered[0])
                    found["search_pixel"] = pixel
                    break
            return found

        def _park_contrast() -> None:
            park_contrast_down(session, _arm, op)

        def _context_accept(found: Mapping[str, Any]) -> bool:
            """Center, zoom out, focus, denoise, then let vision accept or hunt."""
            target = _pose_from_hit(found, cfg)
            if target is not None:
                _slew(float(target["x"]), float(target["y"]), phase="context")
            wide_mag = min(float(cfg.coarse_mag), _MAG_FLOOR)
            session.set(mag=float(wide_mag))
            _focus_local()
            _park_contrast()
            gray, ro = _prepared_gray({})
            if out_dir is not None:
                save_png16(out_dir / "context.png", gray)
            _arm("context", "context.png")
            if op is not None:
                png = (out_dir / "context.png") if out_dir is not None else None
                op.log_acquire(gray, ro, dict(session.get_controls()), png)
            verdict = _context_from_vision(
                gray,
                vision=vision,
                operator=op,
                model=str(cfg.model or DEFAULT_MODEL),
                out_dir=out_dir,
                found=found,
            )
            return verdict is not None

        if etched_locate:
            # Once, on whatever is already in the field. Contrast before
            # focus. Stigmation waits until the hole is centred.
            park_measure_cb(session, _arm, op)
            _focus_local()
            etched_align_aperture(session, arm=_arm, can_continue=_can_focus_step)
        for detector in detectors:
            if best is not None:
                break
            if square_zoom:
                # A locate hit is only a candidate. Context has to accept it
                # before any half-width measurement. A rejection keeps hunting.
                wide_mag = min(float(cfg.coarse_mag), _MAG_FLOOR)
                found, n_raw = _vision_at(
                    stage_x=cx0,
                    stage_y=cy0,
                    mag=wide_mag,
                    detector=detector,
                    phase="wide-search",
                    frame_name="wide_search.png",
                    cell=0,
                )
                rejected = False
                if found is not None:
                    if _context_accept(found):
                        best = found
                    else:
                        rejected = True
                        found = None
                if (
                    best is None
                    and not rejected
                    and found is None
                    and n_raw > 0
                    and wide_mag < float(cfg.coarse_mag) - 1.0
                ):
                    found, _n_zoom = _vision_at(
                        stage_x=cx0,
                        stage_y=cy0,
                        mag=float(cfg.coarse_mag),
                        detector=detector,
                        phase="zoom-search",
                        frame_name="zoom_search.png",
                        cell=0,
                    )
                    if found is not None and _context_accept(found):
                        best = found
                    else:
                        found = None
                if best is None:
                    # The passing hunts stop here. A specimen turn did not
                    # keep a square on the practice sample, and the stage
                    # map is wrong once rot moves. Put the stage back and
                    # let the next pose start.
                    session.set(stageX=float(cx0), stageY=float(cy0))
            else:
                best = _search_pass(detector)
        if best is None:
            search_fail = "search did not put the target class in frame"
        m.notes["n_cells"] = len(grid)
        m.notes["found"] = best is not None
    except RuntimeError as exc:
        m.notes["soft_stop"] = str(exc)
        search_fail = search_fail or str(exc)
    m.close(session)
    stages.append(m)

    proposed: dict[str, float] | None = None
    estimate_payload: dict[str, Any] | None = None
    measure_gray: np.ndarray | None = None
    square_ready: dict[str, Any] | None = None
    etched_pose: dict[str, Any] | None = None
    centre_extent: float | None = None
    centre_offset_m: float | None = None
    at_answer = False

    def _grab() -> tuple[np.ndarray, dict[str, Any]]:
        frame, ro = session.acquire()
        return np.asarray(frame), dict(ro)

    def _geom(gray: np.ndarray, ro: Mapping[str, Any]) -> tuple[int, int, float, float]:
        height, width = int(gray.shape[0]), int(gray.shape[1])
        mag = float(ro.get("mag") or session.get_controls().get("mag") or cfg.coarse_mag)
        pixel = float(
            ro.get("pixel")
            or (float(ro.get("hfw", 0.127 / max(mag, 1.0))) / max(width, 1))
        )
        return height, width, mag, pixel

    def _save_measure(gray: np.ndarray) -> str:
        name = "measure.png"
        if out_dir is not None:
            save_png16(out_dir / name, gray)
        return name

    if best is not None and not search_fail:
        # --- Coarse slew. The vision box is only the map. ---
        m = _start_meter(session, "coarse" if square_zoom else "centre")
        m.notes = {"bucket": "estimate"}
        coarse_fit: EdgeFit | None = None
        coarse_hw: tuple[int, int] | None = None
        rotation_base = 0.0
        try:
            _within()
            if square_zoom and best.get("rotation_hunt"):
                # The feature came in by turning. Do not slew it back out.
                rotation_base = float(best.get("rot") or 0.0)
                span = float(best.get("span_px") or 0.0)
                span_w = int(best.get("width_px") or 1024)
                span_h = int(best.get("height_px") or 768)
                mag_now = float(session.get_controls().get("mag") or cfg.coarse_mag)
                aimed = mag_for_square_frame(
                    mag=mag_now,
                    span_px=span,
                    width=span_w,
                    height=span_h,
                )
                # Below the floor the twin clamps back to 100. Leave the mag.
                if aimed is not None and span > 1.0 and float(aimed) >= _MAG_FLOOR:
                    session.set(mag=float(aimed))
                _arm("coarse-zoom", "coarse_zoom.png")
                gray, ro = _grab()
                height, width, mag, pixel = _geom(gray, ro)
                coarse_fit = _choose_span_fit(
                    _normal_fits(
                        gray, normal=rotation_base, pixel_m=pixel, mag=mag
                    ),
                    span if span > 1.0 else None,
                )
                zoom_mags["coarse"] = mag
                zoom_pixels["coarse"] = pixel
                coarse_hw = (height, width)
                m.notes.update(
                    {
                        "rotation_hunt": True,
                        "rot": rotation_base,
                        "mag": mag,
                        "pixel_m": pixel,
                        "span_px": None if coarse_fit is None else coarse_fit.span_px,
                    }
                )
                if out_dir is not None:
                    save_png16(out_dir / "coarse_zoom.png", gray)
            else:
                target = _pose_from_hit(best, cfg)
                reached = False
                if target is not None:
                    reached = _slew(
                        target["x"], target["y"], phase="coarse" if square_zoom else "centre"
                    )
                if square_zoom:
                    # The wide field only finds the square. The edge fit starts at
                    # search magnification, where the square is large enough to fit.
                    held_mag = float(session.get_controls().get("mag") or 0.0)
                    if held_mag + 1.0 < float(cfg.coarse_mag):
                        _arm("coarse-zoom", "coarse_zoom.png")
                        session.set(mag=float(cfg.coarse_mag))
                _arm("coarse-zoom" if square_zoom else "centre", "coarse_zoom.png")
                gray, ro = _grab()
                height, width, mag, pixel = _geom(gray, ro)
                if square_zoom:
                    # Vertical edges of the film, not the bright pillar field.
                    coarse_fit = _fit(
                        gray,
                        axis=length_axis(cfg.task_id),
                        pixel_m=pixel,
                        mag=mag,
                        phase="coarse-zoom",
                    )
                    zoom_mags["coarse"] = mag
                    zoom_pixels["coarse"] = pixel
                    coarse_hw = (height, width)
                    m.notes.update(
                        {
                            "reached": reached,
                            "mag": mag,
                            "pixel_m": pixel,
                            "span_px": None if coarse_fit is None else coarse_fit.span_px,
                        }
                    )
                    if out_dir is not None:
                        save_png16(out_dir / "coarse_zoom.png", gray)
                elif etched_locate:
                    # Centring is the square's distance from the image centre
                    # on this frame. The stage command is not that distance.
                    park_measure_cb(session, _arm, op)

                    def _read_square(
                        frame: np.ndarray, readouts: Mapping[str, Any], frame_name: str
                    ) -> tuple[dict[str, Any] | None, int, int, float, float]:
                        fh, fw, fmag, fpixel = _geom(frame, readouts)
                        fsx, fsy = _stage_now(readouts)
                        spec = LocatePromptSpec(
                            task_id=cfg.task_id,
                            briefing=cfg.briefing,
                            width_px=fw,
                            height_px=fh,
                            detectors=(str(cfg.detector),),
                            mag=fmag,
                            hfw_m=float(readouts.get("hfw") or (0.127 / max(fmag, 1.0))),
                            pixel_m=fpixel,
                            stage_x_m=fsx,
                            stage_y_m=fsy,
                        )
                        _hits, _filtered, raw_convs, usage_box, _raw, _retry = (
                            _locate_filtered_with_retry(
                                gray=frame,
                                spec=spec,
                                readouts=readouts,
                                vision=vision,
                                cfg=cfg,
                                log=log,
                                session=session,
                                phase="vision_coarse",
                                stage_x=fsx,
                                stage_y=fsy,
                                pixel=fpixel,
                                width=fw,
                                height=fh,
                                pose=session.get_controls(),
                                apply_max_radius=False,
                                conv_extra={"prompt_version": LOCATE_PROMPT_VERSION},
                                out_path=(out_dir / f"{Path(frame_name).stem}_raw.json")
                                if out_dir
                                else None,
                                usage_total=usage_total,
                                event_extra={"stage": [fsx, fsy], "detector": str(cfg.detector)},
                                limits=limits,
                            )
                        )
                        usage_total.clear()
                        usage_total.update(usage_box)
                        box = choose_unetched_search_hit(raw_convs, width=fw, height=fh)
                        return box, fh, fw, fmag, fpixel

                    def _box_offset(
                        box: Mapping[str, Any] | None, fw: int, fh: int, fpixel: float
                    ) -> tuple[float, float] | None:
                        if box is None:
                            return None
                        measured = etched_answer_from_square(
                            box, width=fw, height=fh, pixel_m=fpixel
                        )
                        if measured is None:
                            return None
                        return float(measured["offset_m"]), float(measured["span_px"])

                    def _correct_once(
                        frame: np.ndarray,
                        readouts: dict[str, Any],
                        box: Mapping[str, Any],
                        fw: int,
                        fh: int,
                        fpixel: float,
                        frame_name: str,
                    ) -> tuple[np.ndarray, dict[str, Any], dict[str, Any] | None, int, int, float, float]:
                        fsx, fsy = _stage_now(readouts)
                        dx, dy = stage_delta_to_centre(
                            float(box["u"]),
                            float(box["v"]),
                            pixel=fpixel,
                            width=fw,
                            height=fh,
                        )
                        _slew(fsx + dx, fsy + dy, phase="centre")
                        _arm("centre", frame_name)
                        grabbed, got = _grab()
                        again, nfh, nfw, nmag, npixel = _read_square(grabbed, got, frame_name)
                        return grabbed, got, again, nfh, nfw, nmag, npixel

                    chosen, height, width, mag, pixel = _read_square(
                        gray, ro, "coarse_zoom.png"
                    )
                    measured_box = _box_offset(chosen, width, height, pixel)
                    if (
                        chosen is not None
                        and measured_box is not None
                        and not etched_may_zoom(measured_box[0], tolerance)
                    ):
                        gray, ro, chosen, height, width, mag, pixel = _correct_once(
                            gray, ro, chosen, width, height, pixel, "centre_recentre.png"
                        )
                        reached = True
                        measured_box = _box_offset(chosen, width, height, pixel)
                    # Size and texture were checked in search. Sharpen only
                    # a hole that is already inside 3 µm and at least 15 px.
                    if (
                        chosen is not None
                        and measured_box is not None
                        and etched_may_zoom(measured_box[0], tolerance)
                        and measured_box[1] >= LOCATE_MIN_EXTENT_PX
                    ):
                        _arm("focus", "etched_focus.png")
                        etched_finish_sharp(
                            session,
                            dwell_s=float(cfg.dwell_s),
                            logger=log,
                            can_continue=_can_focus_step,
                        )
                        _arm("centre", "centre_sharp.png")
                        gray, ro = _grab()
                        chosen, height, width, mag, pixel = _read_square(
                            gray, ro, "centre_sharp.png"
                        )
                        measured_box = _box_offset(chosen, width, height, pixel)
                        if (
                            chosen is not None
                            and measured_box is not None
                            and not etched_may_zoom(measured_box[0], tolerance)
                        ):
                            gray, ro, chosen, height, width, mag, pixel = _correct_once(
                                gray,
                                ro,
                                chosen,
                                width,
                                height,
                                pixel,
                                "centre_after_focus.png",
                            )
                            measured_box = _box_offset(chosen, width, height, pixel)
                    sx, sy = _stage_now(ro)
                    if measured_box is None:
                        centre_offset_m = None
                        centre_extent = None
                        span = 0.0
                    else:
                        centre_offset_m, span = measured_box
                        centre_extent = span if span > 1.0 else None
                    etched_pose = {
                        "x": float(sx),
                        "y": float(sy),
                        "extent_px": float(span),
                        "offset_m": None if centre_offset_m is None else float(centre_offset_m),
                        "pixel": float(pixel),
                        "framed": chosen is not None,
                    }
                    m.notes.update(
                        {
                            "reached": reached,
                            "estimator": "etched_square",
                            "offset_m": centre_offset_m,
                            "extent_px": centre_extent,
                            "mag": mag,
                            "pixel_m": pixel,
                        }
                    )
                    if out_dir is not None:
                        save_png16(out_dir / "coarse_zoom.png", gray)
                else:
                    observed = feature_centre_and_extent(gray)
                    if observed is not None:
                        u_c, v_c, centre_extent = observed
                        centre_offset_m = (
                            math.hypot(u_c - width / 2.0, v_c - height / 2.0) * pixel
                        )
                        off_px = math.hypot(u_c - width / 2.0, v_c - height / 2.0)
                        needs_slew = (
                            centre_offset_m > tolerance
                            if contract == "locate"
                            else off_px > 8.0
                        )
                        if needs_slew and _can_focus_step():
                            sx, sy = _stage_now(ro)
                            dx, dy = stage_delta_to_centre(
                                u_c, v_c, pixel=pixel, width=width, height=height
                            )
                            reached = _slew(sx + dx, sy + dy, phase="centre")
                            _arm("centre", "centre_recentre.png")
                            gray, ro = _grab()
                            observed = feature_centre_and_extent(gray)
                            if observed is not None:
                                u_c, v_c, centre_extent = observed
                                height, width, _mag, pixel = _geom(gray, ro)
                                centre_offset_m = (
                                    math.hypot(u_c - width / 2.0, v_c - height / 2.0) * pixel
                                )
                    m.notes.update(
                        {
                            "reached": reached,
                            "offset_m": centre_offset_m,
                            "extent_px": centre_extent,
                        }
                    )
        except RuntimeError as exc:
            m.notes["soft_stop"] = str(exc)
        m.close(session)
        stages.append(m)

        if square_zoom:
            def _recentre_on_edges(
                gray: np.ndarray, ro: dict[str, Any]
            ) -> tuple[np.ndarray, dict[str, Any], EdgeFit | None]:
                height, width, mag, pixel = _geom(gray, ro)
                fit = _fit(
                    gray,
                    axis=length_axis(cfg.task_id),
                    pixel_m=pixel,
                    mag=mag,
                    phase=op.phase if op is not None else "zoom",
                )
                if fit is None or fit.clipped:
                    # A clipped pair's midpoint is not the square. Slewing on it
                    # walks the stage off the film.
                    return gray, ro, fit
                mid_u = 0.5 * (fit.edge_a + fit.edge_b)
                if abs(mid_u - width / 2.0) > 8.0:
                    sx, sy = _stage_now(ro)
                    dx, dy = stage_delta_to_centre(
                        mid_u, height / 2.0, pixel=pixel, width=width, height=height
                    )
                    _slew(sx + dx, sy + dy, phase="zoom")
                    _arm(
                        op.phase if op is not None else "zoom",
                        f"{op.phase if op is not None else 'zoom'}-recentre.png",
                    )
                    gray, ro = _grab()
                    _height, _width, mag, pixel = _geom(gray, ro)
                    fit = _fit(
                        gray,
                        axis=length_axis(cfg.task_id),
                        pixel_m=pixel,
                        mag=mag,
                        phase=op.phase if op is not None else "zoom",
                    )
                return gray, ro, fit

            def _zoom_to(name: str, new_mag: float, prev_pixel: float) -> tuple[np.ndarray, dict[str, Any], EdgeFit | None]:
                meter = _start_meter(session, name)
                meter.notes = {"bucket": "estimate"}
                frame, readouts, fit = np.zeros((1, 1)), {}, None
                try:
                    _within()
                    _arm(f"{name}-zoom", f"{name}_zoom.png")
                    session.set(mag=float(new_mag))
                    frame, readouts = _grab()
                    frame, readouts, fit = _recentre_on_edges(frame, readouts)
                    _h, _w, applied, pix = _geom(frame, readouts)
                    zoom_mags[name] = applied
                    zoom_pixels[name] = pix
                    meter.notes.update(
                        {
                            "mag": applied,
                            "pixel_m": pix,
                            "span_px": None if fit is None else fit.span_px,
                            "pixel_unchanged": pix >= prev_pixel * 0.98,
                        }
                    )
                    if out_dir is not None:
                        save_png16(out_dir / f"{name}_zoom.png", frame)
                    log.event(
                        f"{name}_zoom",
                        {"mag": applied, "pixel_m": pix},
                        actions_used=session.actions_used,
                        time_s_used=session.time_s_used,
                    )
                except RuntimeError as exc:
                    meter.notes["soft_stop"] = str(exc)
                meter.close(session)
                stages.append(meter)
                return frame, readouts, fit

            coarse_mag = zoom_mags.get("coarse", float(cfg.coarse_mag))
            coarse_pixel = zoom_pixels.get("coarse", 1.0)
            held_mag = coarse_mag
            held_pixel = coarse_pixel
            held_fit = coarse_fit
            held_hw = coarse_hw
            # Stop once the span is about half the width, even if a neighbour
            # set the border flag. A clipped fit outside that band still doubles.
            # A rotation keep climbs this same ladder. A next mag below the
            # floor, while we are already there, cannot shrink a film edge.
            for name in ("mid", "fine", "fine", "fine"):
                nxt = next_square_mag(
                    mag=held_mag,
                    span_px=None if held_fit is None else held_fit.span_px,
                    clipped=bool(held_fit is not None and held_fit.clipped),
                    width=0 if held_hw is None else held_hw[1],
                    height=0 if held_hw is None else held_hw[0],
                )
                if nxt is None:
                    break
                if float(nxt) < _MAG_FLOOR and held_mag <= _MAG_FLOOR:
                    break
                if abs(nxt - held_mag) / max(held_mag, 1.0) < 0.05:
                    break
                gray, _ro, held_fit = _zoom_to(name, nxt, held_pixel)
                held_mag = zoom_mags.get(name, nxt)
                held_pixel = zoom_pixels.get(name, held_pixel)
                if gray.ndim == 2:
                    held_hw = (int(gray.shape[0]), int(gray.shape[1]))

            # Context already accepted this square. Three repeats of this pose
            # are sent together. They are not median-stacked.
            # A span still outside 40–60% of the width is not a measurement
            # frame. Do not spend the three scan rotations on it.
            angles = tuple(cfg.srot_angles)
            if best.get("rotation_hunt") and not angles:
                angles = SROT_MEASURE_RAD
            span_now = None if held_fit is None else float(held_fit.span_px)
            width_now = 0 if held_hw is None else int(held_hw[1])
            skip_rotations = bool(angles) and not span_in_half_width(span_now, width_now)
            length = None
            if not skip_rotations:
                park_measure_cb(session, _arm, op)
                if cfg.manual_focus:
                    park_fine_focus(session, _arm, op)
                _arm("contrast", "contrast.png")
                probe, probe_ro = session.acquire()
                if _contrast_quality(probe) > 0.0 and not best.get("rotation_hunt"):
                    probe, probe_ro, _fit = _recentre_on_edges(probe, probe_ro)
            if not skip_rotations and angles:
                length = measure_at_scan_rotations(
                    session,
                    angles=angles,
                    grab=_grab,
                    arm=_arm,
                    geom=_geom,
                    tolerance=tolerance,
                    base_angle=rotation_base,
                )
                problem = length_measure_problem(length)
                if problem == "fill" and isinstance(length, Mapping):
                    mag_now = float(length.get("mag") or held_mag)
                    nxt = next_square_mag(
                        mag=mag_now,
                        span_px=float(length.get("span_px") or 0.0),
                        clipped=False,
                        width=int(length.get("frame_width_px") or 0),
                        height=int(length.get("frame_height_px") or 0),
                    )
                    if (
                        nxt is not None
                        and abs(float(nxt) - mag_now) / max(mag_now, 1.0) >= 0.05
                    ):
                        _zoom_to(
                            "fine",
                            float(nxt),
                            float(length.get("pixel_m") or held_pixel),
                        )
                        length = measure_at_scan_rotations(
                            session,
                            angles=angles,
                            grab=_grab,
                            arm=_arm,
                            geom=_geom,
                            tolerance=tolerance,
                            base_angle=rotation_base,
                        )
                elif problem == "scatter":
                    again = measure_at_scan_rotations(
                        session,
                        angles=angles,
                        grab=_grab,
                        arm=_arm,
                        geom=_geom,
                        tolerance=tolerance,
                        base_angle=rotation_base,
                    )
                    if again is not None:
                        length = again
                median = probe
                last_ro = probe_ro
                prepared_name = "srot_span"
            elif not skip_rotations:
                repeats: list[np.ndarray] = []
                for index in range(3):
                    _arm("repeat", f"fine_zoom_{index:02d}.png")
                    shot, last_ro = _grab()
                    repeats.append(np.asarray(shot))
                median = repeats[0]
                prepared_name = "fine_zoom_00.png"
                if op is not None:
                    op.arm("measure", prepared_name)
                    op.confirm_frames(
                        [
                            (out_dir / f"fine_zoom_{index:02d}.png")
                            if out_dir is not None
                            else Path(f"fine_zoom_{index:02d}.png")
                            for index in range(3)
                        ]
                    )
                _h, _w, mag, pixel = _geom(median, last_ro)
                length = _square_length_from_vision(
                    median,
                    pixel_m=pixel,
                    mag=mag,
                    tolerance=tolerance,
                    vision=vision,
                    operator=op,
                    model=str(cfg.model or DEFAULT_MODEL),
                    out_dir=out_dir,
                    frame=prepared_name,
                    frames=repeats,
                )
            if length is not None:
                length["zoom_mags"] = dict(zoom_mags)
                length["zoom_pixels"] = dict(zoom_pixels)
                square_ready = {
                    "gray": median,
                    "ro": last_ro,
                    "frame": prepared_name,
                    "value_m": float(length["value"]),
                    "estimate": length,
                }

        # The square path already fine-focused. This climb is the other tasks.
        if cfg.manual_focus and not square_zoom and not etched_locate:
            m = _start_meter(session, "focus")
            m.notes = {"bucket": "estimate"}
            try:
                controls0 = dict(session.get_controls())
                wd = float(controls0.get("wd") or controls0.get("focus") or 0.0112)
                focus0 = float(controls0.get("focus") or wd)
                stig_x = float(controls0.get("stigX") or 0.0)
                stig_y = float(controls0.get("stigY") or 0.0)
                writes = 0
                gain = float(DEFAULT_GAIN_SIGMA)

                focus_n = 0

                def _score_here() -> tuple[float, float]:
                    nonlocal focus_n
                    _arm("focus", f"focus_{focus_n:02d}.png")
                    focus_n += 1
                    frame_a, _ro_a = session.acquire()
                    _arm("focus", f"focus_{focus_n:02d}.png")
                    focus_n += 1
                    frame_b, _ro_b = session.acquire()
                    return cross_gradient_energy(frame_a, frame_b)

                def _try_focus(focus: float, sx: float, sy: float) -> tuple[float, float]:
                    nonlocal writes
                    if not _can_focus_step() or writes >= _FOCUS_MAX_WRITES:
                        return best_score, best_sigma
                    session.set(focus=float(focus), stigX=float(sx), stigY=float(sy))
                    writes += 1
                    score, sigma = _score_here()
                    log.event(
                        "focus_sweep",
                        {
                            "focus": float(focus),
                            "stigX": float(sx),
                            "stigY": float(sy),
                            "score": score,
                            "sigma": sigma,
                        },
                        actions_used=session.actions_used,
                        time_s_used=session.time_s_used,
                    )
                    return score, sigma

                best_score, best_sigma = _score_here()
                best_focus = focus0
                peaked = False
                n_coarse = int(round((2.0 * _FOCUS_COARSE_HALF_M) / _FOCUS_COARSE_STEP_M)) + 1
                for i in range(n_coarse):
                    if writes >= _FOCUS_MAX_WRITES or not _can_focus_step():
                        break
                    focus = (wd - _FOCUS_COARSE_HALF_M) + i * _FOCUS_COARSE_STEP_M
                    score, sigma = _try_focus(focus, stig_x, stig_y)
                    margin = gain * math.hypot(sigma, best_sigma)
                    if score > best_score + margin:
                        best_focus, best_score, best_sigma = focus, score, sigma
                        peaked = True
                    elif square_zoom:
                        # The square is already framed. Another focus write scans
                        # long enough for charge drift to walk it out of the frame.
                        break
                    elif peaked and score < best_score - margin:
                        break
                if not square_zoom:
                    for delta in (_FOCUS_FINE_STEP_M, -_FOCUS_FINE_STEP_M):
                        if writes >= _FOCUS_MAX_WRITES or not _can_focus_step():
                            break
                        score, sigma = _try_focus(best_focus + delta, stig_x, stig_y)
                        margin = gain * math.hypot(sigma, best_sigma)
                        if score > best_score + margin:
                            best_focus = best_focus + delta
                            best_score, best_sigma = score, sigma
                session.set(focus=float(best_focus), stigX=float(stig_x), stigY=float(stig_y))
                focus_notes["climb"] = {
                    "peak_focus": best_focus,
                    "best_score": best_score,
                    "n_writes": writes,
                    "moved": abs(best_focus - focus0) > 1.0e-6,
                }
                # One step to either side, outside the climb cap. Stop if neither gains.
                side_better = False
                side_scores: list[dict[str, float]] = []
                if not square_zoom:
                    for delta in (float(cfg.focus_check_m), -float(cfg.focus_check_m)):
                        if not _can_focus_step():
                            break
                        session.set(focus=float(best_focus + delta))
                        score, sigma = _score_here()
                        side_scores.append({"delta": delta, "score": score, "sigma": sigma})
                        margin = gain * math.hypot(sigma, best_sigma)
                        if score > best_score + margin:
                            side_better = True
                    for delta in (_STIG_STEP, -_STIG_STEP):
                        if not _can_focus_step():
                            break
                        session.set(stigX=float(stig_x + delta))
                        score, sigma = _score_here()
                        margin = gain * math.hypot(sigma, best_sigma)
                        if score > best_score + margin:
                            stig_x = stig_x + delta
                            best_score, best_sigma = score, sigma
                            break
                    session.set(focus=float(best_focus), stigX=float(stig_x), stigY=float(stig_y))
                sharp_notes["focus_check"] = side_scores
                sharp_notes["focus_at_peak"] = not side_better
                m.notes["focus"] = focus_notes["climb"]
            except RuntimeError as exc:
                m.notes["soft_stop"] = str(exc)
            m.close(session)
            stages.append(m)

        # --- Acquire the measure frame (long dwell, one frame) ---
        # The square path already prepared this frame. Do not raise dwell
        # or scale contrast; that washout is the rejected 5 µs recipe.
        m = _start_meter(session, "acquire")
        m.notes = {"bucket": "estimate"}
        try:
            _within()
            frame_name = "measure.png"
            if square_ready is not None:
                measure_gray = square_ready["gray"]
                measure_ro = dict(square_ready["ro"])
                frame_name = str(square_ready["frame"])
                m.notes["prepared"] = True
            elif not square_zoom and not etched_locate:
                session.set(dwell=float(MEASURE_DWELL_S))
                _arm("measure", "measure.png")
                measure_gray, measure_ro = _grab()
                frame_name = _save_measure(measure_gray)
                m.notes["dwell_s"] = float(MEASURE_DWELL_S)
            else:
                m.notes["prepared"] = False
            m.notes["frame"] = frame_name
        except RuntimeError as exc:
            m.notes["soft_stop"] = str(exc)
            measure_ro = {}
        m.close(session)
        stages.append(m)

        # --- Estimate: mag / slew / one short stack, then stop ---
        m = _start_meter(session, "estimate")
        m.notes = {"bucket": "estimate"}
        try:
            _within()
            if measure_gray is None and not square_zoom:
                _arm("measure", "measure.png")
                measure_gray, measure_ro = _grab()
                frame_name = _save_measure(measure_gray)
            elif measure_gray is not None:
                frame_name = str(square_ready["frame"]) if square_ready is not None else "measure.png"

            def _set_mag(new_mag: float) -> float:
                session.set(mag=float(new_mag), dwell=float(MEASURE_DWELL_S))
                applied = float(session.get_controls().get("mag") or new_mag)
                return applied

            def _maybe_recentre(u_feat: float, v_feat: float, gray: np.ndarray, ro: Mapping[str, Any]) -> tuple[np.ndarray, dict[str, Any]]:
                height, width, _mag, pixel = _geom(gray, ro)
                if math.hypot(u_feat - width / 2.0, v_feat - height / 2.0) <= 8.0:
                    return gray, dict(ro)
                sx, sy = _stage_now(ro)
                dx, dy = stage_delta_to_centre(
                    u_feat, v_feat, pixel=pixel, width=width, height=height
                )
                _slew(sx + dx, sy + dy, phase="estimate")
                _arm("measure", "estimate_recentre.png")
                grabbed, readouts = _grab()
                return grabbed, readouts

            stacked = False
            if contract == "locate" and etched_locate:
                # Stay on the square we already framed. One pixel is the error.
                if etched_pose is not None:
                    sx, sy = _stage_now()
                    pixel = float(etched_pose.get("pixel") or 0.0)
                    centre_extent = float(etched_pose.get("extent_px") or 0.0)
                    raw_offset = etched_pose.get("offset_m")
                    centre_offset_m = None if raw_offset is None else float(raw_offset)
                    proposed = {"x": float(sx), "y": float(sy)}
                    at_answer = True
                    estimate_payload = {
                        "estimator": "etched_square",
                        "offset_m": centre_offset_m,
                        "extent_px": centre_extent,
                        "span_px": centre_extent,
                        "frame": frame_name,
                        "error_m": pixel,
                        "framed": True,
                    }
            elif contract == "locate":
                gray = measure_gray
                ro = measure_ro
                for _step in range(2):
                    observed = feature_centre_and_extent(gray)
                    height, width, mag, pixel = _geom(gray, ro)
                    if observed is None:
                        centre_extent = None
                        break
                    u_c, v_c, centre_extent = observed
                    centre_offset_m = math.hypot(u_c - width / 2.0, v_c - height / 2.0) * pixel
                    if centre_offset_m > tolerance:
                        gray, ro = _maybe_recentre(u_c, v_c, gray, ro)
                        continue
                    if centre_extent < LOCATE_MIN_EXTENT_PX and centre_extent > 1.0:
                        bumped = mag * (LOCATE_MIN_EXTENT_PX / centre_extent)
                        applied = _set_mag(bumped)
                        if abs(applied - mag) / max(mag, 1.0) < 0.05:
                            break
                        _arm("measure", "locate_zoom.png")
                        gray, ro = _grab()
                        continue
                    break
                measure_gray = gray
                sx, sy = _stage_now()
                proposed = {"x": float(sx), "y": float(sy)}
                at_answer = True
                estimate_payload = {
                    "estimator": "locate",
                    "offset_m": centre_offset_m,
                    "extent_px": centre_extent,
                    "frame": frame_name,
                    # The stage answer is the readout. Its resolution is one pixel.
                    "error_m": float(pixel),
                }
            elif contract == "length" and square_zoom:
                # The vision length is the answer. It was read from the
                # prepared frame after the zoom-out check.
                if square_ready is not None:
                    proposed = {"value": float(square_ready["value_m"])}
                    estimate_payload = dict(square_ready["estimate"])
                    measure_gray = square_ready["gray"]
                    frame_name = str(square_ready["frame"])
            elif contract == "length":
                axis = length_axis(cfg.task_id)
                gray = measure_gray
                ro = measure_ro
                fit: EdgeFit | None = None
                for _step in range(6):
                    height, width, mag, pixel = _geom(gray, ro)
                    fit = _fit(gray, axis=axis, pixel_m=pixel, mag=mag, phase="measure")
                    if fit is None:
                        break
                    mid = 0.5 * (fit.edge_a + fit.edge_b)
                    if axis == "u":
                        gray, ro = _maybe_recentre(mid, height / 2.0, gray, ro)
                    else:
                        gray, ro = _maybe_recentre(width / 2.0, mid, gray, ro)
                    height, width, mag, pixel = _geom(gray, ro)
                    fit = _fit(gray, axis=axis, pixel_m=pixel, mag=mag, phase="measure")
                    if fit is None:
                        break
                    # Frame on the axis the fit used. Half of the long side
                    # does not fit inside the margin on a 4:3 short side.
                    axis_px = height if axis == "v" else width
                    if fit.clipped and fit.span_px >= 0.9 * float(axis_px):
                        # Borders came back: the feature is still smaller
                        # than the fitter can see. Look closer.
                        new_mag = mag * 2.0
                    else:
                        new_mag = mag_for_square_frame(
                            mag=mag,
                            span_px=fit.span_px,
                            width=axis_px,
                            height=axis_px,
                        )
                        if new_mag is None:
                            if not fit.beats(tolerance) and not stacked:
                                stack = acquire_stack(session, SHORT_STACK_FRAMES, method="median")
                                gray = np.asarray(stack.combined)
                                ro = dict(stack.readouts)
                                stacked = True
                                continue
                            break
                    applied = _set_mag(float(new_mag))
                    if abs(applied - mag) / max(mag, 1.0) < 0.05:
                        break
                    _arm("measure", "length_zoom.png")
                    gray, ro = _grab()
                    continue
                measure_gray = gray
                frame_name = _save_measure(measure_gray)
                if fit is not None:
                    # Refit on the frame we saved, so the logged pixel matches it.
                    height, width, mag, pixel = _geom(measure_gray, ro)
                    refit = _fit(
                        measure_gray, axis=axis, pixel_m=pixel, mag=mag, phase="measure"
                    )
                    if refit is not None:
                        fit = refit
                    proposed = {"value": float(fit.value_m)}
                    estimate_payload = fit.as_dict(tolerance=tolerance, frame=frame_name)
                    estimate_payload["stacked"] = stacked
                    axis_px = height if axis == "v" else width
                    estimate_payload["frame_width_px"] = int(axis_px)
                    estimate_payload["frame_height_px"] = int(width if axis == "v" else height)
            else:
                gray = measure_gray
                ro = measure_ro
                angle = None
                for _step in range(6):
                    height, width, mag, pixel = _geom(gray, ro)
                    angle = fit_sidewall(gray, pixel_m=pixel, mag=mag)
                    if angle is None:
                        break
                    if angle.separable:
                        mid_v = 0.5 * (angle.edge_v0 + angle.edge_v1)
                        gray, ro = _maybe_recentre(width / 2.0, mid_v, gray, ro)
                        height, width, mag, pixel = _geom(gray, ro)
                        angle = fit_sidewall(gray, pixel_m=pixel, mag=mag)
                        if angle is None:
                            break
                    if not angle.separable:
                        applied = _set_mag(mag * 4.0)
                    else:
                        # The transect is vertical. Half of that axis stays
                        # inside the margin; half of the long side does not.
                        outer = max(angle.edge_v1 - angle.edge_v0, 1.0)
                        aimed = mag_for_square_frame(
                            mag=mag, span_px=outer, width=height, height=height
                        )
                        if aimed is None:
                            break
                        applied = _set_mag(aimed)
                    if abs(applied - mag) / max(mag, 1.0) < 0.05:
                        break
                    _arm("measure", "angle_zoom.png")
                    gray, ro = _grab()
                measure_gray = gray
                frame_name = _save_measure(measure_gray)
                height, width, mag, pixel = _geom(measure_gray, ro)
                angle = fit_sidewall(measure_gray, pixel_m=pixel, mag=mag)
                if angle is not None and angle.separable:
                    proposed = {"value": float(angle.value_rad)}
                    if op is not None:
                        op.write(
                            "fit",
                            "measure",
                            f"value_rad={angle.value_rad:.6e} error_rad={angle.error_rad():.6e}",
                        )
                if angle is not None:
                    estimate_payload = angle.as_dict(tolerance=tolerance, frame=frame_name)
                    estimate_payload["frame_width_px"] = int(width)
                    estimate_payload["frame_height_px"] = int(height)

            # Sharpness of the parked pose. A blank frame fails this and is refused.
            view, signal, sigma = (None, 0.0, 0.0)
            _arm("focus", "answer_a.png")
            frame_a, _ = session.acquire()
            _arm("focus", "answer_b.png")
            frame_b, _ = session.acquire()
            signal, sigma = cross_gradient_energy(frame_a, frame_b)
            if out_dir is not None and measure_gray is not None:
                save_png16(out_dir / "answer.png", measure_gray)
            sharp_notes["answer_signal"] = signal
            sharp_notes["answer_sigma"] = sigma
            sharp_notes["answer_resolved"] = is_significant(signal, sigma)
            sx, sy = _stage_now()
            if proposed is not None and "x" in proposed:
                at_answer = math.hypot(sx - float(proposed["x"]), sy - float(proposed["y"])) <= float(
                    cfg.slew_tol_m
                )
                proposed["x"] = float(sx)
                proposed["y"] = float(sy)
            else:
                at_answer = True
            sharp_notes["at_answer"] = at_answer
            m.notes["estimate"] = estimate_payload
        except RuntimeError as exc:
            m.notes["soft_stop"] = str(exc)
        m.close(session)
        stages.append(m)

    # --- Gate ---
    gate_ok = proposed is not None
    gate_reasons: list[str] = []
    if search_fail and proposed is None:
        gate_ok = False
        gate_reasons.append(search_fail)
    if proposed is not None and contract == "locate":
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
        if (estimate_payload or {}).get("error_m") is None:
            gate_ok = False
            gate_reasons.append("position has no error estimate")
        if centre_extent is None or centre_extent < LOCATE_MIN_EXTENT_PX:
            gate_ok = False
            gate_reasons.append(
                f"extent {centre_extent} px < {LOCATE_MIN_EXTENT_PX}"
            )
        if etched_locate and centre_offset_m is None:
            gate_ok = False
            gate_reasons.append("square was not measured at the image centre")
        elif centre_offset_m is not None and centre_offset_m > tolerance:
            gate_ok = False
            gate_reasons.append(
                f"centre residual {centre_offset_m:.3g} m is outside {tolerance:.3g} m"
            )
    if proposed is not None and contract == "length":
        if square_zoom and zoom_mags.get("coarse") is None:
            gate_ok = False
            gate_reasons.append("zoom did not record the search frame")
        # Every length is framed at about half the width, square or particle.
        width_px = float((estimate_payload or {}).get("frame_width_px") or 0.0)
        span_px = float((estimate_payload or {}).get("span_px") or 0.0)
        if width_px <= 1.0 or span_px <= 1.0:
            gate_ok = False
            gate_reasons.append("measurement framing was not recorded")
        else:
            frac = span_px / width_px
            if not span_in_half_width(span_px, width_px):
                gate_ok = False
                gate_reasons.append(
                    f"feature fills {frac:.0%} of the width; want about half"
                )
        if estimate_payload is None or estimate_payload.get("clipped"):
            gate_ok = False
            gate_reasons.append("measured edges are clipped")
        elif estimate_payload.get("error_m") is None:
            gate_ok = False
            gate_reasons.append("length has no error estimate")
        else:
            allowance = float(estimate_payload.get("tolerance_px") or 0.0)
            sigma = max(float(estimate_payload.get("sigma_px") or 0.0), 1.0)
            if allowance <= 0.0 or sigma >= allowance:
                gate_ok = False
                gate_reasons.append(
                    f"edge uncertainty {sigma:.3g} px is outside {allowance:.3g} px"
                )
    if proposed is not None and contract == "angle":
        if estimate_payload is None or not estimate_payload.get("separable"):
            gate_ok = False
            gate_reasons.append("pillar rims are not separable")
        elif estimate_payload.get("clipped"):
            gate_ok = False
            gate_reasons.append("pillar rims are clipped")
        elif estimate_payload.get("error_rad") is None:
            gate_ok = False
            gate_reasons.append("angle has no error estimate")
        elif float(estimate_payload.get("uncertainty_ratio") or math.inf) >= tolerance:
            gate_ok = False
            gate_reasons.append("angle uncertainty is outside the tolerance")
    if proposed is None and not gate_reasons:
        gate_ok = False
        gate_reasons.append(search_fail or "no estimate")
    sharp_notes["gate_ok"] = gate_ok
    sharp_notes["gate_reasons"] = gate_reasons
    log.event(
        "sharp_gate",
        sharp_notes,
        actions_used=session.actions_used,
        time_s_used=session.time_s_used,
    )

    # --- Propose or submit. No burn after the number exists. ---
    submit_result: Mapping[str, Any] | None = None
    submitted = False
    m = _start_meter(session, "submit" if submit else "propose")
    m.notes = {"bucket": "stop"}
    refuse_submit = False
    refuse_reason = ""
    public = _public_answer(proposed, cfg)
    publish = publish_answer(public, gate_ok=gate_ok, contract=contract)
    propose_payload: dict[str, Any] = {
        "answer": publish,
        "estimator": (estimate_payload or {}).get("estimator", contract),
        "sharp": sharp_notes,
        "gate_ok": gate_ok,
        "gate_reasons": gate_reasons,
    }
    if publish is None and public is not None:
        propose_payload["rejected"] = public
    if estimate_payload:
        propose_payload.update(estimate_payload)
    if submit and public is not None:
        if not gate_ok:
            refuse_submit = True
            refuse_reason = "; ".join(gate_reasons) or "measurement gate failed"
        elif gov is not None:
            ok_sub, reason = gov.allow_submit(session.actions_used, session.time_s_used)
            if not ok_sub:
                refuse_submit = True
                refuse_reason = reason
        if refuse_submit:
            log.event(
                "submit_refused",
                propose_payload | {"reason": refuse_reason},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
            m.notes.update(
                {
                    "answer": publish,
                    "rejected": public if publish is None else None,
                    "refused": refuse_reason,
                }
            )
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
                propose_payload | {"result": dict(submit_result)},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
            m.notes.update({"answer": public, "result": dict(submit_result)})
    else:
        log.event(
            "proposed_answer",
            propose_payload,
            actions_used=session.actions_used,
            time_s_used=session.time_s_used,
        )
        m.notes.update(
            {
                "answer": publish,
                "gate_ok": gate_ok,
                "gate_reasons": gate_reasons,
            }
        )
        if publish is None and public is not None:
            m.notes["rejected"] = public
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
        proposed=publish,
        recovery=recovery.as_dict(),
        submitted=submitted,
        submit_result=submit_result,
        governor=gov,
        focus=focus_notes,
        sharp=sharp_notes,
        stage_limits=limits,
        estimate=estimate_payload,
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
    estimate: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    stage_dicts = [s.as_dict() for s in stages]
    gov_dict = None
    if governor is not None:
        gov_dict = governor.as_dict(session.actions_used, session.time_s_used)
    search_actions = 0
    search_s = 0.0
    estimate_actions = 0
    estimate_s = 0.0
    for stage in stage_dicts:
        notes = stage.get("notes") if isinstance(stage.get("notes"), dict) else {}
        bucket = str(notes.get("bucket") or "")
        if bucket == "search" or stage.get("name") in ("recover", "search"):
            search_actions += int(stage.get("actions") or 0)
            search_s += float(stage.get("instrument_s") or 0.0)
        elif bucket == "estimate" or stage.get("name") in (
            "centre",
            "coarse",
            "mid",
            "fine",
            "focus",
            "acquire",
            "estimate",
        ):
            estimate_actions += int(stage.get("actions") or 0)
            estimate_s += float(stage.get("instrument_s") or 0.0)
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
        "estimate": dict(estimate) if estimate else None,
        "budget_split": {
            "search_actions": search_actions,
            "search_instrument_s": search_s,
            "estimate_actions": estimate_actions,
            "estimate_instrument_s": estimate_s,
        },
        "governor": gov_dict,
        "stage_limits": stage_limits.as_dict() if stage_limits is not None else None,
        "budget": {
            "time_s": config.budget.time_s,
            "actions": config.budget.actions,
            "attempts": config.budget.attempts,
        },
    }
