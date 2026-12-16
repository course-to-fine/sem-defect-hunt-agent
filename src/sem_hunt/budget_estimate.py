"""Preflight cost estimates for sandbox survey / mosaic campaigns.

Unit costs are calibrated from live sandbox ``run.timing`` (prefer live twin
``actions_used`` — FakeSEM still counts ``acquire`` as an action). Refine
constants after each campaign; see ``docs/campaigns/budget-conservation.md``.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

from sem_hunt.budget import PRACTICE_BUDGET, SCORED_BUDGET, Budget

# Measured baselines (2026-12-15 live sandbox):
# extent 49 tiles → 50 actions / 63.7 s; mosaic 64 tiles @ AF=4 → 208 / 268.0 s.
_MEASURED_EXTENT_TILES = 49
_MEASURED_EXTENT_INSTRUMENT_S = 63.7
_MEASURED_MOSAIC_TILES = 64
_MEASURED_MOSAIC_INSTRUMENT_S = 268.014977
_MEASURED_MOSAIC_FRAMES = 2

DEFAULT_FALLBACK_EXTENT_TILES = _MEASURED_EXTENT_TILES
DEFAULT_FALLBACK_MOSAIC_TILES = _MEASURED_MOSAIC_TILES


@dataclass(frozen=True)
class UnitCosts:
    """Per-tile / per-frame instrument seconds and write accounting."""

    extent_instrument_s_per_tile: float = (
        _MEASURED_EXTENT_INSTRUMENT_S / _MEASURED_EXTENT_TILES
    )
    mosaic_instrument_s_per_frame: float = (
        _MEASURED_MOSAIC_INSTRUMENT_S
        / _MEASURED_MOSAIC_TILES
        / _MEASURED_MOSAIC_FRAMES
    )
    mosaic_sets_per_tile: int = 3  # stage + _set_beam + redundant dwell/mag/hv
    extent_beam_setup_actions: int = 1  # initial _set_beam before origin tile


DEFAULT_UNIT_COSTS = UnitCosts()


@dataclass(frozen=True)
class Estimate:
    """Predicted actions and instrument time for one run or campaign slice."""

    kind: str
    actions: int
    instrument_s: float
    n_tiles: int
    assumptions: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["vs_practice"] = _vs_budget(self.actions, self.instrument_s, PRACTICE_BUDGET)
        out["vs_scored"] = _vs_budget(self.actions, self.instrument_s, SCORED_BUDGET)
        return out


@dataclass(frozen=True)
class CampaignEstimate:
    """Sum of extent + mosaic preset estimates across specimens."""

    runs: tuple[Estimate, ...]
    actions: int
    instrument_s: float
    assumptions: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "actions": self.actions,
            "instrument_s": self.instrument_s,
            "n_runs": len(self.runs),
            "runs": [r.as_dict() for r in self.runs],
            "assumptions": dict(self.assumptions),
            "vs_practice": _vs_budget(self.actions, self.instrument_s, PRACTICE_BUDGET),
            "vs_scored": _vs_budget(self.actions, self.instrument_s, SCORED_BUDGET),
        }


@dataclass(frozen=True)
class ReconcileResult:
    estimate_actions: int
    actual_actions: int
    delta_actions: int
    estimate_instrument_s: float
    actual_instrument_s: float
    delta_instrument_s: float
    pct_error_actions: float | None
    pct_error_instrument_s: float | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _vs_budget(actions: int, instrument_s: float, budget: Budget) -> dict[str, float]:
    """Fractions of challenge envelopes (instrument_s as rough time proxy)."""
    return {
        "actions_frac": float(actions) / float(budget.actions),
        "time_frac": float(instrument_s) / float(budget.time_s),
    }


def _pct_error(estimate: float, actual: float) -> float | None:
    if estimate == 0:
        return None if actual == 0 else float("inf")
    return 100.0 * (actual - estimate) / estimate


def autofocus_count(n_tiles: int, autofocus_every: int) -> int:
    """Matches ``i % autofocus_every == 0`` over ``range(n_tiles)``."""
    if n_tiles <= 0:
        return 0
    every = max(1, int(autofocus_every))
    return int(math.ceil(n_tiles / every))


def estimate_extent(
    *,
    n_tiles: int | None = None,
    half_cells: int | None = None,
    frames: int = 1,
    costs: UnitCosts = DEFAULT_UNIT_COSTS,
    max_tiles: int | None = None,
    extra_assumptions: Mapping[str, Any] | None = None,
) -> Estimate:
    """Extent / overview cost. Prefer ``n_tiles``; else ``(2*half_cells+1)^2``."""
    if n_tiles is not None:
        tiles = int(n_tiles)
        tile_src = "n_tiles"
    elif half_cells is not None:
        hc = int(half_cells)
        if hc < 0:
            raise ValueError("half_cells must be >= 0")
        tiles = (2 * hc + 1) ** 2
        tile_src = "half_cells"
    else:
        tiles = DEFAULT_FALLBACK_EXTENT_TILES
        tile_src = "fallback_measured"

    if max_tiles is not None:
        tiles = min(tiles, int(max_tiles))

    frames_i = max(1, int(frames))
    actions = int(costs.extent_beam_setup_actions) + tiles
    instrument_s = float(tiles) * float(costs.extent_instrument_s_per_tile) * float(
        frames_i
    )
    assumptions: dict[str, Any] = {
        "tile_source": tile_src,
        "frames": frames_i,
        "extent_instrument_s_per_tile": costs.extent_instrument_s_per_tile,
        "extent_beam_setup_actions": costs.extent_beam_setup_actions,
        "half_cells": half_cells,
        "max_tiles": max_tiles,
    }
    if extra_assumptions:
        assumptions.update(dict(extra_assumptions))
    return Estimate(
        kind="extent",
        actions=actions,
        instrument_s=instrument_s,
        n_tiles=tiles,
        assumptions=assumptions,
    )


def estimate_mosaic(
    *,
    n_tiles: int | None = None,
    frames: int = 2,
    autofocus_every: int = 4,
    coalesce_sets: bool = False,
    costs: UnitCosts = DEFAULT_UNIT_COSTS,
    max_tiles: int | None = None,
    extra_assumptions: Mapping[str, Any] | None = None,
) -> Estimate:
    """Hi-res mosaic cost (current code: 3 ``set``s/tile + periodic autoFocus)."""
    tiles = DEFAULT_FALLBACK_MOSAIC_TILES if n_tiles is None else int(n_tiles)
    if max_tiles is not None:
        tiles = min(tiles, int(max_tiles))
    frames_i = max(1, int(frames))
    sets_per = 1 if coalesce_sets else int(costs.mosaic_sets_per_tile)
    n_af = autofocus_count(tiles, autofocus_every)
    actions = sets_per * tiles + n_af
    instrument_s = (
        float(tiles) * float(frames_i) * float(costs.mosaic_instrument_s_per_frame)
    )
    assumptions: dict[str, Any] = {
        "tile_source": "n_tiles" if n_tiles is not None else "fallback_measured",
        "frames": frames_i,
        "autofocus_every": max(1, int(autofocus_every)),
        "autofocus_count": n_af,
        "sets_per_tile": sets_per,
        "coalesce_sets": bool(coalesce_sets),
        "mosaic_instrument_s_per_frame": costs.mosaic_instrument_s_per_frame,
        "max_tiles": max_tiles,
    }
    if extra_assumptions:
        assumptions.update(dict(extra_assumptions))
    return Estimate(
        kind="mosaic",
        actions=actions,
        instrument_s=instrument_s,
        n_tiles=tiles,
        assumptions=assumptions,
    )


def mosaic_tile_count_from_borders(
    borders: Any,
    *,
    mag: float,
    step_hfw: float = 0.7,
    step_m: float | None = None,
) -> int:
    """Tile count from ``plan_aabb_grid`` (same planner as hi-res mosaic)."""
    from sem_hunt.survey_hires import _DEFAULT_HFW_AT_MAG1, _plan_mosaic_targets
    from sem_hunt.survey_map import StageAABB

    if isinstance(borders, Mapping):
        aabb = StageAABB(
            x_min=float(borders["x_min"]),
            x_max=float(borders["x_max"]),
            y_min=float(borders["y_min"]),
            y_max=float(borders["y_max"]),
        )
    elif isinstance(borders, StageAABB):
        aabb = borders
    else:
        raise TypeError("borders must be StageAABB or mapping with x_min/…")
    targets = _plan_mosaic_targets(
        aabb, mag=float(mag), step_hfw=float(step_hfw), step_m=step_m
    )
    return len(targets)


def estimate_campaign(
    *,
    specimens: Sequence[str],
    n_presets: int,
    half_cells: int = 3,
    extent_frames: int = 1,
    mosaic_frames: int = 2,
    mosaic_n_tiles: int | None = None,
    autofocus_every: int = 4,
    coalesce_sets: bool = False,
    max_tiles: int | None = None,
    costs: UnitCosts = DEFAULT_UNIT_COSTS,
    extra_assumptions: Mapping[str, Any] | None = None,
) -> CampaignEstimate:
    """Estimate full extent + ``n_presets`` mosaics per specimen (no skips)."""
    runs: list[Estimate] = []
    for specimen in specimens:
        ext = estimate_extent(
            half_cells=half_cells,
            frames=extent_frames,
            costs=costs,
            max_tiles=max_tiles,
            extra_assumptions={"specimen": specimen},
        )
        runs.append(ext)
        for i in range(int(n_presets)):
            mos = estimate_mosaic(
                n_tiles=mosaic_n_tiles,
                frames=mosaic_frames,
                autofocus_every=autofocus_every,
                coalesce_sets=coalesce_sets,
                costs=costs,
                max_tiles=max_tiles,
                extra_assumptions={"specimen": specimen, "preset_index": i},
            )
            runs.append(mos)
    total_actions = sum(r.actions for r in runs)
    total_instrument = sum(r.instrument_s for r in runs)
    assumptions: dict[str, Any] = {
        "specimens": list(specimens),
        "n_presets": int(n_presets),
        "half_cells": int(half_cells),
        "mosaic_n_tiles": mosaic_n_tiles,
        "autofocus_every": int(autofocus_every),
        "coalesce_sets": bool(coalesce_sets),
        "max_tiles": max_tiles,
        "note": (
            "Assumes every extent and mosaic runs (no resume skips). "
            "Mosaic tile count falls back to measured 64 when borders unknown."
        ),
    }
    if extra_assumptions:
        assumptions.update(dict(extra_assumptions))
    return CampaignEstimate(
        runs=tuple(runs),
        actions=total_actions,
        instrument_s=total_instrument,
        assumptions=assumptions,
    )


def estimate_vision_hunt(
    *,
    grid_half: int = 1,
    stack_frames: int = 2,
    refine_stacks: int = 1,
    adversity_sets: int = 1,
    recovery_sets: int = 1,
    recovery_acts: int = 1,
    coarse_beam_setup: int = 1,
    refine_beam_setup: int = 1,
    slew_sets: int = 2,
    vision_calls_per_cell: int = 1,
    refine_vision_calls: int = 1,
    # Live adversity staged-vision ~2026-12-16: ~30 s / ~21 frames ≈ 1.4 s/frame.
    frame_instrument_s: float = 1.4,
    extra_assumptions: Mapping[str, Any] | None = None,
) -> Estimate:
    """Preflight for staged vision hunt (recover → coarse → slew → refine).

    Live twin: ``acquire`` does not consume an action; FakeSEM does — this
    estimate counts **writes** (set/act) for the practice action envelope and
    instrument time as ``n_frames * frame_instrument_s``.
    """
    half = max(0, int(grid_half))
    n_cells = (2 * half + 1) ** 2
    frames_i = max(1, int(stack_frames))
    # Writes: adversity + recovery set (+ optional beamShiftReset) + coarse
    # beam + one set per cell + refine beam + slews.
    actions = (
        int(adversity_sets)
        + int(recovery_sets)
        + int(recovery_acts)
        + int(coarse_beam_setup)
        + n_cells  # stage set per cell
        + int(refine_beam_setup)
        + int(slew_sets)
    )
    # Acquires: 1 HFW probe + cells×frames + refine×frames
    n_frames = 1 + n_cells * frames_i + int(refine_stacks) * frames_i
    instrument_s = float(n_frames) * float(frame_instrument_s)
    vision_calls = n_cells * int(vision_calls_per_cell) + int(refine_vision_calls)
    assumptions: dict[str, Any] = {
        "grid_half": half,
        "n_cells": n_cells,
        "stack_frames": frames_i,
        "n_frames": n_frames,
        "vision_calls": vision_calls,
        "frame_instrument_s": float(frame_instrument_s),
        "note": (
            "Action count is write-oriented (live twin). "
            "Instrument time uses frame_instrument_s proxy until reconciled."
        ),
    }
    if extra_assumptions:
        assumptions.update(dict(extra_assumptions))
    return Estimate(
        kind="vision_hunt",
        actions=actions,
        instrument_s=instrument_s,
        n_tiles=n_cells,
        assumptions=assumptions,
    )


def reconcile(
    estimate: Estimate | CampaignEstimate | Mapping[str, Any],
    *,
    actual_actions: int,
    actual_instrument_s: float,
) -> ReconcileResult:
    """Compare estimate to measured ``run.timing`` (or campaign totals)."""
    if isinstance(estimate, Mapping):
        est_actions = int(estimate["actions"])
        est_inst = float(estimate["instrument_s"])
    else:
        est_actions = int(estimate.actions)
        est_inst = float(estimate.instrument_s)
    act_a = int(actual_actions)
    act_t = float(actual_instrument_s)
    return ReconcileResult(
        estimate_actions=est_actions,
        actual_actions=act_a,
        delta_actions=act_a - est_actions,
        estimate_instrument_s=est_inst,
        actual_instrument_s=act_t,
        delta_instrument_s=act_t - est_inst,
        pct_error_actions=_pct_error(float(est_actions), float(act_a)),
        pct_error_instrument_s=_pct_error(est_inst, act_t),
    )


def format_estimate_report(
    estimate: Estimate | CampaignEstimate,
    *,
    title: str = "budget estimate",
) -> str:
    """Human-readable one-block summary for CLI preflight."""
    d = estimate.as_dict()
    lines = [
        f"{title}: actions={d['actions']} instrument_s={d['instrument_s']:.3f}",
        (
            f"  vs practice: actions {d['vs_practice']['actions_frac']:.1%} / "
            f"time {d['vs_practice']['time_frac']:.1%}"
        ),
        (
            f"  vs scored:   actions {d['vs_scored']['actions_frac']:.1%} / "
            f"time {d['vs_scored']['time_frac']:.1%}"
        ),
    ]
    if isinstance(estimate, Estimate):
        lines.append(f"  n_tiles={estimate.n_tiles} kind={estimate.kind}")
    else:
        lines.append(f"  n_runs={len(estimate.runs)}")
    return "\n".join(lines)


def exceeds_operator_caps(
    estimate: Estimate | CampaignEstimate,
    *,
    max_instrument_s: float | None = None,
    max_total_instrument_s: float | None = None,
    max_tiles: int | None = None,
) -> list[str]:
    """Return warning strings when estimate exceeds operator soft caps."""
    warnings: list[str] = []
    inst = float(estimate.instrument_s)
    if max_total_instrument_s is not None and inst > float(max_total_instrument_s):
        warnings.append(
            f"estimated instrument_s {inst:.1f} > max_total_instrument_s "
            f"{max_total_instrument_s:g}"
        )
    if max_instrument_s is not None and isinstance(estimate, Estimate):
        if inst > float(max_instrument_s):
            warnings.append(
                f"estimated instrument_s {inst:.1f} > max_instrument_s "
                f"{max_instrument_s:g}"
            )
    if max_tiles is not None and isinstance(estimate, Estimate):
        if estimate.n_tiles > int(max_tiles):
            warnings.append(
                f"estimated n_tiles {estimate.n_tiles} > max_tiles {max_tiles}"
            )
    if max_tiles is not None and isinstance(estimate, CampaignEstimate):
        over = [r for r in estimate.runs if r.n_tiles > int(max_tiles)]
        if over:
            warnings.append(
                f"{len(over)} run(s) estimate n_tiles > max_tiles {max_tiles}"
            )
    return warnings
