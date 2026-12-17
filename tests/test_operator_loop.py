"""Operator gates on a FakeSEM unetched hunt. No twin and no API key."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.budget import PRACTICE_BUDGET
from sem_hunt.operator_log import OperatorLog
from sem_hunt.practice import main
from sem_hunt.sandbox_adversity import main as adversity_main
from sem_hunt.sandbox_adversity import run_trial
from sem_hunt.staged_hunt import config_for_task, mock_planted_vision, run_staged_hunt
from sem_hunt.trace import TraceLogger

_PLANT = (12e-6, -35e-6)


def _run(tmp: Path, answers: list[str], *, submit: bool = True) -> tuple[dict, OperatorLog, FakeSEMSession]:
    op = OperatorLog(tmp / "operator.log", answers=answers)
    session = FakeSEMSession("try-hunt-patch-unetched", particle_xy=_PLANT)
    cfg = config_for_task(
        "try-hunt-patch-unetched",
        out_dir=tmp,
        operator=op,
        coarse_coverage=False,
        grid_half=0,
    )
    result = run_staged_hunt(
        session,
        config=cfg,
        vision=mock_planted_vision(_PLANT, operator=op),
        logger=TraceLogger(tmp / "trace.jsonl", also_stdout=False),
        submit=submit,
    )
    return result, op, session


def test_yes_reaches_a_proposal_and_does_not_submit(tmp_path: Path):
    result, op, session = _run(tmp_path, ["yes"] * 80, submit=True)
    assert op.sends == 3
    assert result["submitted"] is False
    assert result["answer"] is not None
    assert "value" in result["answer"]
    assert session.last_submit is None
    text = (tmp_path / "operator.log").read_text(encoding="utf-8")
    assert "vision-request wide-search confirmed" in text
    assert "vision-response wide-search confirmed" in text
    assert "vision-request context confirmed" in text
    assert "vision-response context confirmed" in text
    assert "vision-request measure confirmed" in text
    assert "vision-response measure confirmed" in text
    assert " fit " in text
    assert "pipeline=survey" in text
    assert "pipeline=wide-search" in text
    assert "pipeline=context" in text
    assert "pipeline=focus" in text
    assert "pipeline=denoise" in text
    assert "pipeline=measure" in text


def test_refuse_before_send_does_not_call_the_model(tmp_path: Path):
    result, op, session = _run(tmp_path, ["yes", "yes", "no"])
    assert op.sends == 0
    assert result["submitted"] is False
    assert result["error"] == "operator-refused"
    assert session.last_submit is None
    text = (tmp_path / "operator.log").read_text(encoding="utf-8")
    assert "stop wide-search operator-refused submit was not called; session left open" in text
    assert "vision-request" not in text
    acquire = next(line for line in text.splitlines() if "pipeline=wide-search" in line)
    for token in (
        "detector=",
        "mag=",
        "dwell=",
        "contrast=",
        "png=",
        "min=",
        "p50=",
        "max=",
    ):
        assert token in acquire
    assert "pipeline=survey" in text


def test_refuse_after_response_does_not_slew(tmp_path: Path):
    result, op, session = _run(tmp_path, ["yes", "yes", "yes", "no"])
    assert op.sends == 1
    assert result["submitted"] is False
    assert result["error"] == "operator-refused"
    assert session.last_submit is None
    stage_x = float(session.get_controls()["stageX"])
    assert abs(stage_x) < 1e-8
    text = (tmp_path / "operator.log").read_text(encoding="utf-8")
    assert "vision-request wide-search confirmed" in text
    assert "vision-response" not in text
    assert "submit was not called; session left open" in text


def _adversity(tmp: Path, answers: list[str]) -> tuple[dict, OperatorLog]:
    op = OperatorLog(tmp / "operator.log", answers=answers)
    result = run_trial(
        task_id="try-hunt-patch-unetched",
        specimen="metalens",
        twin_seed=7,
        master_rng=np.random.default_rng(7),
        budget=PRACTICE_BUDGET,
        max_proposals=1,
        trial_dir=tmp,
        dry_run=True,
        quiet=True,
        grid_half=0,
        stack_frames=1,
        operator=op,
    )
    return result, op


def test_sandbox_refuse_before_send_closes(tmp_path: Path):
    result, op = _adversity(tmp_path, ["no"])
    assert op.sends == 0
    assert result["error"] == "operator-refused"
    assert result["session_closed"] is True
    text = (tmp_path / "operator.log").read_text(encoding="utf-8")
    assert "pipeline=adversity-record" in text
    assert "submit was not called" in text
    assert "vision-request" not in text


def test_sandbox_refuse_after_response_does_not_slew(tmp_path: Path):
    result, op = _adversity(tmp_path, ["yes", "yes", "yes", "yes", "no"])
    assert op.sends == 1
    assert result["error"] == "operator-refused"
    assert result["session_closed"] is True
    text = (tmp_path / "operator.log").read_text(encoding="utf-8")
    assert "vision-request" in text and "confirmed" in text
    after = text.split("vision-request", 1)[1]
    assert "\n" in after
    rest = after.split("\n", 1)[1]
    assert " set " not in rest
    assert "submit was not called" in text


def test_sandbox_operator_refuses_other_engines():
    assert adversity_main(
        ["--operator", "--engine", "vision", "--dry-run", "--task", "try-hunt-patch-unetched"]
    ) == 1


def test_operator_flag_refuses_restart_and_other_engines():
    assert main(
        ["--operator", "--restart", "--task", "try-hunt-patch-unetched", "--dry-run"]
    ) == 1
    assert main(["--operator", "--engine", "vision", "--dry-run"]) == 1
