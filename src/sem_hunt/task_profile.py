"""Per-task specimen and the class vision is allowed to slew to.

The measurement loop is shared. Magnification is not a profile field:
it moves only while that shrinks the estimator's uncertainty.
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
    allow_classes: tuple[str, ...]
    require_compact: bool

    @property
    def answer_kind(self) -> AnswerKind:
        return get_task(self.task_id).kind


def _cue(
    task_id: str,
    *,
    specimen: str,
    keep: KeepRule,
    allow: tuple[str, ...],
    require_compact: bool,
) -> TaskProfile:
    return TaskProfile(
        task_id=task_id,
        specimen=specimen,
        keep_rule=keep,
        allow_classes=allow,
        require_compact=require_compact,
    )


_PROFILES: dict[str, TaskProfile] = {
    "try-hunt-particle-find": _cue(
        "try-hunt-particle-find",
        specimen="mems",
        keep=KeepRule.COMPACT_PARTICLE,
        allow=("particle",),
        require_compact=True,
    ),
    # Wire specimen is ``varies`` (not a sandbox key). Same stand-in as particle-find.
    "try-hunt-particle-size": _cue(
        "try-hunt-particle-size",
        specimen="mems",
        keep=KeepRule.COMPACT_PARTICLE,
        allow=("particle",),
        require_compact=True,
    ),
    "try-hunt-pad-crack": _cue(
        "try-hunt-pad-crack",
        specimen="soimems",
        keep=KeepRule.CRACK,
        allow=("elongated", "other"),
        require_compact=False,
    ),
    "try-hunt-track-crack": _cue(
        "try-hunt-track-crack",
        specimen="asic",
        keep=KeepRule.LAYER_DEFECT,
        allow=("elongated", "other"),
        require_compact=False,
    ),
    "try-hunt-track-short": _cue(
        "try-hunt-track-short",
        specimen="asic",
        keep=KeepRule.LAYER_DEFECT,
        allow=("particle", "other"),
        require_compact=False,
    ),
    "try-hunt-patch-etched": _cue(
        "try-hunt-patch-etched",
        specimen="metalens",
        keep=KeepRule.ANOMALOUS_SQUARE,
        allow=("geometry", "other"),
        require_compact=False,
    ),
    "try-hunt-patch-unetched": _cue(
        "try-hunt-patch-unetched",
        specimen="metalens",
        keep=KeepRule.ANOMALOUS_SQUARE,
        allow=("geometry", "other"),
        require_compact=False,
    ),
    "try-hunt-gap-particle": _cue(
        "try-hunt-gap-particle",
        specimen="soimems",
        keep=KeepRule.IN_GAP,
        allow=("gap_particle", "particle"),
        require_compact=True,
    ),
    "try-hunt-cone-angle": _cue(
        "try-hunt-cone-angle",
        specimen="metalens",
        keep=KeepRule.LAYER_DEFECT,
        allow=("geometry", "other"),
        require_compact=False,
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
