"""Unattended try-hunt-patch-unetched sandbox series.

One twin seed, a new start pose each trial. A length passes when its error
bar agrees with the other lengths. 59.92 µm is a prior record, not the key.

No Client.start, no submit, no operator gates. One sandbox at a time.
The next trial starts as soon as the previous process exits. A trial that
stops writing is killed, and so is one that reaches the practice wall cap.
The scored wall is a goal recorded on the row, not a second kill.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from sem_hunt.estimators import combine_inverse_variance

TASK_ID = "try-hunt-patch-unetched"
SPECIMEN = "metalens"
TWIN_SEED = 237297
WALL_CAP_S = 1200.0
GOAL_S = 600.0
# Longer than one twin read (90 s). A quiet trial is not left until the wall cap.
IDLE_S = 150.0
HOUR_S = 3600.0
SERIES_S = 6.0 * HOUR_S
MIN_LENGTHS = 3
UNETCHED_MAG_CHOICES = (100, 200, 400, 1000)
UNETCHED_MAG_RANGE = (50.0, 200.0)
# A miss or a dead trial stops the series. An overlap disagreement does not:
# one length is not a verdict until later trials are in.
HALT_STATUS = frozenset({"miss", "watchdog"})
PRIOR_NOTE = (
    "A previous operator trial recorded $59.92\\,\\mu\\mathrm{m}$ "
    "$\\pm 0.35\\,\\mu\\mathrm{m}$. That number is not the pass key."
)


def agreement_status(
    measurements: Sequence[tuple[float, float] | None],
) -> list[str]:
    """``pass`` / ``fail`` / ``pending`` / ``miss`` for each row.

    Fewer than three lengths leaves every length ``pending``. A length
    passes when it sits inside the leave-one-out inverse-variance band.
    """
    indexed = [(i, m) for i, m in enumerate(measurements) if m is not None]
    statuses = ["miss" if m is None else "pending" for m in measurements]
    if len(indexed) < MIN_LENGTHS:
        return statuses
    for index, (value, error) in indexed:
        others = [item for j, item in indexed if j != index]
        combined = combine_inverse_variance(
            [item[0] for item in others],
            [item[1] for item in others],
        )
        if combined is None:
            statuses[index] = "pending"
            continue
        mean, sigma = combined
        band = float(np.hypot(float(error), sigma))
        statuses[index] = "pass" if abs(float(value) - mean) <= band else "fail"
    return statuses


def _median(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return float(np.median(np.asarray(values, dtype=np.float64)))


OVERLAP_NOTE = "error bars do not overlap"
# One distant gate pass must not set the scale (MAD) and must not enter the
# estimate. Twenty robust standard deviations keeps a tight cluster whole.
_CLUSTER_SIGMAS = 20.0
_ROBUST_SIGMA = 1.4826


def score_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Record each trial on its own. No comparison with the other trials.

    A length is ``measured``. A missing length is ``miss``. Watchdog rows stay
    ``watchdog``. Across-trial error is computed at the hour, not here.
    """
    scored: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        if item.get("watchdog"):
            item["status"] = "watchdog"
        else:
            value = item.get("value_m")
            error = item.get("error_m")
            if value is None or error is None or float(error) <= 0.0:
                item["status"] = "miss"
            else:
                item["status"] = "measured"
                if item.get("failure_mode") == OVERLAP_NOTE:
                    item["failure_mode"] = None
        scored.append(item)
    return scored


