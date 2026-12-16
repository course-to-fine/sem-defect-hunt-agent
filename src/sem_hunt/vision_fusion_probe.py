"""Three-arm Sonnet locate probe: ETD-only vs dual-PNG vs false-color.

Replays saved mid ETD+BSE pairs. No instrument session, no challenge start,
no submit.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from PIL import Image

from sem_hunt.staged_hunt import StagedHuntConfig, _apply_hit_filters
from sem_hunt.vision_detect import (
    VisionHit,
    _DEFAULT_MODEL,
    add_usage,
    falsecolor_etd_bse,
    load_challenge_briefing,
    load_gray_image,
    locate_views,
)
from sem_hunt.vision_prompts import LOCATE_PROMPT_VERSION, LocatePromptSpec

_REPO_ROOT = Path(__file__).resolve().parents[2]
_CAMPAIGN = (
    _REPO_ROOT
    / "traces"
    / "adversity-try-hunt-particle-find-20261216T110044Z"
)
# Frozen before the calls. Historical hits only chose these frames.
FROZEN_PAIRS: tuple[dict[str, str], ...] = (
    {"trial": "trial-000-seed599831", "role": "anchor"},
    {"trial": "trial-001-seed437939", "role": "anchor"},
    {"trial": "trial-002-seed791655", "role": "gain"},
)
MATCH_PX = 80.0
TASK_ID = "try-hunt-particle-find"
# Deep mid mag and the hunt's hfw fallback when readouts are absent.
MID_MAG = 400.0
_HFW_AT_1X_M = 0.127
_MIN_RADIUS_PX = 4.0
_MIN_CONFIDENCE = 0.25


def _kept_points(arm: Mapping[str, Any]) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for hit in arm.get("kept") or []:
        points.append((float(hit["u"]), float(hit["v"])))
    return points


def _within(
    left: Sequence[tuple[float, float]],
    right: Sequence[tuple[float, float]],
    tol_px: float,
) -> bool:
    limit = float(tol_px) * float(tol_px)
    for ua, va in left:
        for ub, vb in right:
            du = ua - ub
            dv = va - vb
            if du * du + dv * dv <= limit:
                return True
    return False


def score_fusion_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    match_px: float = MATCH_PX,
) -> dict[str, Any]:
    """Win only if fused matches both anchors and is the only hit on the gain frame."""
    reasons: list[str] = []
    n_anchor = 0
    n_gain = 0
    for row in rows:
        role = str(row.get("role") or "")
        trial = str(row.get("trial") or "?")
        arms = row.get("arms") or {}
        etd = _kept_points(arms.get("etd") or {})
        dual = _kept_points(arms.get("dual_png") or {})
        fused = _kept_points(arms.get("falsecolor") or {})
        if role == "anchor":
            n_anchor += 1
            if not etd:
                reasons.append(f"{trial}: ETD arm kept 0 on an anchor")
            elif not fused:
                reasons.append(f"{trial}: fused arm kept 0 on an anchor")
            elif not _within(etd, fused, match_px):
                reasons.append(
                    f"{trial}: fused kept hit is farther than {match_px:g} px "
                    "from the ETD kept hit"
                )
        elif role == "gain":
            n_gain += 1
            if not fused:
                reasons.append(f"{trial}: fused arm kept 0 on the gain frame")
            if etd:
                reasons.append(
                    f"{trial}: ETD arm kept {len(etd)} on the gain frame"
                )
            if dual:
                reasons.append(
                    f"{trial}: dual-PNG arm kept {len(dual)} on the gain frame"
                )
        else:
            reasons.append(f"{trial}: unknown role {role}")
    if n_anchor < 1:
        reasons.append("no anchor frame")
    if n_gain < 1:
        reasons.append("no gain frame")
    return {
        "win": not reasons,
        "reasons": reasons,
        "match_px": float(match_px),
        "n_anchor": n_anchor,
        "n_gain": n_gain,
    }


def _filter_hits(hits: Sequence[VisionHit]) -> list[dict[str, Any]]:
    cfg = StagedHuntConfig(
        task_id=TASK_ID,
        min_radius_px=_MIN_RADIUS_PX,
        min_confidence=_MIN_CONFIDENCE,
        reject_geometry=True,
        max_radius_px=0.0,
    )
    raw = [hit.as_dict() for hit in hits]
    kept = _apply_hit_filters(raw, cfg=cfg, apply_max_radius=False)
    slim: list[dict[str, Any]] = []
    for hit in kept:
        slim.append(
            {
                "u": hit.get("u"),
                "v": hit.get("v"),
                "radius_px": hit.get("radius_px"),
                "confidence": hit.get("confidence"),
                "object_class": hit.get("object_class"),
                "morphology": hit.get("morphology"),
                "keep": hit.get("keep"),
            }
        )
    return slim


def _base_spec(gray: np.ndarray, briefing: str) -> LocatePromptSpec:
    height, width = int(gray.shape[0]), int(gray.shape[1])
    hfw = _HFW_AT_1X_M / MID_MAG
    pixel = hfw / float(width) if width else None
    return LocatePromptSpec(
        task_id=TASK_ID,
        briefing=briefing,
        width_px=width,
        height_px=height,
        mag=MID_MAG,
        hfw_m=hfw,
        pixel_m=pixel,
    )


def _arm_specs(base: LocatePromptSpec) -> dict[str, tuple[LocatePromptSpec, str]]:
    """Return arm name → (spec, how the views are built)."""
    return {
        "etd": (
            LocatePromptSpec(
                task_id=base.task_id,
                briefing=base.briefing,
                width_px=base.width_px,
                height_px=base.height_px,
                detectors=("etd",),
                mag=base.mag,
                hfw_m=base.hfw_m,
                pixel_m=base.pixel_m,
            ),
            "etd",
        ),
        "dual_png": (
            LocatePromptSpec(
                task_id=base.task_id,
                briefing=base.briefing,
                width_px=base.width_px,
                height_px=base.height_px,
                detectors=("ETD", "BSE"),
                mag=base.mag,
                hfw_m=base.hfw_m,
                pixel_m=base.pixel_m,
            ),
            "dual_png",
        ),
        "falsecolor": (
            LocatePromptSpec(
                task_id=base.task_id,
                briefing=base.briefing,
                width_px=base.width_px,
                height_px=base.height_px,
                detectors=("etd", "bse"),
                mag=base.mag,
                hfw_m=base.hfw_m,
                pixel_m=base.pixel_m,
                fusion="falsecolor",
            ),
            "falsecolor",
        ),
    }


def _views_for(
    kind: str,
    etd: np.ndarray,
    bse: np.ndarray,
    fused: np.ndarray,
) -> list[tuple[str, np.ndarray]]:
    if kind == "etd":
        return [("", etd)]
    if kind == "dual_png":
        return [("ETD", etd), ("BSE", bse)]
    if kind == "falsecolor":
        return [("", fused)]
    raise ValueError(f"unknown arm {kind}")


def run_fusion_probe(
    *,
    campaign_dir: Path | None = None,
    pairs: Sequence[Mapping[str, str]] | None = None,
    out_dir: Path | None = None,
    model: str = _DEFAULT_MODEL,
    api_key: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run the frozen three-arm replay and write ``result.json``."""
    root = Path(campaign_dir) if campaign_dir is not None else _CAMPAIGN
    chosen = list(pairs) if pairs is not None else list(FROZEN_PAIRS)
    if out_dir is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out_dir = _REPO_ROOT / "traces" / f"vision-fusion-probe-{stamp}"
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    briefing = "" if dry_run else load_challenge_briefing(TASK_ID)
    usage_total: dict[str, int] = {}
    rows: list[dict[str, Any]] = []

    for pair in chosen:
        trial = str(pair["trial"])
        role = str(pair["role"])
        staged = root / trial / "staged"
        etd_path = staged / "mid_refine.png"
        bse_path = staged / "mid_refine_bse.png"
        if not etd_path.is_file() or not bse_path.is_file():
            raise FileNotFoundError(f"missing mid pair under {staged}")
        etd = load_gray_image(etd_path)
        bse = load_gray_image(bse_path)
        fused = falsecolor_etd_bse(etd, bse)
        pair_dir = out_dir / trial
        pair_dir.mkdir(parents=True, exist_ok=True)
        Image.fromarray(fused, mode="RGB").save(pair_dir / "falsecolor.png")

        base = _base_spec(etd, briefing)
        arms: dict[str, Any] = {}
        for name, (spec, kind) in _arm_specs(base).items():
            if dry_run:
                hits: list[VisionHit] = []
                usage: dict[str, int] = {}
                raw = '{"detections":[]}'
            else:
                hits, usage, raw = locate_views(
                    _views_for(kind, etd, bse, fused),
                    spec,
                    model=model,
                    api_key=api_key,
                )
            usage_total = add_usage(usage_total, usage)
            kept = _filter_hits(hits)
            arm = {
                "n_raw": len(hits),
                "n_kept": len(kept),
                "kept": kept,
                "hits": [hit.as_dict() for hit in hits],
                "usage": usage,
                "fusion": spec.fusion,
                "detectors": list(spec.detectors),
                "prompt_version": LOCATE_PROMPT_VERSION,
            }
            arms[name] = arm
            (pair_dir / f"{name}.json").write_text(
                json.dumps({**arm, "raw": raw}, indent=2, default=str) + "\n",
                encoding="utf-8",
            )
        rows.append(
            {
                "trial": trial,
                "role": role,
                "etd": str(etd_path),
                "bse": str(bse_path),
                "falsecolor_png": str(pair_dir / "falsecolor.png"),
                "arms": arms,
            }
        )

    scored = score_fusion_rows(rows)
    result = {
        "ok": True,
        "model": "dry-run" if dry_run else model,
        "task_id": TASK_ID,
        "prompt_version": LOCATE_PROMPT_VERSION,
        "campaign": str(root),
        "out": str(out_dir),
        "dry_run": bool(dry_run),
        "usage": usage_total,
        **scored,
        "pairs": [
            {
                "trial": row["trial"],
                "role": row["role"],
                "arms": {
                    name: {
                        "n_raw": arm["n_raw"],
                        "n_kept": arm["n_kept"],
                        "kept": arm["kept"],
                        "usage": arm["usage"],
                    }
                    for name, arm in row["arms"].items()
                },
            }
            for row in rows
        ],
    }
    (out_dir / "result.json").write_text(
        json.dumps(result, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sem-hunt-vision-fusion-probe",
        description=(
            "Replay three saved mid ETD+BSE pairs as ETD-only, dual-PNG, "
            "and one false-color image. No session and no submit."
        ),
    )
    parser.add_argument("--campaign", type=Path, default=_CAMPAIGN)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--model", default=_DEFAULT_MODEL)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = run_fusion_probe(
            campaign_dir=args.campaign,
            out_dir=args.out_dir,
            model=args.model,
            dry_run=bool(args.dry_run),
        )
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}, default=str), file=sys.stderr)
        return 1
    summary = {
        "ok": True,
        "win": result["win"],
        "reasons": result["reasons"],
        "out": result["out"],
        "usage": result["usage"],
        "pairs": [
            {
                "trial": pair["trial"],
                "role": pair["role"],
                "n_kept": {
                    name: arm["n_kept"] for name, arm in pair["arms"].items()
                },
            }
            for pair in result["pairs"]
        ],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
