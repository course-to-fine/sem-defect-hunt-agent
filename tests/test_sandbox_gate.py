"""Practice start waits on a live propose-only sandbox result."""

import json
from pathlib import Path

from sem_hunt.sandbox_gate import (
    answer_shape_ok,
    find_sandbox_pass,
    practice_start_block,
)


def _write_result(root: Path, task_id: str, answer: dict, *, dry_run: bool) -> None:
    trial = root / f"adversity-{task_id}-20260101T000000Z" / "trial-000-seed1"
    trial.mkdir(parents=True)
    payload = {
        "task": task_id,
        "dry_run": dry_run,
        "proposed": True,
        "answer": answer,
    }
    (trial / "result.json").write_text(json.dumps(payload), encoding="utf-8")


def test_unetched_shape_is_a_positive_value():
    assert answer_shape_ok("try-hunt-patch-unetched", {"value": 1.2e-5})
    assert answer_shape_ok("try-hunt-patch-unetched", {"value": 0}) is False
    assert answer_shape_ok("try-hunt-patch-unetched", {"x": 1.0, "y": 2.0}) is False
    assert answer_shape_ok("try-hunt-patch-etched", {"x": 1.0, "y": 2.0})


def test_dry_run_does_not_unlock_practice(tmp_path: Path):
    _write_result(
        tmp_path,
        "try-hunt-patch-unetched",
        {"value": 1e-5},
        dry_run=True,
    )
    assert find_sandbox_pass("try-hunt-patch-unetched", tmp_path) is None
    blocked = practice_start_block("try-hunt-patch-unetched", tmp_path)
    assert blocked is not None
    assert "try-hunt-patch-unetched" in blocked
    assert "sandbox" in blocked


def test_live_propose_unlocks_practice(tmp_path: Path):
    _write_result(
        tmp_path,
        "try-hunt-patch-unetched",
        {"value": 1e-5},
        dry_run=False,
    )
    found = find_sandbox_pass("try-hunt-patch-unetched", tmp_path)
    assert found is not None
    assert practice_start_block("try-hunt-patch-unetched", tmp_path) is None


def test_missing_campaign_blocks_etched(tmp_path: Path):
    blocked = practice_start_block("try-hunt-patch-etched", tmp_path)
    assert blocked is not None
    assert "try-hunt-patch-etched" in blocked
