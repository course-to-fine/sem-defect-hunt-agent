"""Read-only phase, progress, ETA, and result snapshot for a live hunt.

Reads ``trace.jsonl`` and trial artifacts only. Never starts, restarts, or
submits a challenge, and never calls the twin.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

# Last matching trace kind wins. Survey ``phase`` events use payload.name.
_PHASE_BY_KIND = {
    "sandbox_open": "open",
    "adversity_applied": "open",
    "start_frame": "open",
    "ping": "open",
    "recover": "recover",
    "coarse_plan": "coarse",
    "vision_coarse": "coarse",
    "slew": "slew",
    "focus": "focus",
    "focus_sweep": "focus",
    "vision_mid": "mid",
    "vision_mid_dual": "mid",
    "vision_refine": "refine",
    "answer_confirm": "gate",
    "sharp_gate": "gate",
    "proposed_answer": "propose",
    "submit": "propose",
    "submit_refused": "refused",
    "early_abort": "refused",
    "trial_done": "done",
}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-operator-status",
        description=(
            "Print phase, progress, wall ETA, and the latest result "
            "from a trace or campaign directory. Does not start a run."
        ),
    )
    p.add_argument(
        "path",
        type=Path,
        help="Campaign directory, trial directory, or trace.jsonl.",
    )
    p.add_argument(
        "--trials",
        type=int,
        default=None,
        help="Planned trial count (overrides launch.json when set).",
    )
    p.add_argument(
        "--grid-half",
        type=int,
        default=None,
        help="Coarse grid half-width (overrides launch.json). Cell total is (2*half+1)^2.",
    )
    p.add_argument(
        "--started-utc",
        default=None,
        help="Wall start (ISO-8601); overrides launch.json when start_frame.png is absent.",
    )
    p.add_argument("--json", action="store_true", help="Print the snapshot as JSON.")
    return p


def build_status(
    path: Path | str,
    *,
    trials: int | None = None,
    grid_half: int | None = None,
    started_at: float | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Snapshot one campaign directory, trial directory, or trace file."""
    path = Path(path)
    clock = time.time() if now is None else float(now)
    launch = _load_launch(path)
    if trials is None and launch.get("trials") is not None:
        trials = int(launch["trials"])
    if grid_half is None and launch.get("grid_half") is not None:
        grid_half = int(launch["grid_half"])
    if started_at is None and launch.get("started_utc"):
        try:
            started_at = _parse_utc(str(launch["started_utc"]))
        except ValueError:
            started_at = None
    n_cells = _n_cells(grid_half)
    if path.is_dir() and _is_campaign_dir(path):
        status = _campaign_status(
            path,
            trials=trials,
            n_cells=n_cells,
            started_at=started_at,
            now=clock,
        )
    else:
        status = _trial_status(
            path,
            n_cells=n_cells,
            started_at=started_at,
            now=clock,
        )
        status["trials_total"] = None
        status["trials_finished"] = None
        status["trial_current"] = None
    status["line"] = format_status(status)
    return status


def format_status(status: Mapping[str, Any]) -> str:
    """One operator line. Omits ETA once the reported trial is done."""
    parts: list[str] = [str(status.get("phase") or "open")]
    current = status.get("trial_current")
    total = status.get("trials_total")
    if current is not None:
        if total:
            parts.append(f"trial {int(current)}/{int(total)}")
        else:
            parts.append(f"trial {int(current)}")
    if status.get("phase") == "coarse" and status.get("cell_done") is not None:
        done = int(status["cell_done"])
        n_cells = status.get("n_cells")
        if n_cells:
            parts.append(f"cell {done}/{int(n_cells)}")
        else:
            parts.append(f"cell {done}")
    if status.get("phase") != "done":
        parts.append(
            _format_eta(
                status.get("eta_s"),
                status.get("eta_basis"),
                status.get("eta_note"),
            )
        )
    if status.get("phase") == "done":
        parts.append(_format_answer(status.get("answer")))
        if status.get("gate_ok") is not None:
            parts.append(f"gate_ok {str(bool(status['gate_ok'])).lower()}")
        if status.get("early_abort"):
            parts.append(f"early_abort {status['early_abort']}")
        elif status.get("error"):
            parts.append(f"error {status['error']}")
    elif status.get("early_abort"):
        parts.append(f"abort {status['early_abort']}")
    elif status.get("error"):
        parts.append(f"error {status['error']}")
    elif status.get("n_hits") is not None:
        n = int(status["n_hits"])
        noun = "hit" if n == 1 else "hits"
        parts.append(f"last cell {n} {noun}")
    actions = status.get("actions_used")
    instrument = status.get("instrument_s")
    if actions is not None and instrument is not None:
        parts.append(f"{int(actions)} actions / {float(instrument):.0f} s instrument")
    return " · ".join(parts)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.path.exists():
        print(f"not found: {args.path}", file=sys.stderr)
        return 1
    if args.trials is not None and args.trials < 1:
        print("--trials must be >= 1", file=sys.stderr)
        return 1
    if args.grid_half is not None and args.grid_half < 0:
        print("--grid-half must be >= 0", file=sys.stderr)
        return 1
    try:
        started = _parse_utc(args.started_utc) if args.started_utc else None
    except ValueError as exc:
        print(f"--started-utc: {exc}", file=sys.stderr)
        return 1
    status = build_status(
        args.path,
        trials=args.trials,
        grid_half=args.grid_half,
        started_at=started,
    )
    if args.json:
        print(json.dumps(status, indent=2, default=str))
    else:
        print(status["line"])
    return 0


