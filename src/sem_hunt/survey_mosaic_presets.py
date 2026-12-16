"""Run a small fixed table of instrument presets as sandbox mosaics.

Uses borders / overview from an existing map (e.g. traces/survey-mems-mosaic).
Does not start challenges. Stops between presets if the instrument budget is
exhausted.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sem_hunt.survey_hires import (
    _DEFAULT_HIRES_DWELL_S,
    _DEFAULT_MOSAIC_MAG,
    _DEFAULT_MOSAIC_STEP_HFW,
    run_hires_pass,
)
from sem_hunt.survey_map import DEFAULT_SURVEY_DETECTOR, DEFAULT_SURVEY_HV
from sem_hunt.trace import TraceLogger


@dataclass(frozen=True)
class MosaicPreset:
    id: str
    hv: float
    detector: str
    dwell_s: float
    mag: float
    frames: int


# Sandbox A/B table — not exhaustive (plan: ~3–4 runs).
DEFAULT_PRESETS: tuple[MosaicPreset, ...] = (
    MosaicPreset("etd_15kv", 15000.0, "etd", 5e-6, 500.0, 2),
    MosaicPreset("etd_5kv", 5000.0, "etd", 5e-6, 500.0, 2),
    MosaicPreset("bse_15kv", 15000.0, "bse", 5e-6, 500.0, 2),
    MosaicPreset("etd_15kv_dwell", 15000.0, "etd", 1e-5, 500.0, 2),
)


def _load_map(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"map must be a JSON object: {path}")
    return data


def _resolve_from_map(src: Path) -> tuple[Path, Path, dict[str, Any]]:
    if src.is_dir():
        map_path = src / "map.json"
        src_dir = src
    else:
        map_path = src
        src_dir = src.parent
    if not map_path.is_file():
        raise FileNotFoundError(f"missing {map_path}")
    source_map = _load_map(map_path)
    source_map["_run_dir"] = str(src_dir)
    return map_path, src_dir, source_map


def preset_by_id(preset_id: str) -> MosaicPreset:
    for p in DEFAULT_PRESETS:
        if p.id == preset_id:
            return p
    raise KeyError(f"unknown preset id: {preset_id!r}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-survey-mosaic-presets",
        description=(
            "Acquire full-extent mosaics for a small HV/detector/dwell preset "
            "table (sandbox only)."
        ),
    )
    p.add_argument(
        "--from-map",
        type=Path,
        required=True,
        help="Existing survey map.json or run dir (borders + overview).",
    )
    p.add_argument(
        "--out-root",
        type=Path,
        default=None,
        help="Parent for traces/survey-*-<id>/ (default: sibling of from-map).",
    )
    p.add_argument(
        "--only",
        nargs="+",
        default=None,
        help="Subset of preset ids (default: all).",
    )
    p.add_argument("--specimen", default=None)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument(
        "--mosaic-step-hfw",
        type=float,
        default=_DEFAULT_MOSAIC_STEP_HFW,
    )
    p.add_argument("--mosaic-step-m", type=float, default=None)
    p.add_argument("--autofocus-every", type=int, default=1)
    p.add_argument("--max-tiles", type=int, default=80)
    p.add_argument(
        "--max-instrument-s",
        type=float,
        default=1800.0,
        help="Per-preset instrument-time cap (default 1800).",
    )
    p.add_argument(
        "--max-total-instrument-s",
        type=float,
        default=7200.0,
        help="Stop remaining presets after this many instrument seconds.",
    )
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        map_path, src_dir, source_map = _resolve_from_map(Path(args.from_map))
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1

    out_root = Path(args.out_root) if args.out_root else src_dir.parent
    out_root.mkdir(parents=True, exist_ok=True)
    base_name = src_dir.name  # e.g. survey-mems-mosaic

    if args.only:
        try:
            presets = [preset_by_id(pid) for pid in args.only]
        except KeyError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
            return 1
    else:
        presets = list(DEFAULT_PRESETS)

    specimen = args.specimen or source_map.get("specimen") or "mems"
    seed = args.seed if args.seed is not None else source_map.get("seed") or 1
    batch_log = TraceLogger(
        out_root / f"{base_name}-presets.jsonl",
        also_stdout=not args.quiet,
    )
    results: list[dict[str, Any]] = []
    total_instrument_s = 0.0
    session = None
    overall_ok = True

    try:
        if args.dry_run:
            from sem_hunt.backends.fake import FakeSurveySession

            session = FakeSurveySession(seed=int(seed))
            batch_log.event("sandbox_open", {"mode": "dry-run", "specimen": specimen})
        else:
            from sem_hunt.backends.twin import SemTwinSession, load_dotenv, ping_info

            load_dotenv()
            info = ping_info()
            batch_log.event("ping", {"version": info.get("version"), "ok": True})
            session = SemTwinSession.open_sandbox(specimen=specimen, seed=int(seed))
            batch_log.event(
                "sandbox_open",
                {"mode": session.mode, "specimen": specimen, "seed": seed},
            )

        for preset in presets:
            if total_instrument_s >= float(args.max_total_instrument_s):
                batch_log.event(
                    "presets_budget_exhausted",
                    {"total_instrument_s": total_instrument_s},
                )
                results.append(
                    {
                        "id": preset.id,
                        "ok": False,
                        "skipped": True,
                        "reason": "max-total-instrument-s",
                    }
                )
                overall_ok = False
                break

            out_dir = out_root / f"{base_name}-{preset.id}"
            out_dir.mkdir(parents=True, exist_ok=True)
            # Carry overview if present for first review before rebuild.
            for name in ("overview.png",):
                src_f = src_dir / name
                dst_f = out_dir / name
                if src_f.is_file() and not dst_f.is_file():
                    dst_f.write_bytes(src_f.read_bytes())

            t0 = float(session.time_s_used)
            batch_log.event(
                "preset_start",
                {
                    "id": preset.id,
                    "hv": preset.hv,
                    "detector": preset.detector,
                    "dwell_s": preset.dwell_s,
                    "mag": preset.mag,
                    "frames": preset.frames,
                    "out": str(out_dir),
                },
            )
            try:
                survey = run_hires_pass(
                    session,
                    out_dir,
                    source_map=source_map,
                    specimen=specimen,
                    seed=int(seed),
                    hires_mag=float(preset.mag),
                    frames=int(preset.frames),
                    combine="median",
                    dwell_s=float(preset.dwell_s),
                    mosaic=True,
                    mosaic_step_hfw=float(args.mosaic_step_hfw),
                    mosaic_step_m=args.mosaic_step_m,
                    autofocus_every=int(args.autofocus_every),
                    hv=float(preset.hv),
                    detector=str(preset.detector),
                    max_tiles=int(args.max_tiles),
                    max_instrument_s=float(args.max_instrument_s),
                    preset_id=preset.id,
                    logger=TraceLogger(
                        out_dir / "survey.jsonl",
                        also_stdout=not args.quiet,
                    ),
                )
                dt = float(session.time_s_used) - t0
                total_instrument_s += max(0.0, dt)
                entry = {
                    "id": preset.id,
                    "ok": True,
                    "out": str(out_dir),
                    "n_tiles": len(survey.tiles),
                    "n_hires": sum(1 for t in survey.tiles if t.phase == "hires"),
                    "instrument_s": dt,
                    "hv": preset.hv,
                    "detector": preset.detector,
                    "dwell_s": preset.dwell_s,
                    "mag": preset.mag,
                    "review": str(out_dir / "review.html"),
                }
                results.append(entry)
                batch_log.event("preset_done", entry)
            except Exception as exc:  # noqa: BLE001
                overall_ok = False
                entry = {
                    "id": preset.id,
                    "ok": False,
                    "out": str(out_dir),
                    "error": str(exc),
                }
                results.append(entry)
                batch_log.event("preset_error", entry)
                # Continue to next preset unless session is dead.
                continue

    except Exception as exc:  # noqa: BLE001
        overall_ok = False
        batch_log.event("error", {"error": str(exc)})
        print(
            json.dumps(
                {"ok": False, "error": str(exc), "results": results},
                indent=2,
                default=str,
            ),
            file=sys.stderr,
        )
        return 1
    finally:
        if session is not None:
            try:
                session.close()
                batch_log.event("sandbox_close")
            except Exception:  # noqa: BLE001
                pass

    summary = {
        "ok": overall_ok and all(r.get("ok") for r in results if not r.get("skipped")),
        "from_map": str(map_path),
        "dry_run": bool(args.dry_run),
        "total_instrument_s": total_instrument_s,
        "defaults_hv": DEFAULT_SURVEY_HV,
        "defaults_detector": DEFAULT_SURVEY_DETECTOR,
        "defaults_dwell": _DEFAULT_HIRES_DWELL_S,
        "defaults_mag": _DEFAULT_MOSAIC_MAG,
        "results": results,
    }
    print(json.dumps(summary, indent=2, default=str))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
