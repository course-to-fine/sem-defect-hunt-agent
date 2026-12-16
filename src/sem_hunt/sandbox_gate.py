"""Block a new practice start until that task has a propose-only sandbox pass.

A pass is a campaign ``result.json`` with ``dry_run`` false and the task's
answer shape. A proposal is not a twin grade. This module never starts a
challenge and never submits.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sem_hunt.tasks import AnswerKind, get_task


def answer_shape_ok(task_id: str, answer: Any) -> bool:
    """True when ``answer`` is the shape this task proposes."""
    if not isinstance(answer, dict):
        return False
    task = get_task(task_id)
    if task.kind is AnswerKind.LOCATE:
        return "x" in answer and "y" in answer
    if "value" not in answer:
        return False
    try:
        value = float(answer["value"])
    except (TypeError, ValueError):
        return False
    return value > 0.0


def _result_is_pass(task_id: str, payload: dict[str, Any]) -> bool:
    if payload.get("dry_run") is True:
        return False
    if payload.get("submitted") is True:
        return False
    return answer_shape_ok(task_id, payload.get("answer"))


def find_sandbox_pass(task_id: str, traces_root: Path | None = None) -> Path | None:
    """Return a live propose-only ``result.json`` for ``task_id``, if one exists."""
    root = traces_root if traces_root is not None else Path("traces")
    if not root.is_dir():
        return None
    for campaign in sorted(root.glob(f"adversity-{task_id}-*")):
        if not campaign.is_dir():
            continue
        for result_path in sorted(campaign.glob("trial-*/result.json")):
            try:
                payload = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict) and _result_is_pass(task_id, payload):
                return result_path
    return None


def practice_start_block(task_id: str, traces_root: Path | None = None) -> str | None:
    """Reason to refuse ``Client.start``, or None when a sandbox pass exists.

    Close the sandbox session before a later practice start. This check does
    not open or close a session. The open particle-find run is unaffected
    once its own campaign is on disk.
    """
    found = find_sandbox_pass(task_id, traces_root)
    if found is not None:
        return None
    return (
        f"Refusing to start {task_id}: no propose-only sandbox pass under traces/. "
        "Run sandbox_adversity for this task first (no Client.start, no submit), "
        "confirm the answer shape, and close the sandbox before a practice start."
    )