def _campaign_status(
    campaign: Path,
    *,
    trials: int | None,
    n_cells: int | None,
    started_at: float | None,
    now: float,
) -> dict[str, Any]:
    trial_dirs = sorted(
        p for p in campaign.iterdir() if p.is_dir() and p.name.startswith("trial-")
    )
    finished = [p for p in trial_dirs if (p / "result.json").is_file()]
    open_dirs = [p for p in trial_dirs if not (p / "result.json").is_file()]
    current = open_dirs[-1] if open_dirs else (finished[-1] if finished else None)
    if current is None:
        view = _empty_view()
        elapsed = None
    else:
        view = _view_for(current, n_cells=n_cells, started_at=started_at, now=now)
        elapsed = view.get("elapsed_s")
    walls = [w for w in (_trial_wall_s(p) for p in finished) if w is not None]
    eta_s, eta_basis, eta_note = _campaign_eta(
        walls=walls,
        trials_total=trials,
        n_finished=len(finished),
        has_open=bool(open_dirs),
        elapsed_s=elapsed,
        phase=str(view.get("phase") or "open"),
        cell_done=view.get("cell_done"),
        n_cells=view.get("n_cells") or n_cells,
    )
    if open_dirs:
        trial_current = len(finished) + 1
    elif finished:
        trial_current = len(finished)
    else:
        trial_current = 1
    status = dict(view)
    status["trial_current"] = trial_current
    status["trials_finished"] = len(finished)
    status["trials_total"] = int(trials) if trials else None
    status["eta_s"] = eta_s
    status["eta_basis"] = eta_basis
    status["eta_note"] = eta_note
    status["running"] = bool(open_dirs) or not finished
    return status


def _trial_status(
    path: Path,
    *,
    n_cells: int | None,
    started_at: float | None,
    now: float,
) -> dict[str, Any]:
    view = _view_for(path, n_cells=n_cells, started_at=started_at, now=now)
    eta_s, eta_basis, eta_note = _campaign_eta(
        walls=[],
        trials_total=None,
        n_finished=0,
        has_open=view.get("phase") != "done",
        elapsed_s=view.get("elapsed_s"),
        phase=str(view.get("phase") or "open"),
        cell_done=view.get("cell_done"),
        n_cells=view.get("n_cells") or n_cells,
    )
    view["eta_s"] = eta_s
    view["eta_basis"] = eta_basis
    view["eta_note"] = eta_note
    view["running"] = view.get("phase") != "done"
    return view


def _view_for(
    path: Path,
    *,
    n_cells: int | None,
    started_at: float | None,
    now: float,
) -> dict[str, Any]:
    trace = _read_trace(_trace_path(path))
    result = _load_result(_result_path(path))
    phase = trace["phase"] or "open"
    answer = trace["answer"] if trace["saw_answer"] else None
    gate_ok = trace["gate_ok"]
    early_abort = trace["early_abort"]
    error = trace["error"]
    actions = trace["actions_used"]
    instrument = trace["instrument_s"]
    if result is not None:
        phase = "done"
        if "answer" in result:
            answer = result.get("answer")
        got_gate, got_abort = _result_flags(result)
        if got_gate is not None:
            gate_ok = got_gate
        if got_abort:
            early_abort = got_abort
        got_error = _result_error(result)
        if got_error:
            error = got_error
        if result.get("actions_used") is not None:
            actions = int(result["actions_used"])
        if result.get("instrument_s_used") is not None:
            instrument = float(result["instrument_s_used"])
    # The hunt logs the grid it actually planned; prefer that to ``grid_half``.
    if trace["n_cells"]:
        n_cells = int(trace["n_cells"])
    cell_done = None
    if trace["cell_index"] is not None:
        cell_done = int(trace["cell_index"]) + 1
    coarse_frac = None
    if cell_done is not None and n_cells:
        coarse_frac = float(cell_done) / float(n_cells)
    return {
        "phase": phase,
        "cell_done": cell_done,
        "cell_index": trace["cell_index"],
        "n_cells": n_cells,
        "coarse_frac": coarse_frac,
        "n_hits": trace["n_hits"],
        "answer": _answer_xy(answer),
        "gate_ok": gate_ok,
        "early_abort": early_abort,
        "error": error,
        "actions_used": actions,
        "instrument_s": instrument,
        "elapsed_s": _elapsed_s(path, started_at=started_at, now=now),
        "running": phase != "done",
    }


