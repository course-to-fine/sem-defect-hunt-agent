# Phase 2 review — `try-hunt-particle-find` practice burns

Date: 2026-12-15. Practice only (0 points). Scored `hunt-particle-find` stays frozen.

Ledger: [attempt-ledger.md](challenges/attempt-ledger.md). Clock: [milestones.md](milestones.md). Briefing: [try-hunt-particle-find.md](challenges/try-hunt-particle-find.md).

**Identity-gate sandbox follow-up:** [phase2-particle-find-sandbox-validation.md](phase2-particle-find-sandbox-validation.md) — **GO-with-veto**.

**Server check (after a6):** status `open`, session `QGJ44iLLv-uQTHmx1Ya6pw`, **3 attempts left**, `attempts_used=0`, `tries=4`, actions 12. Wall is $\approx 493\,\mathrm{s}$, not the ~68 s a6 burn — the open run’s clock kept going. a4–a6: **no submit**. Locate still open. Ledger: [attempt-ledger.md](challenges/attempt-ledger.md).

## Verdict

Plumbing, recovery, focus, and budget metering are good enough to hunt. **We are not solving locate.** Twin rejections are either wrong stage (`not at the target`) or soft image (`target not sharp`). The deep run fixed sharpness gating but still submitted a **die corner / patterned edge**, not a large loose particle — refine vision returned **zero hits** and fell back to the coarse pick.

**What holds back the next attempt:** false-positive particle picks on die geometry + no hard refuse when refine finds nothing + wall-clock burn without a human/second-opinion check before submit.

## Attempt scorecard

| Run | Trace | Twin reason | Local read |
| --- | --- | --- | --- |
| Sample A · submit 1 | `traces/phase2-live-particle-find/` | `not at the target` | Fast path (mag 600/2500, $3\times3$); ~16 actions / ~27 s |
| Sample A · submit 2 | `traces/phase2-live-particle-find-a2/` | `target not sharp` | Wider/lower mag; particle **centred** on refine but soft; ~32 / ~69 s; then run → `budget-time` |
| Sample B · submit 1 (after `restart`) | `traces/phase2-live-particle-find-a3/` | `not at the target` | `--profile deep`, grid_half 3; sharp gate **passed**; ~260 actions / ~960 s wall; refine FOV = L-corner, **no refine detections** |

Representative frames (gitignored):

- A2 refine (centred blob, soft): `traces/phase2-live-particle-find-a2/refine.png`
- A3 refine (geometry corner, wrong target): `traces/phase2-live-particle-find-a3/refine.png`

## What is working

| Area | Evidence |
| --- | --- |
| Challenge I/O | `open_challenge` / resume / `restart` / submit / no-DELETE-on-challenge-close |
| Recovery | Untilt, zero `rot`/`srot`, zero stig, `focus=wd`, optional `beamShiftReset` |
| Manual focus | Laplacian sweeps raise focus_gain (A3 ~1.35); never calls locked `autoFocus` |
| Sharp gate | A2 failed twin on sharpness; A3 parked-at-refine-dwell gate + retry → `gate_ok` |
| Budget / wall | Challenge `time_s_used` = wall; governor soft/hard bands; A3 ~80% time, ~62% actions |
| Staged pipeline | recover → coarse grid → slew → mid/fine → propose/submit; traces + PNG dumps |
| Practice CLI | `--engine staged-vision`, `--profile deep`, `--restart`, mag/grid overrides |

## What is not working

