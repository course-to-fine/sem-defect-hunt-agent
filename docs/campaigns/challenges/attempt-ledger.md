# Live practice run ledger

Log every **live** practice burn (`try-hunt-*` on Bracara) — one ledger row per **run** (Start…end). Dry-run FakeSEM and the sandbox do not belong here. Filename kept as `attempt-ledger.md` for stable links.

**Policy:** prefer dry-run / Phase 1 sandbox validate until confident. Practice challenges allow 3 **attempts** (submits) per run and restart for a new sample — still treat live submits as scarce. Scored `hunt-*` stays **FROZEN** until Phase 4 ([index.md](index.md), [milestones.md](../milestones.md)). Sandbox validate is **not** logged here. Glossary: [playing-field.md](../../research/playing-field.md#modes-and-budgets-glossary).

## Log

| Date | Operator | Task ID | Attempt # in run | Result | Trace / notes |
| --- | --- | --- | --- | --- | --- |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | 1 | incorrect (`not at the target`); score 0; attempts_left=2; run `open` | `traces/phase2-live-particle-find.jsonl` + out-dir; staged-vision mag 600/2500 |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | 2 | incorrect (`target not sharp`); score 0; attempts_left=1 | `traces/phase2-live-particle-find-a2.jsonl`; then run ended `budget-time` (wall) before a 3rd submit on that sample |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | 1 (new sample after `restart`) | incorrect (`not at the target`); score 0; attempts_left=2; run `open` | `traces/phase2-live-particle-find-a3.jsonl` + out-dir; `--profile deep` grid_half=3; gate_ok; ~260 actions / ~960 s wall (~62% / ~80%) |
| 2026-12-15 | CoarseToFine | try-hunt-particle-find | — (same restarted sample) | **no submit** — `submit_refused` (sharpness gate; also past hard action band) | `traces/phase2-live-particle-find-a3-submit.jsonl` + out-dir; `--profile deep --grid-half 1`; mid hit then gate fail; attempts_left still **2** |

**Notes**

- **Attempt** = one submit inside the run (practice: up to 3). Wrong submit scores 0 and consumes one attempt.
- **Try / restart** = wire `tries` on `GET /v1/scores` — each practice `POST …/restart` opens a new sample with a fresh 3-attempt budget. Do not confuse with attempts left.
- **Resume** = `Client.start` without restart; same sample, remaining wall/actions/attempts. **Restart** = new sample + full budget (discards remaining attempts on the old sample).
- **Burn** / row = the whole live practice run. Restart starts a new sample — open a new ledger row (or mark “new sample after restart”).
- Client-side sharp gate / governor refuse is **not** a twin attempt — log it, but do not decrement attempts_left.
- Never log API keys or invite codes.