def _campaign_eta(
    *,
    walls: list[float],
    trials_total: int | None,
    n_finished: int,
    has_open: bool,
    elapsed_s: float | None,
    phase: str,
    cell_done: int | None,
    n_cells: int | None,
) -> tuple[float | None, str, str | None]:
    """Wall ETA.

    With a finished trial, remaining time is the median finished-trial wall
    times trials not yet started, plus the unfinished part of the open trial
    (``median - elapsed``). With only a partial first trial, extrapolate the
    coarse cell rate and label the basis ``coarse``.
    """
    if walls and (has_open or (trials_total and n_finished < trials_total)):
        median = _median(walls)
        unstarted = 0
        if trials_total is not None:
            unstarted = max(0, int(trials_total) - int(n_finished) - (1 if has_open else 0))
        if has_open and elapsed_s is None:
            return None, "unknown", None
        remaining_open = 0.0
        note = None
        if has_open and elapsed_s is not None:
            remaining_open = max(0.0, median - float(elapsed_s))
            if float(elapsed_s) > median and unstarted == 0:
                note = "past median"
        return unstarted * median + remaining_open, "campaign", note
    if (
        not walls
        and has_open
        and phase == "coarse"
        and cell_done
        and n_cells
        and elapsed_s is not None
        and cell_done > 0
    ):
        remaining = max(0, int(n_cells) - int(cell_done))
        return (float(elapsed_s) / float(cell_done)) * remaining, "coarse", None
    return None, "unknown", None


def _read_trace(path: Path | None) -> dict[str, Any]:
    view = _empty_view()
    if path is None or not path.is_file():
        return view
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        _apply_event(view, ev)
    return view


def _empty_view() -> dict[str, Any]:
    return {
        "phase": None,
        "cell_index": None,
        "n_cells": None,
        "n_hits": None,
        "actions_used": None,
        "instrument_s": None,
        "early_abort": None,
        "error": None,
        "gate_ok": None,
        "answer": None,
        "saw_answer": False,
    }


def _apply_event(view: dict[str, Any], ev: Mapping[str, Any]) -> None:
    if "actions_used" in ev and ev["actions_used"] is not None:
        view["actions_used"] = int(ev["actions_used"])
    if "time_s_used" in ev and ev["time_s_used"] is not None:
        view["instrument_s"] = float(ev["time_s_used"])
    payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
    kind = str(ev.get("kind") or "")
    if kind == "phase" and payload.get("name"):
        view["phase"] = str(payload["name"])
    elif kind in _PHASE_BY_KIND:
        view["phase"] = _PHASE_BY_KIND[kind]
    if kind == "coarse_plan" and payload.get("n_cells"):
        view["n_cells"] = int(payload["n_cells"])
    if kind == "vision_coarse" and payload.get("cell") is not None:
        cell = int(payload["cell"])
        prev = view["cell_index"]
        view["cell_index"] = cell if prev is None else max(int(prev), cell)
    if payload.get("n_hits") is not None:
        view["n_hits"] = int(payload["n_hits"])
    if kind == "early_abort":
        reason = payload.get("reason") or payload.get("early_abort")
        if reason:
            view["early_abort"] = str(reason)
    if kind == "sharp_gate":
        if payload.get("early_abort"):
            view["early_abort"] = str(payload["early_abort"])
        if payload.get("gate_ok") is not None:
            view["gate_ok"] = bool(payload["gate_ok"])
    if kind in ("proposed_answer", "submit"):
        view["saw_answer"] = True
        view["answer"] = payload.get("answer")
        if payload.get("gate_ok") is not None:
            view["gate_ok"] = bool(payload["gate_ok"])
        sharp = payload.get("sharp")
        if isinstance(sharp, dict):
            if sharp.get("early_abort"):
                view["early_abort"] = str(sharp["early_abort"])
            if sharp.get("gate_ok") is not None:
                view["gate_ok"] = bool(sharp["gate_ok"])
    if kind == "submit_refused" and payload.get("reason"):
        view["error"] = str(payload["reason"])