| Area | Evidence |
| --- | --- |
| **Target identity** | A3 refine is a sharp **pad/die corner**, not a compact contaminant. Cue says ignore die geometry; model still labels coarse cells as “loose particle” (18/49 cells, radii ~9 px, conf 0.55–0.8). |
| **Refine empty → still submit** | A3 `refine_raw.json` hits `[]`; code fell back to coarse best and submitted anyway. |
| **Size prior** | Task wants the **large** particle (≥15 px at submit). Coarse hits are small (~9 px at survey mag); `prefer_largest` still ranks weak false positives. |
| **Sample A wall waste** | Idle after A2 exhausted `budget-time` before a third submit on that sample. |
| **Action headroom unused** | A3 used ~260/420 actions while burning wall on vision latency — more stage survey / corroboration possible. |
| **Detector / beam** | Challenge start often BSE @ ~4 kV; we often hunt ETD @ 15 kV without A/B. Topography vs Z may matter for “large particle.” |

## What holds back the next attempt

1. **Wrong object class** — vision treats bright corners / dust as the particle. Until coarse+refine agree on a **compact foreign body** (not an L-corner), more focus or budget will not help.
2. **No refine corroboration gate** — empty or low-conf refine must **block submit**, not fall back blindly.
3. **No multi-cell consensus** — single best coarse cell is enough to slew; need ≥2 neighbouring cells or a mid-mag re-detect on the same feature.
4. **Wall clock is the scarce resource** — long Claude grids burn $t$ without improving identity. Next run should spend wall on **fewer, better** vision calls + human-in-the-loop veto if needed, not max grid by default.
5. **Current try has 3 attempts left** (a6 restart) and wall already $\approx 493\,\mathrm{s}$. A bad geometry submit still wastes a scarce attempt; do not resume from the stale “2 attempts left” figure.

## Optimize the next run (concrete)

Do **not** submit until these gates pass locally.

### Search / vision

1. **Reject geometry** in the cue + post-filter: drop hits whose notes/labels mention corner/edge/pad/track; require “compact / oval / bead” morphology; raise `min_radius_px` at refine (aim ≥15 px extent before submit).
2. **Refuse submit if refine `detections` empty** or refine conf &lt; threshold — return to mid-mag survey, do not use coarse fallback for live submit.
3. **Corroboration:** require the top coarse hit to appear again after slew (mid or refine) within ~few µm, or require 2+ coarse cells with consistent stage.
4. **Survey mag:** start ~100–150 (fuller die), short dwell / low res for coverage; only then 200–400 for particle candidates. Prefer **ETD and BSE** once on the same FOV when budget allows (Z vs topography).
5. **Rank by physical size** estimate (`radius_px * pixel`), not confidence alone; discard sub-threshold “dust.”

### Focus / SNR (keep what worked)

6. Keep manual focus + parked sharpness score; do **not** submit soft frames (A2 lesson).
7. At refine: dwell ~5 µs, short median stack; confirm ≥15 px across **and** visually particle-like before submit.

### Budget

8. Target **~80–85% wall** again, but **front-load** identity gates; stop the 7×7 Claude grind if no high-quality candidate by mid-budget.
9. Use remaining **actions** for focus + dual-detector + re-acquire, not more false-positive cells.
10. If wall is already &gt;50% with no corroborating particle: **pause / leave open** (or restart only with a written reason) — do not force a submit.

### Ops checklist before resume

```bash
# Optional: sandbox deep propose-only on mems (no Client.start)
uv run python -m sem_hunt.sandbox_adversity \
  --task try-hunt-particle-find --specimen mems \
  --engine staged-vision --profile deep --trials 1

# Live resume ONLY after refine shows a particle (not a corner)
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find \
  --engine staged-vision --profile deep \
  --trace traces/phase2-live-particle-find-a4.jsonl \
  --out-dir traces/phase2-live-particle-find-a4
```

Log the row in [attempt-ledger.md](challenges/attempt-ledger.md). Cap at **one** submit unless twin returns a soft “not sharp” with a clearly correct particle in FOV (then one focus-only retry).

## Explicitly out of scope for the next attempt

- Scored `hunt-particle-find`
- Blind third submit without refine corroboration
- Re-enabling `autoFocus` / `autoStig`

## Does not claim

A solved practice locate, calibrated false-positive rate, or that BSE vs ETD is settled for this task.
