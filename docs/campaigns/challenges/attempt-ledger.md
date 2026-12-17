# Live practice run ledger

Log every **live** practice burn (`try-hunt-*` on Bracara) — one ledger row per **run** (Start…end). Dry-run FakeSEM and the sandbox do not belong here. Filename kept as `attempt-ledger.md` for stable links.

**Policy:** prefer dry-run / Phase 1 sandbox validate until confident. Practice challenges allow 3 **attempts** (submits) per run and restart for a new sample — still treat live submits as scarce. Scored `hunt-*` stays **FROZEN** until Phase 4 ([index.md](index.md), [milestones.md](../milestones.md)). Sandbox validate is **not** logged here. Glossary: [playing-field.md](../../research/playing-field.md#modes-and-budgets-glossary).

## Log

| Date | Operator | Task ID | Attempt # in run | Result | Trace / notes |
| --- | --- | --- | --- | --- | --- |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | 1 | incorrect (`not at the target`); score 0; attempts_left=2; run `open` | `traces/phase2-live-particle-find.jsonl` + out-dir; staged-vision mag 600/2500 |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | 2 | incorrect (`target not sharp`); score 0; attempts_left=1; submit response `open` | `traces/phase2-live-particle-find-a2.jsonl` ends on that submit (32 act / ~69 s). Try 1 later closed `budget-time` before the a3 restart; that end is not in the jsonl |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | 1 (new sample after `restart`) | incorrect (`not at the target`); score 0; attempts_left=2; run `open` | `traces/phase2-live-particle-find-a3.jsonl` + out-dir; `--profile deep` grid_half=3; gate_ok; ~260 actions / ~960 s wall (~62% / ~80%) |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | — (same restarted sample) | **no submit** — `submit_refused` (sharpness gate; also past hard action band) | `traces/phase2-live-particle-find-a3-submit.jsonl` + out-dir; `--profile deep --grid-half 1`; mid hit then gate fail; attempts_left still **2** |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | — (new sample after 2nd `restart`) | **no submit** — one raw hit (conf 0.15, $r=3\,\mathrm{px}$) filtered out; error `no vision hits on coarse grid (after geometry filter)`; attempts_used=0 | `traces/phase2-live-particle-find-a4.jsonl` + out-dir; `--restart --profile deep --grid-half 1`; 12 act / ~68 s trace; session `_kiJJ9n-ed61t173Rbx3_g` (try 3) |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | — (resume same sample) | **no submit** — all 9 coarse raw frames have **zero** detections (not hits dropped by a threshold); attempts_used=0 | `traces/phase2-live-particle-find-a5.jsonl` + out-dir; resume `--profile deep --grid-half 1 --no-burn`; session +12 act / ~62 s; governor prior 12 act / 21 s (total ~24 act / ~83 s). The ~714 s wall is **not** in this trace |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | — (new sample after 3rd `restart`) | **no submit** — `early_abort=weak_consensus`; two hits kept (conf 0.55, $r=5.5\,\mathrm{px}$ and conf 0.35, $r=6\,\mathrm{px}$), not one cluster and not singleton-large; attempts_used=0; run `open` | `traces/phase2-live-particle-find-a6.jsonl` + out-dir; `--restart --profile deep --grid-half 1 --no-burn`; session `QGJ44iLLv-uQTHmx1Ya6pw` (try 4); trace 12 act / ~68 s |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | — (resume a7) | **no submit** — wide `--grid-half 2 --coarse-mag 100`; `early_abort=weak_consensus` | `traces/phase2-live-particle-find-a7/` |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | — (resume a8; **plan killed**) | **no submit** — `early_abort=mid_miss` after singleton slew; operator abandoned complete-practice plan; attempts_used=0; run still `open` | `traces/phase2-live-particle-find-a8/`; session `QGJ44iLLv-uQTHmx1Ya6pw`; ~112 act / wall ~944 s |
| 2026-12-16 | CoarseToFine | try-hunt-particle-find | — (new sample after 4th `restart`, a9) | **no submit** — raw coarse hits present but all dropped (`min_radius_px=8` / `min_confidence=0.35`); error `no vision hits on coarse grid (after geometry filter)`; attempts_used=0; run `open` | `traces/phase2-live-particle-find-a9/`; session `lq4mC7SMIzG6qSmqeH_Sfg` (try 5); ~28 act / ~202 s; deep grid_half=2 after sandbox GO |
| 2026-12-16 | CoarseToFine | try-hunt-particle-find | — (resume a9b) | **no submit** — `early_abort=mid_miss` after singleton slew to $r=55\,\mathrm{px}$ finger-tip FP; mid FOV had structure but zero vision hits; attempts_used=0 | `traces/phase2-live-particle-find-a9b/`; same session; filters relaxed to $r\ge4$ / conf $\ge0.25$; ~72 act / ~337 s session |
| 2026-12-16 | CoarseToFine | try-hunt-particle-find | — (5th `restart` a10 killed; resume a10b) | **no submit** — finger-tip filter removed large FPs; remaining hits were ~4 px beads → `singleton_large=false` / `weak_consensus`; attempts_used=0 | `traces/phase2-live-particle-find-a10b/`; session `zi1WDdLLtjCO0hY_x-_RzQ` (try 6); ~28 act / ~201 s |
| 2026-12-16 | CoarseToFine | try-hunt-particle-find | — (resume a11b) | **no submit** — singleton slew on $r=5\,\mathrm{px}$ / conf 0.5 bead then `mid_miss` (mid vision empty); attempts_used=0 | `traces/phase2-live-particle-find-a11b/`; same session; singleton floor aligned to `min_radius_px=4`; ~72 act / ~299 s |
| 2026-12-16 | CoarseToFine | try-hunt-particle-find | — (new sample after 6th `restart`, a12) | **no submit** — singleton slew ($r=28\,\mathrm{px}$, conf 0.3) then `early_abort=mid_miss`; mid raw hit filtered + `vision_mid_retry` returned empty; attempts_used=0; run `open` | `traces/phase2-live-particle-find-a12/`; session `8tVFDBbOXz6-2CM4Ux3Wrw` (try 7); deep grid_half=2 + `vision_retry_max=1`; 14 coarse retries; ~72 act / ~391 s |
| 2026-12-16 | CoarseToFine | try-hunt-particle-find | — (7th `restart`, a13) | **no submit** — process died `503: server busy` during refine focus, after mid and refine vision calls; attempts_used=0 | `traces/phase2-live-particle-find-a13/`; session `5FCiRvXn-_om89lpAS8ObQ` (try 8); `--restart` because try 7 wall was $\sim 4841\,\mathrm{s}$; ~158 act before the crash |
| 2026-12-16 | CoarseToFine | try-hunt-particle-find | — (resume a13b) | **no submit** — `early_abort=weak_consensus` (singleton confidence floor; no slew); attempts_used=0; run `open`; attempts_left=3 | `traces/phase2-live-particle-find-a13b/`; same session; deep `--no-burn`; session total ~186 act / ~553 s wall |
| 2026-12-16 | CoarseToFine | try-hunt-patch-unetched | — (first start, try 1) | **no submit** — `submit_refused` (measured edges clipped); attempts 0; score 0; run `open`; tries 1 | `traces/phase3-try-hunt-patch-unetched.jsonl` + out-dir; profile default, grid_half 1; vision kept a 17.5 px box inside the pillar disc; zooms 200× / 2387× / 29140×; no `--restart` |
| 2026-12-16 | CoarseToFine | try-hunt-patch-unetched | 1 (new sample after `--restart`, try 2) | incorrect (`value out of tolerance`); score 0; attempts_left=2; run `open` | `traces/phase3-try-hunt-patch-unetched-r2.jsonl` + out-dir; profile default, grid_half 1; film square kept (radius 48 px, speck on the disc rejected); zooms 200× / 998× / 1757×; edge-fit $59.9\,\mu\mathrm{m}$; 15 act / ~102 s |
| 2026-12-16 | CoarseToFine | try-hunt-patch-unetched | — (resume try 2, `--operator`) | **no submit** — twin `409: time budget spent`; status `budget-time`; attempts_left=2; score 0; session gone | `traces/phase3-try-hunt-patch-unetched-op.jsonl`; one `set` then stop; no frame; no `--restart` |
| 2026-12-17 | CoarseToFine | try-hunt-patch-unetched | — (new sample after `restart`) | **no submit** — 12 hunts, no gate pass; 8 misses (`search did not put the target class in frame`); 4 gate fails (fill 66%; edge scatter 31 px vs 15.3 px, 15.9 vs 14.4, 44.1 vs 14.9); median withheld; attempts not spent; run left open | `traces/unetched-practice-20261217T145335Z/`; session `6BBvf6CNkih9uh8EW1ekcA`; 361 act / server 851 s; stop was the 80% action band |
| 2026-12-17 | CoarseToFine | try-hunt-patch-unetched | — (resume same sample) | **no submit** — first `set` returned `409: time budget spent`; status `budget-time`; attempts 0; score 0; tries 3; session gone | `traces/unetched-practice-resume-20261217T153949Z/`; at the write, 361/420 actions, `sim_used` 289 s, `time_used` 2266 s, `timing` wall |

**Notes**

- **Attempt** = one submit inside the run (practice: up to 3). Wrong submit scores 0 and consumes one attempt.
- **Try / restart** = wire `tries` on `GET /v1/scores` — each practice `POST …/restart` opens a new sample with a fresh 3-attempt budget. Do not confuse with attempts left.
- **Resume** = `Client.start` without restart; same sample, remaining wall/actions/attempts. **Restart** = new sample + full budget (discards remaining attempts on the old sample).
- **Burn** / row = the whole live practice run. Restart starts a new sample — open a new ledger row (or mark “new sample after restart”).
- Client-side sharp gate / governor refuse is **not** a twin attempt — log it, but do not decrement attempts_left.
- Never log API keys or invite codes.

## Server check (2026-12-15)

`GET /v1/challenges`, `GET /v1/scores/me`, and the open session `state.run` for `try-hunt-particle-find`:

| Wire field | Value |
| --- | --- |
| status | `open` |
| session | `QGJ44iLLv-uQTHmx1Ya6pw` (a6, try 4) |
| `tries` | 4 (start + 3 restarts) |
| `attempts` / `attempts_used` | 0 |
| `attempts_left` | 3 |
| `actions_used` | 12 |
| `wall_used` / `time_used` | $\approx 493\,\mathrm{s}$ (clock kept running after the ~68 s a6 burn) |
| score | 0 |

Try map: 1 = first sample (two submits, then `budget-time`); 2 = a3 restart (one wrong submit + sharp refuse); 3 = a4 restart + a5 resume, session `_kiJJ9n-ed61t173Rbx3_g`; 4 = a6, the open run. Scored `hunt-*` rows do not belong here; those tasks are still unstarted.
