"""Stage travel: clamped slews, actual-position readback, coverage grid, retry."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pytest

from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.backends.twin import retry_delay_s, with_retry
from sem_hunt.budget import PRACTICE_BUDGET
from sem_hunt.geometry import (
    StageLimits,
    stage_limits_from_schema,
    stage_xy_from_readouts,
)
from sem_hunt.staged_hunt import (
    StagedHuntConfig,
    mock_planted_vision,
    plan_coarse_grid,
    plan_coverage_grid,
    run_staged_hunt,
)
from sem_hunt.trace import TraceLogger
from sem_hunt.vision_detect import VisionHit

TWIN_LIMITS = StageLimits(x_min=-6e-4, x_max=6e-4, y_min=-6e-4, y_max=6e-4)
FAKE_LIMIT_M = 2.0e-4


def _events(path: Path, kind: str) -> list[dict[str, Any]]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        ev = json.loads(line)
        if ev.get("kind") == kind:
            out.append(ev.get("payload") or {})
    return out


def test_stage_limits_from_live_list_schema():
    schema = {
        "controls": [
            {"key": "stageX", "min": -0.0006, "max": 0.0006},
            {"key": "stageY", "min": -0.0006, "max": 0.0006},
            {"key": "mag", "min": 100, "max": 1000000},
        ]
    }
    assert stage_limits_from_schema(schema) == TWIN_LIMITS


def test_stage_limits_from_mapping_schema_and_missing():
    schema = {"controls": {"stageX": {"min": -1e-4, "max": 2e-4}, "stageY": {"min": -3e-4, "max": 4e-4}}}
    assert stage_limits_from_schema(schema) == StageLimits(-1e-4, 2e-4, -3e-4, 4e-4)
    assert stage_limits_from_schema({"controls": [{"key": "mag", "min": 100}]}) is None
    assert stage_limits_from_schema(None) is None


def test_stage_limits_contains_and_clamp():
    assert TWIN_LIMITS.contains(-4.5e-4, 2.1e-4)
    assert not TWIN_LIMITS.contains(-1.39e-3, 0.0)
    assert TWIN_LIMITS.clamp(-1.39e-3, 7e-4) == (-6e-4, 6e-4)


def test_stage_xy_from_twin_readouts():
    """Twin readouts carry ``stage: {x, y}`` and no ``stageX`` / ``stageY``."""
    assert stage_xy_from_readouts({"stage": {"x": 1e-4, "y": -2e-4, "wd": 0.01}}) == (1e-4, -2e-4)
    assert stage_xy_from_readouts({"stageX": 3e-5, "stageY": 4e-5}) == (3e-5, 4e-5)
    assert stage_xy_from_readouts({"hfw": 1e-4}) is None


def test_coverage_grid_tiles_twin_range_in_nine_views():
    hfw = 0.127 / 200.0
    vfw = hfw * 768 / 1024
    cells = plan_coverage_grid(TWIN_LIMITS, hfw=hfw, vfw=vfw, overlap=0.10)
    assert len(cells) == 9
    assert all(TWIN_LIMITS.contains(x, y) for x, y in cells)
    # Every point of the range lies inside at least one view.
    for px in np.linspace(-6e-4, 6e-4, 25):
        for py in np.linspace(-6e-4, 6e-4, 25):
            assert any(
                abs(px - x) <= hfw / 2 and abs(py - y) <= vfw / 2 for x, y in cells
            ), (px, py)


def test_coverage_grid_starts_at_the_cell_nearest_the_stage():
    hfw = 0.127 / 200.0
    vfw = hfw * 768 / 1024
    cells = plan_coverage_grid(
        TWIN_LIMITS, hfw=hfw, vfw=vfw, overlap=0.10, near=(-2.85e-4, 9.0e-5)
    )
    assert len(cells) == 9
    x0, y0 = cells[0]
    # Image up is higher stage Y. The survey pose is one row above the low corner.
    corner = plan_coverage_grid(TWIN_LIMITS, hfw=hfw, vfw=vfw, overlap=0.10)[0]
    assert y0 > corner[1]
    assert abs(x0 - corner[0]) < 1e-9


def test_centred_grid_clamps_and_drops_duplicates():
    cells = plan_coarse_grid(
        centre_x=5.5e-4, centre_y=0.0, hfw=0.127 / 100.0, grid_half=2, limits=TWIN_LIMITS
    )
    assert all(TWIN_LIMITS.contains(x, y) for x, y in cells)
    assert len(cells) == len(set(cells)) < 25


def _clamped_session(plant: tuple[float, float]) -> FakeSEMSession:
    return FakeSEMSession(
        task="try-hunt-particle-find",
        particle_xy=plant,
        stage_limit_m=FAKE_LIMIT_M,
        twin_readouts=True,
    )


def test_hunt_uses_actual_stage_when_slews_clamp(tmp_path: Path):
    """a3-a13 regression: a clamped cell must convert hits from where the stage is."""
    plant = (1.5e-4, 1.0e-4)
    session = _clamped_session(plant)
    # Start in the corner so most cells of the centred grid are out of range.
    session.set(stageX=1.9e-4, stageY=1.9e-4)
    log = TraceLogger(tmp_path / "trace.jsonl", also_stdout=False)
    result = run_staged_hunt(
        session,
        config=StagedHuntConfig(
            task_id="try-hunt-particle-find",
            budget=PRACTICE_BUDGET,
            grid_half=1,
            stack_frames=2,
            out_dir=tmp_path / "staged",
        ),
        vision=mock_planted_vision(plant),
        logger=log,
        submit=False,
    )
    session.close()
    answer = result["answer"]
    assert answer is not None
    assert abs(answer["x"] - plant[0]) < 5e-6
    assert abs(answer["y"] - plant[1]) < 5e-6
    assert result["stage_limits"] == {
        "x_min": -FAKE_LIMIT_M,
        "x_max": FAKE_LIMIT_M,
        "y_min": -FAKE_LIMIT_M,
        "y_max": FAKE_LIMIT_M,
    }
    assert result["sharp"]["at_answer"] is True
    assert result["sharp"]["gate_ok"] is True
    for conv in result["conversions"]:
        assert abs(conv["stage_x"]) <= FAKE_LIMIT_M + 1e-6
        assert abs(conv["stage_y"]) <= FAKE_LIMIT_M + 1e-6


def test_coverage_hunt_finds_particle_far_from_start(tmp_path: Path):
    plant = (-1.6e-4, -1.2e-4)
    session = _clamped_session(plant)
    session.set(stageX=1.9e-4, stageY=1.9e-4)
    log = TraceLogger(tmp_path / "trace.jsonl", also_stdout=False)
    result = run_staged_hunt(
        session,
        config=StagedHuntConfig(
            task_id="try-hunt-particle-find",
            budget=PRACTICE_BUDGET,
            coarse_mag=200.0,
            coarse_coverage=True,
            stack_frames=2,
            out_dir=tmp_path / "staged",
        ),
        vision=mock_planted_vision(plant),
        logger=log,
        submit=False,
    )
    session.close()
    plan = _events(tmp_path / "trace.jsonl", "coarse_plan")
    assert plan and plan[0]["mode"] == "coverage"
    # FakeSEM: HFW 250 um, VFW 167 um at 200x over a 400 um range -> 2 x 3 views.
    # Search stops at the first kept hit, so vision may not visit every cell.
    assert plan[0]["n_cells"] == 6
    n_vision = len(_events(tmp_path / "trace.jsonl", "vision_coarse"))
    assert 1 <= n_vision <= 6
    answer = result["answer"]
    assert answer is not None
    assert abs(answer["x"] - plant[0]) < 5e-6
    assert abs(answer["y"] - plant[1]) < 5e-6
    assert result["sharp"]["gate_ok"] is True


def test_out_of_range_hits_are_dropped(tmp_path: Path):
    """A hit that converts to a pose past the stage range cannot be an answer."""

    def _edge_vision(
        gray: np.ndarray, spec: Any, readouts: Mapping[str, Any]
    ) -> tuple[list[VisionHit], dict[str, int], str]:
        del gray, readouts
        if float(spec.stage_x_m or 0.0) < 5.0e-5:
            return [], {"input_tokens": 0, "output_tokens": 0}, json.dumps({"detections": []})
        # Left frame edge is +HFW/2 in stage X: past the limit from an edge view.
        hit = VisionHit(
            u=0.0,
            v=float(spec.height_px) / 2.0,
            radius_px=8.0,
            label="edge",
            confidence=0.99,
            note="",
            object_class="particle",
            morphology="compact",
            on_geometry=False,
            keep=True,
        )
        raw = json.dumps({"detections": [hit.as_dict()]})
        return [hit], {"input_tokens": 0, "output_tokens": 0}, raw

    session = _clamped_session((0.0, 0.0))
    log = TraceLogger(tmp_path / "trace.jsonl", also_stdout=False)
    result = run_staged_hunt(
        session,
        config=StagedHuntConfig(
            task_id="try-hunt-particle-find",
            budget=PRACTICE_BUDGET,
            coarse_mag=200.0,
            coarse_coverage=True,
            stack_frames=2,
        ),
        vision=_edge_vision,
        logger=log,
        submit=True,
    )
    session.close()
    assert result["answer"] is None
    assert result["submitted"] is False
    assert session.last_submit is None
    dropped = sum(
        int(p.get("n_out_of_range") or 0)
        for p in _events(tmp_path / "trace.jsonl", "vision_coarse")
    )
    assert dropped >= 1


class _Refusal(RuntimeError):
    def __init__(self, status: int, code: str | None = None, retry_after: float | None = None):
        super().__init__(f"{status}: refused")
        self.status, self.code, self.retry_after = status, code, retry_after


def test_retry_delay_policy():
    assert retry_delay_s(_Refusal(503, "busy", retry_after=3), 0) == 3.0
    assert retry_delay_s(_Refusal(503, "busy"), 0) == 2.0
    assert retry_delay_s(_Refusal(503, "busy"), 2) == 8.0
    assert retry_delay_s(_Refusal(503, "busy"), 9) == 30.0
    assert retry_delay_s(_Refusal(429, "rate_limited", retry_after=120), 0) == 30.0
    assert retry_delay_s(_Refusal(503, "capacity", retry_after=30), 0) == 30.0
    # Status alone is not a retry. session_limit is a 429 that waiting cannot clear.
    assert retry_delay_s(_Refusal(503), 0) is None
    assert retry_delay_s(_Refusal(503), 2) is None
    assert retry_delay_s(_Refusal(503), 9) is None
    assert retry_delay_s(_Refusal(429, "session_limit", retry_after=5), 0) is None
    assert retry_delay_s(_Refusal(422, "instrument_refused"), 0) is None
    assert retry_delay_s(_Refusal(409, "run_over"), 0) is None
    assert retry_delay_s(ValueError("x"), 0) is None
    # a13's sentence is TwinError's message. The code attribute is what matches.
    assert retry_delay_s(RuntimeError("503: server busy, try again shortly"), 0) is None


def test_session_limit_is_not_retried(capsys: pytest.CaptureFixture[str]) -> None:
    calls = 0
    slept: list[float] = []

    def _request(method: str, path: str, **kw: Any) -> None:
        nonlocal calls
        calls += 1
        raise _Refusal(429, "session_limit", retry_after=5)

    with pytest.raises(_Refusal):
        with_retry(_request, attempts=4, sleep=slept.append)("POST", "/v1/sessions")
    assert calls == 1
    assert slept == []
    err = capsys.readouterr().err
    assert "session_limit" in err
    assert "close the leftover sandbox" in err


def test_with_retry_repeats_busy_then_returns():
    calls: list[tuple[str, str]] = []
    slept: list[float] = []

    def _request(method: str, path: str, **kw: Any) -> dict[str, Any]:
        calls.append((method, path))
        if len(calls) < 3:
            raise _Refusal(503, "busy", retry_after=1)
        return {"ok": True, **kw}

    wrapped = with_retry(_request, sleep=slept.append)
    assert wrapped("POST", "/v1/x", json={"a": 1}) == {"ok": True, "json": {"a": 1}}
    assert len(calls) == 3
    assert slept == [1.0, 1.0]


def test_with_retry_gives_up_and_passes_other_errors():
    slept: list[float] = []

    def _always_busy(method: str, path: str, **kw: Any) -> None:
        raise _Refusal(503, "busy", retry_after=0)

    with pytest.raises(_Refusal):
        with_retry(_always_busy, attempts=3, sleep=slept.append)("GET", "/v1/x")
    assert len(slept) == 2

    calls = 0

    def _refused(method: str, path: str, **kw: Any) -> None:
        nonlocal calls
        calls += 1
        raise _Refusal(422, "instrument_refused")

    with pytest.raises(_Refusal):
        with_retry(_refused, sleep=slept.append)("POST", "/v1/x")
    assert calls == 1
