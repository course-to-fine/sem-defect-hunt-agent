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
