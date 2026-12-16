"""Machine GO/NO-GO scorer for particle-find sandbox campaigns."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from sem_hunt.sandbox_validate_particle import score_campaign, score_trial


def _write_png(path: Path, *, std: float = 20.0, bit16: bool = False) -> None:
    rng = np.random.default_rng(0)
    arr = (128 + rng.normal(0, std, size=(64, 64))).clip(0, 255)
    if bit16:
        Image.fromarray((arr * 256).astype(np.uint16)).save(path)
    else:
        Image.fromarray(arr.astype(np.uint8), mode="L").save(path)


def _trial(
    root: Path,
    name: str,
    *,
    answer: dict | None,
    gate_ok: bool,
    mid_hits: int,
    refine_hits: int,
    mid_std: float = 20.0,
) -> Path:
    d = root / name
    staged = d / "staged"
    staged.mkdir(parents=True)
    (d / "result.json").write_text(
        json.dumps(
            {
                "ok": answer is not None,
                "answer": answer,
                "gate_ok": gate_ok,
                "sharp": {"gate_ok": gate_ok, "early_abort": None if gate_ok else "mid_miss"},
            }
        ),
        encoding="utf-8",
    )
    _write_png(staged / "mid_refine.png", std=mid_std)
    _write_png(staged / "refine.png", std=mid_std)
    (staged / "mid_refine_raw.json").write_text(
        json.dumps({"hits": [{"u": 1, "v": 1}] * mid_hits, "raw": "{}"}),
        encoding="utf-8",
    )
    (staged / "refine_raw.json").write_text(
        json.dumps({"hits": [{"u": 1, "v": 1}] * refine_hits, "raw": "{}"}),
        encoding="utf-8",
    )
    return d


def test_score_trial_positive(tmp_path: Path):
    d = _trial(
        tmp_path,
        "trial-000",
        answer={"x": 1e-4, "y": 2e-4},
        gate_ok=True,
        mid_hits=1,
        refine_hits=1,
    )
    s = score_trial(d)
    assert s["positive"] is True
    assert s["reasons"] == []


def test_score_trial_blank_mid(tmp_path: Path):
    d = _trial(
        tmp_path,
        "trial-000",
        answer={"x": 1e-4, "y": 2e-4},
        gate_ok=True,
        mid_hits=1,
        refine_hits=1,
        mid_std=0.5,
    )
    s = score_trial(d, min_frame_std=5.0)
    assert s["positive"] is False
    assert any("blank" in r or "low-std" in r for r in s["reasons"])


def test_score_trial_uint16_png_not_false_blank(tmp_path: Path):
    """16-bit mid frames must not look blank after convert('L') collapse."""
    d = _trial(
        tmp_path,
        "trial-000",
        answer={"x": 1e-4, "y": 2e-4},
        gate_ok=True,
        mid_hits=1,
        refine_hits=1,
        mid_std=20.0,
    )
    staged = d / "staged"
    _write_png(staged / "mid_refine.png", std=20.0, bit16=True)
    _write_png(staged / "refine.png", std=20.0, bit16=True)
    # Old convert('L') path would report ~0–2 std; fixed path stays ≥5.
    s = score_trial(d, min_frame_std=5.0)
    assert s["mid_std"] is not None and s["mid_std"] >= 5.0
    assert s["positive"] is True


def test_score_trial_gate_ok_from_propose_stage(tmp_path: Path):
    """Adversity used to omit top-level gate_ok; propose stage still has it."""
    d = tmp_path / "trial-000"
    staged = d / "staged"
    staged.mkdir(parents=True)
    (d / "result.json").write_text(
        json.dumps(
            {
                "ok": True,
                "answer": {"x": 1e-4, "y": 2e-4},
                "stages": [
                    {"name": "propose", "notes": {"answer": {"x": 1e-4, "y": 2e-4}, "gate_ok": True}},
                ],
            }
        ),
        encoding="utf-8",
    )
    _write_png(staged / "mid_refine.png", std=20.0)
    _write_png(staged / "refine.png", std=20.0)
    (staged / "mid_refine_raw.json").write_text(
        json.dumps({"hits": [{"u": 1, "v": 1}], "raw": "{}"}),
        encoding="utf-8",
    )
    (staged / "refine_raw.json").write_text(
        json.dumps({"hits": [{"u": 1, "v": 1}], "raw": "{}"}),
        encoding="utf-8",
    )
    s = score_trial(d)
    assert s["gate_ok"] is True
    assert s["positive"] is True


def test_score_campaign_go_nogo(tmp_path: Path):
    camp = tmp_path / "adversity-try-hunt-particle-find-test"
    camp.mkdir()
    _trial(
        camp,
        "trial-000-seed1",
        answer=None,
        gate_ok=False,
        mid_hits=0,
        refine_hits=0,
    )
    report = score_campaign(camp, min_positive=1)
    assert report["verdict"] == "NO-GO"
    _trial(
        camp,
        "trial-001-seed2",
        answer={"x": 0.0, "y": 0.0},
        gate_ok=True,
        mid_hits=2,
        refine_hits=1,
    )
    report2 = score_campaign(camp, min_positive=1)
    assert report2["verdict"] == "GO"
    assert report2["n_positive"] == 1


def test_score_trial_rejects_answer_past_stage_range(tmp_path: Path):
    """Phase-2 GO before 2026-12-16 counted poses the stage cannot reach."""
    d = _trial(
        tmp_path,
        "trial-000",
        answer={"x": -1.3916e-3, "y": 2.0e-4},
        gate_ok=True,
        mid_hits=1,
        refine_hits=1,
    )
    scored = score_trial(d)
    assert scored["positive"] is False
    assert scored["in_stage_range"] is False
    assert any("outside the stage range" in r for r in scored["reasons"])

    ok = _trial(
        tmp_path,
        "trial-001",
        answer={"x": -4.515e-4, "y": 2.115e-4},
        gate_ok=True,
        mid_hits=1,
        refine_hits=1,
    )
    scored_ok = score_trial(ok)
    assert scored_ok["positive"] is True
    assert scored_ok["in_stage_range"] is True


def test_score_trial_uses_result_stage_limits(tmp_path: Path):
    d = _trial(
        tmp_path,
        "trial-000",
        answer={"x": 3.0e-4, "y": 0.0},
        gate_ok=True,
        mid_hits=1,
        refine_hits=1,
    )
    path = d / "result.json"
    result = json.loads(path.read_text(encoding="utf-8"))
    result["stage_limits"] = {"x_min": -2e-4, "x_max": 2e-4, "y_min": -2e-4, "y_max": 2e-4}
    path.write_text(json.dumps(result), encoding="utf-8")
    scored = score_trial(d)
    assert scored["positive"] is False
    assert any("outside the stage range" in r for r in scored["reasons"])
