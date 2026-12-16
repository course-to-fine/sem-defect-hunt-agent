"""Machine-score a particle-find sandbox adversity campaign for GO / NO-GO.

Does not start challenges or submit. Twin-graded correctness is out of scope.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


DEFAULT_MIN_STD = 5.0
# Twin stage travel (schema ``stageX`` / ``stageY`` min/max). Used when a
# result predates ``stage_limits``; the twin clamps requests past it silently.
DEFAULT_STAGE_LIMIT_M = 6.0e-4
STAGE_TOL_M = 0.5e-6


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _frame_std(path: Path) -> float | None:
    """Return frame std on an ~8-bit DN scale.

    ``save_png16`` writes uint16 SEM frames. ``Image.convert("L")`` collapses
    those to near-constant 8-bit values (false blank). Divide 16-bit by 256 so
    the default floor ($5$ DN) matches visual contrast.
    """
    if not path.is_file():
        return None
    arr = np.asarray(Image.open(path))
    if arr.ndim == 3:
        arr = arr.mean(axis=2)
    arr = arr.astype(np.float64)
    if arr.size == 0:
        return 0.0
    if float(arr.max()) > 255.0:
        arr = arr / 256.0
    return float(arr.std())


def _raw_hit_count(path: Path) -> int:
    if not path.is_file():
        return 0
    data = _load_json(path)
    hits = data.get("hits")
    if isinstance(hits, list) and hits:
        return len(hits)
    raw = data.get("raw")
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return 0
        dets = parsed.get("detections") if isinstance(parsed, dict) else None
        if isinstance(dets, list):
            return len(dets)
    return 0


def _answer_xy(result: dict[str, Any]) -> tuple[float, float] | None:
    """Proposed stage answer in metres, when the result carries one."""
    for key in ("answer", "proposed"):
        value = result.get(key)
        if not isinstance(value, dict):
            continue
        try:
            return float(value["x"]), float(value["y"])
        except (KeyError, TypeError, ValueError):
            continue
    return None


def _out_of_range(result: dict[str, Any]) -> str | None:
    """Reason text when the answer is a pose the stage cannot reach."""
    xy = _answer_xy(result)
    if xy is None:
        return None
    lim = result.get("stage_limits")
    if not isinstance(lim, dict):
        lim = {}
    bounds = (
        ("x", xy[0], "x_min", "x_max"),
        ("y", xy[1], "y_min", "y_max"),
    )
    for axis, value, lo_key, hi_key in bounds:
        lo = float(lim.get(lo_key, -DEFAULT_STAGE_LIMIT_M))
        hi = float(lim.get(hi_key, DEFAULT_STAGE_LIMIT_M))
        if not (lo - STAGE_TOL_M <= value <= hi + STAGE_TOL_M):
            return (
                f"answer {axis}={value * 1e6:.1f} um is outside the stage range "
                f"[{lo * 1e6:.0f}, {hi * 1e6:.0f}] um"
            )
    return None


def _trace_mid_hits(trial_dir: Path) -> int:
    path = trial_dir / "trace.jsonl"
    if not path.is_file():
        return 0
    best = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        ev = json.loads(line)
        if ev.get("kind") in ("vision_mid", "vision_mid_dual"):
            best = max(best, int((ev.get("payload") or {}).get("n_hits") or 0))
    return best


def score_trial(
    trial_dir: Path,
    *,
    min_frame_std: float = DEFAULT_MIN_STD,
) -> dict[str, Any]:
    result_path = trial_dir / "result.json"
    out: dict[str, Any] = {
        "trial": trial_dir.name,
        "positive": False,
        "reasons": [],
    }
    if not result_path.is_file():
        out["reasons"].append("missing result.json")
        return out
    result = _load_json(result_path)
    sharp = result.get("sharp") if isinstance(result.get("sharp"), dict) else {}
    answer = result.get("answer")
    gate_ok_raw = result.get("gate_ok")
    if gate_ok_raw is None:
        gate_ok_raw = sharp.get("gate_ok")
    if gate_ok_raw is None:
        # Older adversity results only stored gate_ok on the propose stage.
        for stage in result.get("stages") or []:
            if not isinstance(stage, dict):
                continue
            notes = stage.get("notes") if isinstance(stage.get("notes"), dict) else {}
            if stage.get("name") in ("propose", "submit") and "gate_ok" in notes:
                gate_ok_raw = notes.get("gate_ok")
                break
    gate_ok = bool(gate_ok_raw)
    out["ok"] = result.get("ok")
    out["answer"] = answer
    out["gate_ok"] = gate_ok
    out["early_abort"] = sharp.get("early_abort") or result.get("early_abort")

    staged = trial_dir / "staged"
    mid_png = staged / "mid_refine.png"
    refine_png = staged / "refine.png"
    mid_std = _frame_std(mid_png)
    refine_std = _frame_std(refine_png)
    out["mid_std"] = mid_std
    out["refine_std"] = refine_std

    mid_hits = max(
        _raw_hit_count(staged / "mid_refine_raw.json"),
        _raw_hit_count(staged / "mid_refine_bse_raw.json"),
        _trace_mid_hits(trial_dir),
    )
    refine_hits = _raw_hit_count(staged / "refine_raw.json")
    out["mid_hits"] = mid_hits
    out["refine_hits"] = refine_hits

    reasons: list[str] = []
    if answer is None:
        reasons.append("answer is null")
    range_reason = _out_of_range(result)
    out["in_stage_range"] = range_reason is None
    if range_reason:
        reasons.append(range_reason)
    if not gate_ok:
        reasons.append("gate_ok is false")
    if mid_hits < 1:
        reasons.append("mid hits < 1")
    if refine_hits < 1:
        reasons.append("refine hits < 1")
    if mid_std is None:
        reasons.append("missing mid_refine.png")
    elif mid_std < float(min_frame_std):
        reasons.append(f"mid frame blank/low-std ({mid_std:.2f} < {min_frame_std})")

    out["positive"] = not reasons
    out["reasons"] = reasons
    return out


def score_campaign(
    campaign_dir: Path,
    *,
    min_positive: int = 1,
    min_frame_std: float = DEFAULT_MIN_STD,
) -> dict[str, Any]:
    campaign_dir = campaign_dir.resolve()
    trials = sorted(p for p in campaign_dir.glob("trial-*") if p.is_dir())
    scored = [
        score_trial(t, min_frame_std=min_frame_std) for t in trials
    ]
    n_pos = sum(1 for s in scored if s.get("positive"))
    verdict = "GO" if n_pos >= int(min_positive) and scored else "NO-GO"
    if not scored:
        verdict = "NO-GO"
    return {
        "campaign": str(campaign_dir),
        "verdict": verdict,
        "min_positive": int(min_positive),
        "n_trials": len(scored),
        "n_positive": n_pos,
        "trials": scored,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Score particle-find sandbox adversity campaign (GO/NO-GO)."
    )
    p.add_argument(
        "campaign",
        type=Path,
        help="Campaign directory (traces/adversity-try-hunt-particle-find-…)",
    )
    p.add_argument("--min-positive", type=int, default=1)
    p.add_argument("--min-frame-std", type=float, default=DEFAULT_MIN_STD)
    p.add_argument("--json-out", type=Path, default=None)
    args = p.parse_args(argv)

    report = score_campaign(
        args.campaign,
        min_positive=args.min_positive,
        min_frame_std=args.min_frame_std,
    )
    text = json.dumps(report, indent=2)
    print(text)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(text + "\n", encoding="utf-8")
    return 0 if report.get("verdict") == "GO" else 1


if __name__ == "__main__":
    sys.exit(main())
