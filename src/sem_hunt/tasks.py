"""Nine-task table for SEM Defect Hunt (practice challenge IDs and scored helpers)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping


class AnswerKind(str, Enum):
    LOCATE = "locate"
    MEASURE = "measure"


@dataclass(frozen=True)
class TaskSpec:
    practice_id: str
    description: str
    kind: AnswerKind
    """Absolute max error in metres (locate) or relative fraction (measure)."""
    max_error: float
    answer_fields: tuple[str, ...]
    units: str


TASKS: tuple[TaskSpec, ...] = (
    TaskSpec(
        "try-hunt-particle-find",
        "Loose particle",
        AnswerKind.LOCATE,
        2e-6,
        ("x", "y"),
        "m",
    ),
    TaskSpec(
        "try-hunt-particle-size",
        "Particle diameter",
        AnswerKind.MEASURE,
        0.04,
        ("value",),
        "m",
    ),
    TaskSpec(
        "try-hunt-pad-crack",
        "Crack in a gold pad",
        AnswerKind.LOCATE,
        1.5e-6,
        ("x", "y"),
        "m",
    ),
    TaskSpec(
        "try-hunt-track-crack",
        "Broken wire on metal layer 4",
        AnswerKind.LOCATE,
        0.6e-6,
        ("x", "y"),
        "m",
    ),
    TaskSpec(
        "try-hunt-track-short",
        "Short circuit on metal layer 3",
        AnswerKind.LOCATE,
        0.6e-6,
        ("x", "y"),
        "m",
    ),
    TaskSpec(
        "try-hunt-patch-etched",
        "Missing film and pillars",
        AnswerKind.LOCATE,
        3e-6,
        ("x", "y"),
        "m",
    ),
    TaskSpec(
        "try-hunt-patch-unetched",
        "Side of the unetched square",
        AnswerKind.MEASURE,
        0.03,
        ("value",),
        "m",
    ),
    TaskSpec(
        "try-hunt-gap-particle",
        "Particle between electrodes",
        AnswerKind.LOCATE,
        0.45e-6,
        ("x", "y"),
        "m",
    ),
    TaskSpec(
        "try-hunt-cone-angle",
        "Pillar angle from vertical",
        AnswerKind.MEASURE,
        0.10,
        ("value",),
        "rad",
    ),
)

TASKS_BY_ID: Mapping[str, TaskSpec] = {t.practice_id: t for t in TASKS}

DEFAULT_PRACTICE_TASK = "try-hunt-particle-find"


def scored_id(practice_id: str) -> str:
    """Map practice ID to scored challenge ID (drop leading ``try-``)."""
    if practice_id.startswith("try-"):
        return practice_id[len("try-") :]
    return practice_id


def get_task(practice_id: str) -> TaskSpec:
    try:
        return TASKS_BY_ID[practice_id]
    except KeyError as exc:
        known = ", ".join(TASKS_BY_ID)
        raise KeyError(f"unknown task {practice_id!r}; known: {known}") from exc
