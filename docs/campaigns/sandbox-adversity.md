# Sandbox adversity campaign (gap-particle)

Rehearse challenge **start conditions** in a **sandbox** session: no `Client.start`, no `submit`, no attempt-ledger burn. Default target is [`try-hunt-gap-particle`](challenges/try-hunt-gap-particle.md) (specimen `soimems`, locate $(x, y)$, practice soft caps).

Modes glossary: [playing-field.md](../research/playing-field.md#modes-and-budgets-glossary). Mosaic survey stays separate: [sandbox-survey.md](sandbox-survey.md).

## Shared start conditions → twin knobs

| Condition | Sandbox approach |
| --- | --- |
| Stage off-centre, tilted, rotated | Sample `stageX`/`stageY`, `tilt`, `rot`, `srot` and `set` after open |
| Column misaligned | Vary twin **seed** (hidden misalignments); sample `stigX`/`stigY`, `bsX`/`bsY`; leave `gt`/`gs`/`ap`/`sc` at $0$ as in challenge scrapes |
| Out of focus | Sample mismatched `focus` vs `wd` |
| Dust / defects | No API knob — sandbox already full dust |
| Autos off | Never call locked `auto*`; hunt uses `NullFocus` |

Sampler ranges follow scraped `start.controls` neighbourhoods from particle-find (gap-particle list entries had `start: null` until a run is opened). Live twin: clamp via `session.schema()` when available.

## Budget (soft caps)

Practice envelope from [`PRACTICE_BUDGET`](../../src/sem_hunt/budget.py): $1200\,\mathrm{s}$ / $420$ actions / $3$ proposed answers. Sandbox does **not** enforce the twin challenge clock; we stop the agent when the soft caps are hit. Tolerance $0.45\,\mu\mathrm{m}$ is metadata only — no server grade.

## Run

```bash
uv sync --group dev
# Dry-run (FakeSEM planted blob; proves loop + adversity apply)
uv run python -m sem_hunt.sandbox_adversity --dry-run --trials 2 --master-seed 1

# Live sandbox (needs SEMTWIN_KEY; never starts a challenge)
uv sync --group live
uv run python -m sem_hunt.sandbox_adversity --trials 3 --master-seed 1
```

Useful flags: `--task try-hunt-gap-particle`, `--specimen soimems`, `--seed 12 34 56` (explicit twin seeds), `--max-proposals 1` (default; up to $3$), `--out-root traces`, `--force`.

## Artifacts

```text
traces/adversity-try-hunt-gap-particle-<utc>/
  campaign.json
  trial-000-seed<N>/
    adversity.json
    initial_pose.json
    start_frame.png
    end_frame.png
    trace.jsonl
    result.json          # proposed answer; ok/grade is never twin-scored
```

## Hard rules

- Sandbox only: `SemTwinSession.open_sandbox`. Never `Client.start`, never `submit`.
- Does **not** unlock Phase 2 practice — this is free-instrument adversity rehearsal.
- Secrets stay out of git; traces are gitignored.

## Notes

- FakeSEM dry-run is a bright blob, not MEMS finger-gap geometry; it checks the propose-only loop and adversity `set`, not live twin acceptance (FOV / sharpness).
- Challenge dust fraction is organiser-only; sandbox dust is always on.
- `act("misalign")` is available in sandbox but locked on challenges; this campaign relies on seed + start-like stig/beam-shift instead.
