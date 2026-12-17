---
name: sem-operator-status
description: >-
  Posts live phase, progress, ETA, and result lines while a sandbox adversity
  campaign, practice burn, or particle-find sandbox loop is running. Default
  duty whenever those runs are in flight — do not wait to be asked. Also use
  when the operator asks for status, ETA, or progress. Read-only. Never starts,
  restarts, or submits a challenge.
---

# Operator status

Code: [`operator_status.py`](../../../src/sem_hunt/operator_status.py).

Read-only. Never `start`, `restart`, `submit`, or `give_up`. Never print `SEMTWIN_KEY`. Never paste adversity controls or stage coordinates other than the proposed answer.

A sandbox propose is not a twin grade. `submit_refused` is the local sharp gate, not a twin rejection.

## When a long run starts

1. Prefer reading `launch.json` in the adversity campaign dir (`trials`, `grid_half`, `started_utc`). CLI flags override when set. For practice burns (flat jsonl, no launch file), record wall start plus `--trials` / `--grid-half` from the command.
2. Start the command in the background.
3. Watch stdout for `"kind": "(recover|slew|vision_mid|vision_mid_dual|vision_refine|early_abort|sharp_gate|proposed_answer|submit|submit_refused|vision_coarse|trial_done)"`.
4. On each wake, run the snapshot below. Post one human-readable line when the cadence below says to speak.

Also post once at launch: phase `open`, planned trials, and the preflight estimate if you already printed one. This cadence is the default. Waiting for the operator to ask is the fallback.

## Snapshot

```bash
# Adversity: launch.json supplies trials / grid_half / started_utc
uv run python -m sem_hunt.operator_status traces/adversity-try-hunt-particle-find-<utc> --json

# Practice burn (no launch.json): pass knobs explicitly
uv run python -m sem_hunt.operator_status traces/phase2-live-particle-find.jsonl \
  --started-utc <ISO-8601> --json
```

`<path>` is a campaign directory, a trial directory, or a `trace.jsonl`. Practice burns pass the trace file. Pass `--started-utc` when `launch.json` and `start_frame.png` are both absent.

Post the `line` field. `--json` is how you decide whether this wake is worth saying.

```text
coarse · trial 2/4 · cell 7/25 · eta ~6 min wall · last cell 3 hits · 15 actions / 23 s instrument
```

A done line adds answer, `gate_ok`, and `early_abort` or error, and drops ETA:

```text
done · trial 4/4 · answer 1.2e-05, -3.4e-06 · gate_ok false · early_abort mid_miss · 73 actions / 91 s instrument
```

`eta ~3 min wall (coarse)` is only the rest of the coarse grid on the first trial. After one trial has finished, ETA is wall-clock from artifact timestamps: median finished-trial duration times trials not yet started, plus the unfinished part of the open trial. `eta unknown` means there is no start anchor. `eta past median` means this trial has already run longer than the finished ones and nothing else is queued.

Without `launch.json` and without `--trials` / `--grid-half`, the line keeps the count it knows and leaves the denominator blank (`trial 2`, `cell 7`).

## Cadence

Speak when any of these is true:

- the run just started
- `phase` changed since the last line you posted
- coarse `coarse_frac` crossed $0.25$, $0.50$, $0.75$, or $1$ (keep the last spoken fraction)
- a trial finished or failed (`trial_done`, `result.json`, or a failed trial)
- the operator asked for status (fallback; do not wait for this)

Stay quiet on the other `vision_coarse` wakes. Do not pause the run for a human to acknowledge a line.

## Confirm loop

Status lines are not gates. When the run was started with `--operator`, the yes/no protocol is [sem-operator-loop](../sem-operator-loop/SKILL.md). The process prompt is not the operator's keyboard.

If search already kept a hit, a coarse `cell 1/9 · eta ~N min` is leftover grid time stretched by gate waits. Say that it is not the zoom plan. Stage coordinates stay out of the status line.

After `sandbox_validate_particle` has been run, you may append its `verdict`. Do not invent GO / NO-GO before that command.

## Survey

This snapshot does not score mosaic tiles. If the trace already has a survey `phase` event (`overview`, `borders`, `die_pitch`, `ladder`), relay that name and the instrument time. Do not invent a tile ETA.

## On request

If the operator asks for status, point the snapshot at the live campaign, trial, or trace and post the `line` field. Do not start a run to answer. A question does not replace the cadence above while a run is already in flight.