def render_series_report(rows: Sequence[Mapping[str, Any]]) -> str:
    """Plain markdown. Lengths are listed with their error bars."""
    total = len(rows)
    counts: dict[str, int] = {}
    walls: list[float] = []
    errors: list[float] = []
    under_goal = 0
    for row in rows:
        status = str(row.get("status") or "miss")
        counts[status] = counts.get(status, 0) + 1
        wall = row.get("wall_s")
        if isinstance(wall, (int, float)):
            walls.append(float(wall))
            if float(wall) <= GOAL_S and not row.get("watchdog"):
                under_goal += 1
        error = row.get("error_m")
        if isinstance(error, (int, float)) and row.get("value_m") is not None:
            errors.append(float(error))
    med_wall = _median(walls)
    med_err = _median(errors)
    goal_frac = (under_goal / total) if total else 0.0
    lines = [
        "# Unetched series",
        "",
        PRIOR_NOTE,
        "",
        f"Trials: {total}.",
        " ".join(
            f"{name} {counts.get(name, 0)}."
            for name in ("measured", "pass", "fail", "pending", "miss", "watchdog")
        ),
        (
            f"Median wall: {med_wall:.1f} s."
            if med_wall is not None
            else "Median wall: none yet."
        ),
        f"Under {GOAL_S:.0f} s: {under_goal}/{total} ({goal_frac:.0%}).",
        (
            f"Median error: {med_err:.3e} m."
            if med_err is not None
            else "Median error: none yet."
        ),
        "",
        "| trial | status | value_m | error_m | wall_s | actions | goal |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        value = row.get("value_m")
        error = row.get("error_m")
        wall = row.get("wall_s")
        lines.append(
            "| {trial} | {status} | {value} | {error} | {wall} | {actions} | {goal} |".format(
                trial=row.get("trial"),
                status=row.get("status"),
                value="—" if value is None else f"{float(value):.6e}",
                error="—" if error is None else f"{float(error):.3e}",
                wall="—" if wall is None else f"{float(wall):.1f}",
                actions=row.get("actions_used", "—"),
                goal="yes" if row.get("goal_met") else "no",
            )
        )
    lines.append("")
    return "\n".join(lines)


def across_trial_section(rows: Sequence[Mapping[str, Any]]) -> str:
    """Compare lengths with each other. Used at the hour, not after each trial."""
    indexed: list[tuple[Any, float, float]] = []
    for row in rows:
        if row.get("watchdog"):
            continue
        value = row.get("value_m")
        error = row.get("error_m")
        if value is None or error is None or float(error) <= 0.0:
            continue
        indexed.append((row.get("trial"), float(value), float(error)))
    lines = ["## Across-trial error", ""]
    if len(indexed) < 2:
        lines.extend(
            [
                "Fewer than two lengths. Across-trial error waits for this hour to have them.",
                "",
            ]
        )
        return "\n".join(lines)
    values = [item[1] for item in indexed]
    scatter = float(np.std(np.asarray(values, dtype=np.float64), ddof=1))
    statuses = agreement_status([(item[1], item[2]) for item in indexed])
    lines.extend(
        [
            (
                f"Sample std of the lengths: {scatter:.3e} m. "
                "Each length was measured on its own. This comparison is the hour."
            ),
            "",
            "| trial | value_m | error_m | versus the others |",
            "| --- | --- | --- | --- |",
        ]
    )
    for (trial, value, error), status in zip(indexed, statuses):
        lines.append(f"| {trial} | {value:.6e} | {error:.3e} | {status} |")
    lines.append("")
    return "\n".join(lines)


def _gate_passing_lengths(rows: Sequence[Mapping[str, Any]]) -> list[float]:
    lengths: list[float] = []
    for row in rows:
        if row.get("gate_ok") is not True:
            continue
        value = row.get("value_m")
        if isinstance(value, (int, float)) and np.isfinite(float(value)):
            lengths.append(float(value))
    return lengths


def accepted_cluster_numbers(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Median and kept lengths. No remembered size.

    ``submit`` is true only when at least two gate-passing lengths sit in the
    band. A far gate pass stays out. One length does not submit. Rows with no
    ``gate_ok`` are left out.
    """
    gated = _gate_passing_lengths(rows)
    empty: dict[str, Any] = {
        "median_m": None,
        "kept_m": [],
        "sample_std_m": None,
        "standard_error_m": None,
        "spread_m": None,
        "n_gated": len(gated),
        "n_kept": 0,
        "submit": False,
    }
    if len(gated) >= 2:
        arr = np.asarray(gated, dtype=np.float64)
        empty["spread_m"] = float(np.std(arr, ddof=1))
    if len(gated) < 2:
        return empty
    values = np.asarray(gated, dtype=np.float64)
    center = float(np.median(values))
    mad = float(np.median(np.abs(values - center)))
    if mad == 0.0:
        near = [value for value in gated if value == center]
    else:
        band = _CLUSTER_SIGMAS * _ROBUST_SIGMA * mad
        near = [value for value in gated if abs(value - center) <= band]
    if len(near) < 2:
        empty["kept_m"] = list(near)
        empty["n_kept"] = len(near)
        return empty
    kept = np.asarray(near, dtype=np.float64)
    scatter = float(np.std(kept, ddof=1))
    return {
        "median_m": float(np.median(kept)),
        "kept_m": list(near),
        "sample_std_m": scatter,
        "standard_error_m": scatter / float(np.sqrt(kept.size)),
        "spread_m": empty["spread_m"],
        "n_gated": len(gated),
        "n_kept": int(kept.size),
        "submit": True,
    }


def accepted_cluster_section(rows: Sequence[Mapping[str, Any]]) -> str:
    """Gate-passing lengths that sit together. A far gate pass stays out.

    The band is twenty robust standard deviations of the gate-passing lengths.
    It does not compare a length with a remembered size. Rows with no
    ``gate_ok`` are left out.
    """
    numbers = accepted_cluster_numbers(rows)
    lines = ["## Accepted cluster", ""]
    if not numbers["submit"]:
        if int(numbers["n_gated"]) < 2:
            waiting = "Fewer than two gate-passing lengths. The accepted cluster waits."
        else:
            waiting = "Fewer than two lengths sit in the cluster. The accepted cluster waits."
        lines.extend([waiting, ""])
        return "\n".join(lines)
    median = float(numbers["median_m"])
    scatter = float(numbers["sample_std_m"])
    standard_error = float(numbers["standard_error_m"])
    left_out = int(numbers["n_gated"]) - int(numbers["n_kept"])
    lines.extend(
        [
            (
                f"Accepted lengths: {int(numbers['n_kept'])}. "
                f"Median {median:.6e} m. "
                f"Sample std {scatter:.3e} m. "
                f"Standard error of the mean {standard_error:.3e} m."
            ),
            "The sample std of every returned length is the spread of mistakes, not the size.",
        ]
    )
    if left_out == 1:
        lines.append(
            "1 gate-passing length sits far from this cluster and stays out of the estimate."
        )
    elif left_out:
        lines.append(
            f"{left_out} gate-passing lengths sit far from this cluster "
            "and stay out of the estimate."
        )
    lines.append("")
    return "\n".join(lines)


def render_hour_report(hour: int, rows: Sequence[Mapping[str, Any]]) -> str:
    """Hour close-out. Across-trial error is computed here, not between trials."""
    body = render_series_report(rows)
    return "\n".join(
        [
            f"# Hour {hour}",
            "",
            body,
            across_trial_section(rows),
            accepted_cluster_section(rows),
            "## Next change",
            "",
            "none",
            "",
        ]
    )


def load_series_rows(campaign_dir: Path) -> list[dict[str, Any]]:
    path = campaign_dir / "series.jsonl"
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def write_series_files(campaign_dir: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    campaign_dir.mkdir(parents=True, exist_ok=True)
    path = campaign_dir / "series.jsonl"
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), default=str) + "\n")
    (campaign_dir / "series_report.md").write_text(
        render_series_report(rows),
        encoding="utf-8",
    )


def write_hour_file(campaign_dir: Path, hour: int, rows: Sequence[Mapping[str, Any]]) -> Path:
    path = campaign_dir / f"hour-{hour}.md"
    path.write_text(render_hour_report(hour, rows), encoding="utf-8")
    return path


def close_orphan_sandboxes(opener: Callable[[], Any] | None = None) -> int:
    """DELETE sandbox sessions (``challenge is None``). Leave challenge sessions."""
    if opener is None:
        from sem_hunt.backends.twin import load_dotenv, make_client

        load_dotenv()
        client = make_client()
    else:
        client = opener()
    closed = 0
    for session in client.sessions():
        if getattr(session, "challenge", None) is None:
            session.close()
            closed += 1
    return closed


def _progress_stamp(trial_dir: Path, log_path: Path) -> tuple[tuple[str, int, int], ...]:
    """File sizes and mtimes. A change means the trial is still working."""
    paths = [log_path, trial_dir / "trace.jsonl", trial_dir / "result.json"]
    staged = trial_dir / "staged"
    if staged.is_dir():
        paths.extend(path for path in staged.iterdir() if path.is_file())
    bits: list[tuple[str, int, int]] = []
    for path in paths:
        if path.is_file():
            stat = path.stat()
            bits.append((path.name, int(stat.st_size), int(stat.st_mtime_ns)))
    bits.sort()
    return tuple(bits)


def wait_for_child(
    proc: subprocess.Popen[Any],
    trial_dir: Path,
    log_path: Path,
    *,
    wall_cap_s: float,
    idle_s: float,
) -> str:
    """``done``, ``idle``, or ``wall``. Idle means no file changed for ``idle_s``."""
    started = time.monotonic()
    stamp = _progress_stamp(trial_dir, log_path)
    changed = started
    poll = min(1.0, max(0.05, float(idle_s) / 4.0))
    while True:
        if proc.poll() is not None:
            return "done"
        now = time.monotonic()
        if now - started >= float(wall_cap_s):
            return "wall"
        current = _progress_stamp(trial_dir, log_path)
        if current != stamp:
            stamp = current
            changed = now
        elif now - changed >= float(idle_s):
            return "idle"
        time.sleep(poll)


def terminate_process(proc: subprocess.Popen[Any]) -> None:
    """SIGTERM the child session, then SIGKILL if it is still alive."""
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        proc.wait(timeout=2)


def _child_env() -> dict[str, str]:
    env = os.environ.copy()
    src = str(Path(__file__).resolve().parents[1])
    previous = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src if not previous else src + os.pathsep + previous
    return env


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def once_command(
    trial_dir: Path,
    master_seed: int,
    *,
    dry_run: bool,
    srot_angles: Sequence[float],
) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "sem_hunt.unetched_series",
        "--once",
        "--trial-dir",
        str(trial_dir),
        "--master-seed",
        str(master_seed),
    ]
    if dry_run:
        cmd.append("--dry-run")
    else:
        cmd.append("--live")
    if srot_angles:
        cmd.extend(["--srot-angles", ",".join(str(float(a)) for a in srot_angles)])
    return cmd


def run_once(
    trial_dir: Path,
    *,
    master_seed: int,
    dry_run: bool,
    srot_angles: Sequence[float],
) -> dict[str, Any]:
    """One in-process trial. The parent kills this process at the wall cap."""
    from sem_hunt.budget import PRACTICE_BUDGET
    from sem_hunt.sandbox_adversity import run_trial

    trial_dir.mkdir(parents=True, exist_ok=True)
    return run_trial(
        task_id=TASK_ID,
        specimen=SPECIMEN,
        twin_seed=TWIN_SEED,
        master_rng=np.random.default_rng(master_seed),
        budget=PRACTICE_BUDGET,
        max_proposals=1,
        trial_dir=trial_dir,
        dry_run=dry_run,
        quiet=True,
        engine="staged-vision",
        grid_half=0,
        stack_frames=1,
        profile="default",
        operator_enabled=False,
        mag_range=UNETCHED_MAG_RANGE,
        srot_angles=tuple(float(a) for a in srot_angles),
        coarse_coverage=False,
    )


def _pose(result: Mapping[str, Any]) -> dict[str, Any]:
    controls = {}
    adversity = result.get("adversity")
    if isinstance(adversity, Mapping):
        raw = adversity.get("controls")
        if isinstance(raw, Mapping):
            controls = dict(raw)
    keep = ("stageX", "stageY", "rot", "srot", "tilt", "mag")
    return {key: controls.get(key) for key in keep}


def _failure_text(trial_dir: Path, result: Mapping[str, Any] | None) -> str:
    if isinstance(result, Mapping):
        note = result.get("error") or result.get("note")
        if note:
            return str(note)
    log = trial_dir / "child.log"
    if log.is_file():
        lines = [
            line.strip()
            for line in log.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.strip() and not line.strip().startswith("[vision]")
        ]
        for line in reversed(lines):
            if line.startswith(("RuntimeError:", "Error:", "Exception:")) or "Error:" in line:
                return line[-400:]
        if lines:
            return lines[-1][-400:]
    return "no length"


def _row_from_result(
    *,
    trial: int,
    trial_dir: Path,
    result: Mapping[str, Any] | None,
    wall_s: float,
    watchdog: bool,
    watchdog_reason: str | None = None,
) -> dict[str, Any]:
    answer = (result or {}).get("answer") if isinstance(result, Mapping) else None
    estimate = (result or {}).get("estimate") if isinstance(result, Mapping) else None
    value = None
    error = None
    if isinstance(answer, Mapping) and answer.get("value") is not None:
        value = float(answer["value"])
    if isinstance(estimate, Mapping) and estimate.get("error_m") is not None:
        error = float(estimate["error_m"])
    usage = (result or {}).get("vision_usage") if isinstance(result, Mapping) else None
    tokens = None
    if isinstance(usage, Mapping):
        tokens = usage.get("total_tokens", usage.get("input_tokens"))
    return {
        "trial": trial,
        "seed": TWIN_SEED,
        "trial_dir": str(trial_dir),
        "wall_s": float(wall_s),
        "goal_met": (not watchdog) and float(wall_s) <= GOAL_S,
        "watchdog": watchdog,
        "watchdog_reason": watchdog_reason,
        "actions_used": None if result is None else result.get("actions_used"),
        "instrument_s": None if result is None else result.get("instrument_s_used"),
        "value_m": value,
        "error_m": error,
        "vision_tokens": tokens,
        "pose": {} if result is None else _pose(result),
        "failure_mode": (
            watchdog_reason
            if watchdog_reason
            else (
                None
                if value is not None
                else _failure_text(trial_dir, result if isinstance(result, Mapping) else None)
            )
        ),
        "goal_s": GOAL_S,
        "wall_cap_s": WALL_CAP_S,
        "gate_ok": (
            bool(result["gate_ok"])
            if isinstance(result, Mapping) and "gate_ok" in result
            else None
        ),
    }


def _print_status(trial_dir: Path) -> None:
    try:
        from sem_hunt.operator_status import build_status

        status = build_status(trial_dir)
        line = status.get("line")
        if line:
            print(line, flush=True)
    except Exception:  # noqa: BLE001 — status is optional
        return


def run_series(
    campaign_dir: Path,
    *,
    trials: int | None,
    block_s: float,
    wall_cap_s: float = WALL_CAP_S,
    idle_s: float = IDLE_S,
    hour_s: float = HOUR_S,
    dry_run: bool,
    srot_angles: Sequence[float] = (),
    master_seed: int = 1,
    hour: int = 1,
    stop_on_failure: bool = False,
    command_for_trial: Callable[[Path, int], list[str]] | None = None,
    on_watchdog: Callable[[], None] | None = None,
) -> list[dict[str, Any]]:
    """Start the next trial as soon as the previous process exits.

    The loop stops when ``trials`` is reached or ``block_s`` has elapsed.
    An hour note is written when the hour turns. That write does not pause
    the next trial.
    """
    campaign_dir.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    launch_path = campaign_dir / "launch.json"
    if launch_path.is_file():
        previous = json.loads(launch_path.read_text(encoding="utf-8"))
        if isinstance(previous, dict) and previous.get("started_utc"):
            started = str(previous["started_utc"])
    launch = {
        "campaign": "unetched_series",
        "task": TASK_ID,
        "specimen": SPECIMEN,
        "seed": TWIN_SEED,
        "grid_half": 0,
        "dry_run": dry_run,
        "wall_cap_s": wall_cap_s,
        "idle_s": idle_s,
        "goal_s": GOAL_S,
        "block_s": block_s,
        "series_s": SERIES_S,
        "mag_range": list(UNETCHED_MAG_RANGE),
        "srot_angles": [float(a) for a in srot_angles],
        "started_utc": started,
        "hour": hour,
    }
    launch_path.write_text(
        json.dumps(launch, indent=2) + "\n",
        encoding="utf-8",
    )
    rows: list[dict[str, Any]] = load_series_rows(campaign_dir)
    origin = time.monotonic()
    deadline = origin + float(block_s)
    hour_index = int(hour)
    next_hour_mark = origin + float(hour_s)
    index = len(rows)
    ran = 0
    while time.monotonic() < deadline:
        if trials is not None and ran >= trials:
            break
        trial_dir = campaign_dir / f"trial-{index:03d}-seed{TWIN_SEED}"
        trial_dir.mkdir(parents=True, exist_ok=True)
        seed = int(master_seed) + index
        cmd = (
            command_for_trial(trial_dir, seed)
            if command_for_trial is not None
            else once_command(trial_dir, seed, dry_run=dry_run, srot_angles=srot_angles)
        )
        log_path = trial_dir / "child.log"
        started_at = time.monotonic()
        watchdog_reason: str | None = None
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                cmd,
                stdout=log,
                stderr=subprocess.STDOUT,
                cwd=str(_repo_root()),
                env=_child_env(),
                start_new_session=True,
            )
            reason = wait_for_child(
                proc,
                trial_dir,
                log_path,
                wall_cap_s=float(wall_cap_s),
                idle_s=float(idle_s),
            )
            if reason != "done":
                watchdog_reason = reason
                terminate_process(proc)
        wall_s = time.monotonic() - started_at
        result: dict[str, Any] | None = None
        result_path = trial_dir / "result.json"
        watchdog = watchdog_reason is not None
        if not watchdog and result_path.is_file():
            try:
                result = json.loads(result_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                result = None
        if watchdog:
            if on_watchdog is not None:
                on_watchdog()
            elif not dry_run:
                close_orphan_sandboxes()
        row = _row_from_result(
            trial=index,
            trial_dir=trial_dir,
            result=result,
            wall_s=wall_s,
            watchdog=watchdog,
            watchdog_reason=watchdog_reason,
        )
        rows.append(row)
        rows = score_rows(rows)
        write_series_files(campaign_dir, rows)
        if result is not None:
            _print_status(trial_dir)
        index += 1
        ran += 1
        if stop_on_failure and rows[-1]["status"] in HALT_STATUS:
            mode = rows[-1].get("failure_mode") or rows[-1]["status"]
            print(
                f"trial {index - 1} {rows[-1]['status']}: {mode}. "
                "Next trial waits until this failure is addressed.",
                flush=True,
            )
            break
        now = time.monotonic()
        while now >= next_hour_mark and next_hour_mark < deadline:
            write_hour_file(campaign_dir, hour_index, rows)
            hour_index += 1
            next_hour_mark += float(hour_s)
        if (trials is None or ran < trials) and now < deadline:
            print(f"trial {index - 1} done; starting trial {index}", flush=True)
    write_hour_file(campaign_dir, hour_index, rows)
    return rows


def _parse_angles(text: str) -> tuple[float, ...]:
    """Empty uses the scan-rotation measure. ``off`` keeps the one-plane vision length."""
    from sem_hunt.staged_hunt import SROT_MEASURE_RAD

    stripped = text.strip()
    if stripped.lower() == "off":
        return ()
    if not stripped:
        return tuple(SROT_MEASURE_RAD)
    return tuple(float(part) for part in text.split(",") if part.strip())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sem_hunt.unetched_series",
        description="Sandbox series for try-hunt-patch-unetched. No submit.",
    )
    parser.add_argument("--once", action="store_true", help="Run one trial in this process.")
    parser.add_argument("--trial-dir", type=Path, default=None)
    parser.add_argument("--campaign-dir", type=Path, default=None)
    parser.add_argument("--master-seed", type=int, default=1)
    parser.add_argument("--trials", type=int, default=None)
    parser.add_argument(
        "--block-s",
        type=float,
        default=SERIES_S,
        help="Stop after this many seconds. The next trial starts as soon as one finishes.",
    )
    parser.add_argument("--wall-cap-s", type=float, default=WALL_CAP_S)
    parser.add_argument(
        "--idle-s",
        type=float,
        default=IDLE_S,
        help="Kill a trial whose files have not changed for this many seconds.",
    )
    parser.add_argument("--hour", type=int, default=1)
    parser.add_argument(
        "--stop-on-failure",
        action="store_true",
        help="After a miss or a watchdog, do not start the next trial. An overlap disagreement still continues.",
    )
    parser.add_argument(
        "--srot-angles",
        default="",
        help="Comma-separated scan rotations in radians. Empty uses 0, +0.35, -0.35. 'off' is the one-plane vision length.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    from sem_hunt.backends.twin import load_dotenv

    load_dotenv()
    args = build_parser().parse_args(argv)
    if not args.dry_run and not args.live:
        print("Pass --dry-run or --live.", file=sys.stderr)
        return 2
    angles = _parse_angles(args.srot_angles)
    if args.once:
        if args.trial_dir is None:
            print("--once needs --trial-dir", file=sys.stderr)
            return 2
        run_once(
            args.trial_dir,
            master_seed=args.master_seed,
            dry_run=bool(args.dry_run),
            srot_angles=angles,
        )
        return 0
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    campaign = args.campaign_dir or (_repo_root() / "traces" / f"unetched-series-{stamp}")
    run_series(
        campaign,
        trials=args.trials,
        block_s=float(args.block_s),
        wall_cap_s=float(args.wall_cap_s),
        idle_s=float(args.idle_s),
        dry_run=bool(args.dry_run),
        srot_angles=angles,
        master_seed=args.master_seed,
        hour=int(args.hour),
        stop_on_failure=bool(args.stop_on_failure),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
