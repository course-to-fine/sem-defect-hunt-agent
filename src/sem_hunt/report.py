"""Plaintext markdown campaign reports (replace interactive review.html).

Reports live beside PNGs under ``traces/`` so ``![…](relative.png)`` renders
in Cursor / GFM. Representative frames are embedded; full collections are linked.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

_MAX_REP_TILES = 4
_MAX_LINK_LIST = 40
_MAX_CANDIDATES = 12


def _load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object: {path}")
    return data


def _rel(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _exists_rel(run_dir: Path, rel: str) -> bool:
    return (run_dir / rel).is_file()


def _md_escape_cell(text: Any) -> str:
    s = str(text).replace("|", "\\|").replace("\n", " ")
    return s


def _img(rel: str, alt: str) -> str:
    return f"![{alt}]({rel})"


def _link(rel: str, label: str | None = None) -> str:
    return f"[{label or rel}]({rel})"


def _fmt_m(value: Any) -> str:
    try:
        return f"{float(value):.6e}"
    except (TypeError, ValueError):
        return str(value)


def _fmt_sci(value: Any, unit: str = "") -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    body = f"{v:.4g}"
    if unit:
        return f"${body}\\,\\mathrm{{{unit}}}$"
    return f"${body}$"


def pick_representative_tiles(
    tiles: Sequence[Mapping[str, Any]],
    *,
    max_n: int = _MAX_REP_TILES,
) -> list[dict[str, Any]]:
    """Prefer hires/BSE and high-score tiles for embeds."""
    phase_rank = {
        "hires": 0,
        "ladder": 1,
        "candidate": 2,
        "pitch": 3,
        "overview": 4,
    }

    def key(t: Mapping[str, Any]) -> tuple:
        det = str(t.get("detector") or "").lower()
        bse = 0 if det == "bse" else 1
        return (
            phase_rank.get(str(t.get("phase")), 9),
            bse,
            -float(t.get("score") or 0),
            -float(t.get("mag") or 0),
            int(t.get("index") or 0),
        )

    sorted_tiles = sorted(tiles, key=key)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for t in sorted_tiles:
        path = str(t.get("path") or "")
        if not path or path in seen:
            continue
        seen.add(path)
        out.append(dict(t))
        if len(out) >= max_n:
            break
    return out


def write_survey_report(run_dir: Path | str) -> Path:
    """Write ``report.md`` beside ``map.json`` in a survey run directory."""
    run_dir = Path(run_dir)
    map_path = run_dir / "map.json"
    if not map_path.is_file():
        raise FileNotFoundError(f"missing map.json in {run_dir}")
    data = _load_json(map_path)
    tiles = list(data.get("tiles") or [])
    candidates = list(data.get("candidates") or [])
    borders = data.get("borders")
    lattice = data.get("lattice")
    run_meta = data.get("run") if isinstance(data.get("run"), dict) else {}
    timing = data.get("timing") if isinstance(data.get("timing"), dict) else {}
    if not timing and isinstance(run_meta.get("timing"), dict):
        timing = run_meta["timing"]

    lines: list[str] = []
    lines.append(f"# Survey report — `{run_dir.name}`")
    lines.append("")
    lines.append("| | |")
    lines.append("| --- | --- |")
    lines.append(f"| Specimen | `{_md_escape_cell(data.get('specimen'))}` |")
    lines.append(f"| Seed | `{_md_escape_cell(data.get('seed'))}` |")
    if run_meta.get("kind"):
        lines.append(f"| Kind | `{_md_escape_cell(run_meta.get('kind'))}` |")
    if run_meta.get("preset_id"):
        lines.append(f"| Preset | `{_md_escape_cell(run_meta.get('preset_id'))}` |")
    if timing.get("actions") is not None:
        lines.append(f"| Actions | {int(timing['actions'])} |")
    if timing.get("instrument_s") is not None:
        lines.append(
            f"| Instrument time | {_fmt_sci(timing.get('instrument_s'), 's')} |"
        )
    lines.append("")

    # Overview + highlights
    lines.append("## Overview")
    lines.append("")
    if (run_dir / "overview.png").is_file():
        lines.append(_img("overview.png", "overview mosaic"))
        lines.append("")
    else:
        lines.append("_No `overview.png` in this run._")
        lines.append("")

    for hl in ("vision/mosaic_highlight.png", "detect/mosaic_highlight.png"):
        if _exists_rel(run_dir, hl):
            lines.append(f"### {_md_escape_cell(hl)}")
            lines.append("")
            lines.append(_img(hl, Path(hl).stem))
            lines.append("")

    reps = pick_representative_tiles(tiles)
    lines.append("## Representative tiles")
    lines.append("")
    if not reps:
        lines.append("_No tiles recorded._")
        lines.append("")
    else:
        for t in reps:
            path = str(t.get("path"))
            if not _exists_rel(run_dir, path):
                continue
            cap = (
                f"tile {t.get('index')} · phase={t.get('phase')} · "
                f"mag={t.get('mag')} · det={t.get('detector')}"
            )
            lines.append(f"### {_md_escape_cell(cap)}")
            lines.append("")
            lines.append(_img(path, cap))
            lines.append("")
            lines.append(
                f"Stage $x={_fmt_m(t.get('stage_x'))}\\,\\mathrm{{m}}$, "
                f"$y={_fmt_m(t.get('stage_y'))}\\,\\mathrm{{m}}$."
            )
            lines.append("")

    # Tables
    lines.append("## Borders")
    lines.append("")
    if isinstance(borders, dict) and borders:
        lines.append("| | $\\mathrm{m}$ |")
        lines.append("| --- | --- |")
        for k in ("x_min", "x_max", "y_min", "y_max"):
            if k in borders:
                lines.append(f"| `{k}` | {_fmt_m(borders[k])} |")
        lines.append("")
    else:
        lines.append("_Borders not measured._")
        lines.append("")

    lines.append("## Lattice")
    lines.append("")
    if isinstance(lattice, dict) and lattice:
        lines.append("| | |")
        lines.append("| --- | --- |")
        for k, v in lattice.items():
            lines.append(f"| `{_md_escape_cell(k)}` | {_md_escape_cell(v)} |")
        lines.append("")
    else:
        lines.append("_Lattice not measured / uncertain._")
        lines.append("")

    lines.append("## Candidates")
    lines.append("")
    if not candidates:
        lines.append("_No candidates._")
        lines.append("")
    else:
        lines.append("| Rank | Label | Score | Stage $x$ [m] | Stage $y$ [m] | Tile |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        ranked = sorted(
            candidates, key=lambda c: -float(c.get("score") or 0)
        )[:_MAX_CANDIDATES]
        for i, c in enumerate(ranked, start=1):
            tile = c.get("tile_path") or ""
            tile_cell = _link(str(tile)) if tile and _exists_rel(run_dir, str(tile)) else "—"
            lines.append(
                "| "
                + " | ".join(
                    [
                        str(i),
                        _md_escape_cell(c.get("label") or ""),
                        _md_escape_cell(c.get("score")),
                        _fmt_m(c.get("stage_x")),
                        _fmt_m(c.get("stage_y")),
                        tile_cell,
                    ]
                )
                + " |"
            )
        if len(candidates) > _MAX_CANDIDATES:
            lines.append("")
            lines.append(
                f"_Showing {_MAX_CANDIDATES} of {len(candidates)} candidates._"
            )
        lines.append("")

    # Budget block if present
    be = data.get("budget_estimate") or run_meta.get("budget_estimate")
    bd = data.get("budget_delta") or run_meta.get("budget_delta")
    if be or bd:
        lines.append("## Budget")
        lines.append("")
        if be:
            lines.append("```json")
            lines.append(json.dumps(be, indent=2, default=str))
            lines.append("```")
            lines.append("")
        if bd:
            lines.append("```json")
            lines.append(json.dumps(bd, indent=2, default=str))
            lines.append("```")
            lines.append("")

    # Annotations summary (no browser UI)
    ann_path = run_dir / "annotations.json"
    if ann_path.is_file():
        lines.append("## Annotations")
        lines.append("")
        lines.append(
            f"Existing {_link('annotations.json')} (from a prior HTML review export)."
        )
        lines.append("")
        try:
            ann = json.loads(ann_path.read_text(encoding="utf-8"))
            if isinstance(ann, list) and ann:
                lines.append("| # | Stage $x$ [m] | Stage $y$ [m] | Radius [m] |")
                lines.append("| --- | --- | --- | --- |")
                for i, a in enumerate(ann[:20], start=1):
                    if not isinstance(a, dict):
                        continue
                    lines.append(
                        f"| {i} | {_fmt_m(a.get('stage_x') or a.get('x'))} | "
                        f"{_fmt_m(a.get('stage_y') or a.get('y'))} | "
                        f"{_fmt_m(a.get('radius_m') or a.get('radius'))} |"
                    )
                lines.append("")
        except (json.JSONDecodeError, OSError):
            lines.append("_Could not parse annotations.json._")
            lines.append("")

    # Collection links
    lines.append("## Image collection")
    lines.append("")
    tile_dir = run_dir / "tiles"
    if tile_dir.is_dir():
        pngs = sorted(tile_dir.glob("*.png"))
        lines.append(f"Tiles directory: {_link('tiles/', 'tiles/')}` ({len(pngs)} PNG).")
        lines.append("")
        show = pngs[:_MAX_LINK_LIST]
        for p in show:
            rel = _rel(p, run_dir)
            lines.append(f"- {_link(rel)}")
        if len(pngs) > _MAX_LINK_LIST:
            lines.append(
                f"- _+{len(pngs) - _MAX_LINK_LIST} more in_ {_link('tiles/', 'tiles/')}"
            )
        lines.append("")
    else:
        lines.append("_No `tiles/` directory._")
        lines.append("")

    for sub in ("vision", "detect"):
        d = run_dir / sub
        if not d.is_dir():
            continue
        lines.append(f"### `{sub}/`")
        lines.append("")
        lines.append(f"Directory: {_link(f'{sub}/', f'{sub}/')}")
        lines.append("")
        for p in sorted(d.glob("*.png"))[:_MAX_LINK_LIST]:
            lines.append(f"- {_link(_rel(p, run_dir))}")
        lines.append("")

    lines.append("## Source files")
    lines.append("")
    for name in ("map.json", "survey.jsonl", "annotations.json"):
        if (run_dir / name).is_file():
            lines.append(f"- {_link(name)}")
    lines.append("")
    lines.append(
        "**Notes**"
    )
    lines.append("")
    lines.append(
        "- Interactive `review.html` is retired; this markdown report is the human review surface."
    )
    lines.append(
        "- Image paths are relative to this file; open the report from the run directory."
    )
    lines.append("")

    out = run_dir / "report.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def write_adversity_trial_report(trial_dir: Path | str) -> Path:
    """Write ``report.md`` for one adversity / staged-hunt trial."""
    trial_dir = Path(trial_dir)
    result_path = trial_dir / "result.json"
    if not result_path.is_file():
        raise FileNotFoundError(f"missing result.json in {trial_dir}")
    result = _load_json(result_path)

    lines: list[str] = []
    lines.append(f"# Adversity trial — `{trial_dir.name}`")
    lines.append("")
    lines.append("| | |")
    lines.append("| --- | --- |")
    for key, label in (
        ("task", "Task"),
        ("specimen", "Specimen"),
        ("seed", "Seed"),
        ("engine", "Engine"),
        ("ok", "OK"),
        ("prompt_version", "Prompt"),
    ):
        if key in result:
            lines.append(f"| {label} | `{_md_escape_cell(result.get(key))}` |")
    ans = result.get("answer")
    if isinstance(ans, dict) and "x" in ans and "y" in ans:
        lines.append(
            f"| Proposed $(x,y)$ | "
            f"${_fmt_m(ans['x'])}\\,\\mathrm{{m}}$, ${_fmt_m(ans['y'])}\\,\\mathrm{{m}}$ |"
        )
    if result.get("actions_used") is not None:
        lines.append(f"| Actions used | {int(result['actions_used'])} |")
    if result.get("instrument_s_used") is not None:
        lines.append(
            f"| Instrument time | {_fmt_sci(result.get('instrument_s_used'), 's')} |"
        )
    if result.get("wall_s") is not None:
        lines.append(f"| Wall time | {_fmt_sci(result.get('wall_s'), 's')} |")
    lines.append("")

    lines.append("## Frames")
    lines.append("")
    for name, alt in (
        ("start_frame.png", "start (post-adversity)"),
        ("end_frame.png", "end"),
    ):
        if (trial_dir / name).is_file():
            lines.append(f"### {alt}")
            lines.append("")
            lines.append(_img(name, alt))
            lines.append("")

    staged = trial_dir / "staged"
    coarse = None
    if staged.is_dir():
        coarses = sorted(staged.glob("coarse_*.png"))
        if coarses:
            coarse = coarses[0]
        refine = staged / "refine.png"
        if coarse is not None:
            rel = _rel(coarse, trial_dir)
            lines.append("### Coarse (representative)")
            lines.append("")
            lines.append(_img(rel, "coarse cell"))
            lines.append("")
        if refine.is_file():
            lines.append("### Refine")
            lines.append("")
            lines.append(_img("staged/refine.png", "refine"))
            lines.append("")

    lines.append("## Budget")
    lines.append("")
    for key in ("budget", "budget_estimate", "budget_delta"):
        block = result.get(key)
        if block is None:
            continue
        lines.append(f"### `{key}`")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(block, indent=2, default=str))
        lines.append("```")
        lines.append("")

    stages = result.get("stages")
    if isinstance(stages, list) and stages:
        lines.append("## Stages")
        lines.append("")
        lines.append("| Stage | Actions | Instrument [s] |")
        lines.append("| --- | --- | --- |")
        for s in stages:
            if not isinstance(s, dict):
                continue
            lines.append(
                f"| `{_md_escape_cell(s.get('name'))}` | "
                f"{_md_escape_cell(s.get('actions'))} | "
                f"{_md_escape_cell(s.get('instrument_s'))} |"
            )
        lines.append("")

    vu = result.get("vision_usage")
    if isinstance(vu, dict) and vu:
        lines.append("## Vision usage")
        lines.append("")
        lines.append("| | |")
        lines.append("| --- | --- |")
        for k, v in vu.items():
            lines.append(f"| `{_md_escape_cell(k)}` | {_md_escape_cell(v)} |")
        lines.append("")

    lines.append("## Image collection")
    lines.append("")
    if staged.is_dir():
        lines.append(f"Staged frames: {_link('staged/', 'staged/')}")
        lines.append("")
        for p in sorted(staged.glob("*.png"))[:_MAX_LINK_LIST]:
            lines.append(f"- {_link(_rel(p, trial_dir))}")
        lines.append("")
    else:
        lines.append("_No `staged/` directory._")
        lines.append("")

    lines.append("## Source files")
    lines.append("")
    for name in (
        "result.json",
        "adversity.json",
        "initial_pose.json",
        "trace.jsonl",
        "start_frame.png",
        "end_frame.png",
    ):
        if (trial_dir / name).is_file():
            lines.append(f"- {_link(name)}")
    lines.append("")

    out = trial_dir / "report.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def write_adversity_campaign_report(campaign_dir: Path | str) -> Path:
    """Write ``campaign_report.md`` indexing adversity trials."""
    campaign_dir = Path(campaign_dir)
    rollup_path = campaign_dir / "campaign.json"
    rollup: dict[str, Any] = {}
    if rollup_path.is_file():
        rollup = _load_json(rollup_path)

    lines: list[str] = []
    lines.append(f"# Adversity campaign — `{campaign_dir.name}`")
    lines.append("")
    lines.append("| | |")
    lines.append("| --- | --- |")
    for key, label in (
        ("task", "Task"),
        ("specimen", "Specimen"),
        ("engine", "Engine"),
        ("master_seed", "Master seed"),
        ("dry_run", "Dry-run"),
        ("created_utc", "Created (UTC)"),
    ):
        if key in rollup:
            lines.append(f"| {label} | `{_md_escape_cell(rollup.get(key))}` |")
    lines.append("")

    if rollup.get("budget_estimate"):
        lines.append("## Budget estimate")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(rollup["budget_estimate"], indent=2, default=str))
        lines.append("```")
        lines.append("")

    lines.append("## Trials")
    lines.append("")
    lines.append("| Trial | Seed | OK | Answer | Report |")
    lines.append("| --- | --- | --- | --- | --- |")

    trials = list(rollup.get("trials") or [])
    if not trials:
        # Fall back to directories on disk.
        for d in sorted(campaign_dir.glob("trial-*")):
            if d.is_dir():
                trials.append({"out": str(d), "seed": "?", "ok": None})

    for i, t in enumerate(trials):
        if not isinstance(t, dict):
            continue
        out = t.get("out") or t.get("trial_dir")
        if out:
            tdir = Path(out)
            if not tdir.is_absolute():
                tdir = campaign_dir / tdir.name if tdir.name.startswith("trial-") else Path(out)
            # Prefer path relative to campaign_dir when under it.
            try:
                rel_dir = tdir.resolve().relative_to(campaign_dir.resolve()).as_posix()
            except Exception:  # noqa: BLE001
                rel_dir = tdir.name
        else:
            rel_dir = f"trial-{i:03d}"
            tdir = campaign_dir / rel_dir

        report_rel = f"{rel_dir}/report.md"
        if (campaign_dir / report_rel).is_file() or (tdir / "report.md").is_file():
            report_cell = _link(report_rel)
        else:
            report_cell = "—"

        ans = t.get("answer")
        if isinstance(ans, dict) and "x" in ans:
            ans_s = f"({_fmt_m(ans.get('x'))}, {_fmt_m(ans.get('y'))})"
        else:
            ans_s = "—"
        lines.append(
            f"| {i} | `{_md_escape_cell(t.get('seed'))}` | "
            f"`{_md_escape_cell(t.get('ok'))}` | `{_md_escape_cell(ans_s)}` | "
            f"{report_cell} |"
        )

    lines.append("")
    if rollup_path.is_file():
        lines.append(f"Rollup: {_link('campaign.json')}")
        lines.append("")

    out = campaign_dir / "campaign_report.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-report",
        description=(
            "Write plaintext markdown campaign reports (survey or adversity). "
            "Replaces interactive review.html."
        ),
    )
    p.add_argument(
        "path",
        type=Path,
        help="Survey run dir (map.json), adversity trial (result.json), or campaign dir.",
    )
    p.add_argument(
        "--rebuild-overview",
        action="store_true",
        help="For survey runs: rebuild overview.png before writing the report.",
    )
    p.add_argument(
        "--overview-phase",
        default="hires",
        help="Tile phase for --rebuild-overview (default hires).",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    path = Path(args.path)
    if not path.is_dir():
        print(f"not a directory: {path}", file=sys.stderr)
        return 1

    try:
        if (path / "map.json").is_file():
            if args.rebuild_overview:
                from sem_hunt.survey_map import rebuild_overview_from_run

                rebuild_overview_from_run(path, phase=args.overview_phase)
            out = write_survey_report(path)
        elif (path / "result.json").is_file():
            out = write_adversity_trial_report(path)
        elif (path / "campaign.json").is_file() or any(path.glob("trial-*")):
            # Ensure trial reports exist, then campaign index.
            for trial in sorted(path.glob("trial-*")):
                if trial.is_dir() and (trial / "result.json").is_file():
                    write_adversity_trial_report(trial)
            out = write_adversity_campaign_report(path)
        else:
            print(
                f"unrecognized report target (need map.json, result.json, or campaign.json): {path}",
                file=sys.stderr,
            )
            return 1
    except Exception as exc:  # noqa: BLE001
        print(f"report failed: {exc}", file=sys.stderr)
        return 1

    print(str(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
