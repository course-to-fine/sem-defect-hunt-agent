"""Per-task hunt profile: specimen, cue, mag ladder, and what a hit may be.

The staged loop is shared. ``deep_hunt_config`` is the particle-find deep
profile. Other tasks must not inherit its bead gates.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from sem_hunt.tasks import AnswerKind, get_task


class KeepRule(str, Enum):
    COMPACT_PARTICLE = "compact_particle"
    ANOMALOUS_SQUARE = "anomalous_square"
    CRACK = "crack"
    IN_GAP = "in_gap"
    LAYER_DEFECT = "layer_defect"


@dataclass(frozen=True)
class TaskProfile:
    task_id: str
    specimen: str
    keep_rule: KeepRule
    coarse_mag: float
    mid_mag: float
    refine_mag: float
    prefer_largest: bool
    reject_geometry: bool
    require_compact: bool
    allow_classes: tuple[str, ...]
    dual_detector: bool
    max_radius_px: float

    @property
    def answer_kind(self) -> AnswerKind:
        return get_task(self.task_id).kind

    def measures_length(self) -> bool:
        """Side or diameter from half-width times pixel size.

        Cone angle is a different measurement and does not use this helper.
        """
        if self.answer_kind is not AnswerKind.MEASURE:
            return False
        return self.keep_rule in (
            KeepRule.ANOMALOUS_SQUARE,
            KeepRule.COMPACT_PARTICLE,
        )


def side_length_m(radius_px: float, pixel_m: float) -> float:
    """Full width in metres. ``radius_px`` is the prompt's half-width."""
    return 2.0 * abs(float(radius_px)) * abs(float(pixel_m))


def _particle(
    task_id: str,
    *,
    specimen: str,
    keep: KeepRule = KeepRule.COMPACT_PARTICLE,
    allow: tuple[str, ...] = ("particle",),
    require_compact: bool = True,
) -> TaskProfile:
    return TaskProfile(
        task_id=task_id,
        specimen=specimen,
        keep_rule=keep,
        coarse_mag=200.0,
        mid_mag=400.0,
        refine_mag=1000.0,
        prefer_largest=True,
        reject_geometry=True,
        require_compact=require_compact,
        allow_classes=allow,
        dual_detector=True,
        max_radius_px=80.0,
    )


def _square(task_id: str) -> TaskProfile:
    """Wide refine so the square stays fully in frame for a side measurement."""
    return TaskProfile(
        task_id=task_id,
        specimen="metalens",
        keep_rule=KeepRule.ANOMALOUS_SQUARE,
        coarse_mag=200.0,
        mid_mag=200.0,
        refine_mag=400.0,
        prefer_largest=True,
        reject_geometry=True,
        require_compact=False,
        allow_classes=("geometry", "other"),
        dual_detector=False,
        # Coarse cap between the real ~48 px patch and frame-filling guesses
        # (257 px and up on the 2026-12-16 metalens trial).
        max_radius_px=160.0,
    )


_PROFILES: dict[str, TaskProfile] = {
    "try-hunt-particle-find": _particle("try-hunt-particle-find", specimen="mems"),
    # Wire specimen is ``varies`` (not a sandbox key). Same stand-in as particle-find.
    "try-hunt-particle-size": _particle("try-hunt-particle-size", specimen="mems"),
    "try-hunt-pad-crack": _particle(
        "try-hunt-pad-crack",
        specimen="soimems",
        keep=KeepRule.CRACK,
        allow=("elongated", "other"),
        require_compact=False,
    ),
    "try-hunt-track-crack": _particle(
        "try-hunt-track-crack",
        specimen="asic",
        keep=KeepRule.LAYER_DEFECT,
        allow=("elongated", "other"),
        require_compact=False,
    ),
    "try-hunt-track-short": _particle(
        "try-hunt-track-short",
        specimen="asic",
        keep=KeepRule.LAYER_DEFECT,
        allow=("particle", "other"),
        require_compact=False,
    ),
    "try-hunt-patch-etched": _square("try-hunt-patch-etched"),
    "try-hunt-patch-unetched": _square("try-hunt-patch-unetched"),
    "try-hunt-gap-particle": _particle(
        "try-hunt-gap-particle",
        specimen="soimems",
        keep=KeepRule.IN_GAP,
        allow=("gap_particle", "particle"),
    ),
    "try-hunt-cone-angle": TaskProfile(
        task_id="try-hunt-cone-angle",
        specimen="metalens",
        keep_rule=KeepRule.LAYER_DEFECT,
        coarse_mag=200.0,
        mid_mag=1000.0,
        refine_mag=2500.0,
        prefer_largest=False,
        reject_geometry=False,
        require_compact=False,
        allow_classes=("geometry", "other"),
        dual_detector=False,
        max_radius_px=0.0,
    ),
}


def profile_for(task_id: str) -> TaskProfile:
    key = (task_id or "").strip()
    try:
        return _PROFILES[key]
    except KeyError as exc:
        known = ", ".join(_PROFILES)
        raise KeyError(f"no task profile for {task_id!r}; known: {known}") from exc


def specimen_for(task_id: str, override: str | None = None) -> str:
    if override:
        return override
    return profile_for(task_id).specimen