def _result_flags(result: Mapping[str, Any]) -> tuple[bool | None, str | None]:
    gate: bool | None = None
    if result.get("gate_ok") is not None:
        gate = bool(result["gate_ok"])
    sharp = result.get("sharp") if isinstance(result.get("sharp"), dict) else {}
    if gate is None and sharp.get("gate_ok") is not None:
        gate = bool(sharp["gate_ok"])
    abort = _text(sharp.get("early_abort")) or _text(result.get("early_abort"))
    stage_gate: bool | None = None
    stage_abort: str | None = None
    stages = result.get("stages")
    if isinstance(stages, list):
        for stage in stages:
            if not isinstance(stage, dict):
                continue
            notes = stage.get("notes") if isinstance(stage.get("notes"), dict) else {}
            if notes.get("gate_ok") is not None:
                stage_gate = bool(notes["gate_ok"])
            if notes.get("early_abort"):
                stage_abort = str(notes["early_abort"])
    if gate is None:
        gate = stage_gate
    if not abort and stage_abort:
        abort = stage_abort
    return gate, abort


def _result_error(result: Mapping[str, Any]) -> str | None:
    return _text(result.get("error")) or _text(result.get("note"))


def _answer_xy(answer: Any) -> dict[str, float] | None:
    if not isinstance(answer, dict):
        return None
    out: dict[str, float] = {}
    if answer.get("x") is not None:
        out["x"] = float(answer["x"])
    if answer.get("y") is not None:
        out["y"] = float(answer["y"])
    if answer.get("value") is not None:
        out["value"] = float(answer["value"])
    return out or None


def _format_answer(answer: Any) -> str:
    if not isinstance(answer, dict):
        return "answer none"
    if "x" in answer and "y" in answer:
        return f"answer {answer['x']:.3g}, {answer['y']:.3g}"
    if "value" in answer:
        return f"answer {answer['value']:.3g}"
    return "answer none"


def _format_eta(eta_s: Any, basis: Any, note: Any) -> str:
    if note == "past median":
        return "eta past median"
    if eta_s is None or basis == "unknown":
        return "eta unknown"
    seconds = float(eta_s)
    if seconds < 90:
        label = f"~{max(0, int(round(seconds)))} s"
    else:
        minutes = max(1, int(round(seconds / 60.0)))
        label = f"~{minutes} min"
    if basis == "coarse":
        return f"eta {label} wall (coarse)"
    return f"eta {label} wall"


def _elapsed_s(path: Path, *, started_at: float | None, now: float) -> float | None:
    png = _start_frame(path)
    if png is not None:
        return max(0.0, now - png.stat().st_mtime)
    if started_at is not None:
        return max(0.0, now - float(started_at))
    return None


def _trial_wall_s(trial: Path) -> float | None:
    start = trial / "start_frame.png"
    result = trial / "result.json"
    if start.is_file() and result.is_file():
        return max(0.0, result.stat().st_mtime - start.stat().st_mtime)
    return None


def _is_campaign_dir(path: Path) -> bool:
    if (path / "launch.json").is_file() or (path / "campaign.json").is_file():
        return True
    return any(
        child.is_dir() and child.name.startswith("trial-") for child in path.iterdir()
    )


def _load_launch(path: Path) -> dict[str, Any]:
    """Read adversity ``launch.json`` from a campaign dir (or parent of a trial)."""
    candidates: list[Path] = []
    if path.is_dir():
        candidates.append(path / "launch.json")
    elif path.is_file():
        candidates.append(path.parent / "launch.json")
        candidates.append(path.parent.parent / "launch.json")
    if path.is_dir() and path.name.startswith("trial-"):
        candidates.append(path.parent / "launch.json")
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _trace_path(path: Path) -> Path | None:
    if path.is_file():
        return path
    candidate = path / "trace.jsonl"
    return candidate if candidate.is_file() else None


def _result_path(path: Path) -> Path | None:
    if path.is_dir():
        candidate = path / "result.json"
        return candidate if candidate.is_file() else None
    if path.is_file() and path.name == "trace.jsonl":
        candidate = path.parent / "result.json"
        return candidate if candidate.is_file() else None
    return None


def _start_frame(path: Path) -> Path | None:
    directory = path if path.is_dir() else path.parent
    png = directory / "start_frame.png"
    return png if png.is_file() else None


def _load_result(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _n_cells(grid_half: int | None) -> int | None:
    if grid_half is None:
        return None
    half = max(0, int(grid_half))
    return (2 * half + 1) ** 2


def _median(values: list[float]) -> float:
    ordered = sorted(float(v) for v in values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return 0.5 * (ordered[mid - 1] + ordered[mid])


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_utc(value: str) -> float:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


if __name__ == "__main__":
    raise SystemExit(main())
