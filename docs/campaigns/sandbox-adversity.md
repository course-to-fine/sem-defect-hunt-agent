# Sandbox adversity campaign (gap-particle)

Rehearse challenge **start conditions** in a **sandbox** session: no `Client.start`, no `submit`, no attempt-ledger burn. Default target is [`try-hunt-gap-particle`](challenges/try-hunt-gap-particle.md) (specimen `soimems`, locate $(x, y)$, practice soft caps).

Default engine is **staged-vision** (recover → coarse Claude locate → pixel→stage → refine → propose). `--engine vision` is the lighter frame-by-frame Claude locate (`VisionHuntPolicy`); dry-run uses the planted mock, live calls the Messages API.

Modes glossary: [playing-field.md](../research/playing-field.md#modes-and-budgets-glossary). Mosaic survey stays separate: [sandbox-survey.md](sandbox-survey.md). Prompt contract: [sem-vision-prompt](../../.cursor/skills/sem-vision-prompt/SKILL.md). Prep/ops: [anthropic-vision-defect](../../.cursor/skills/anthropic-vision-defect/SKILL.md).

## Shared start conditions → twin knobs

| Condition | Sandbox approach |
| --- | --- |
| Stage off-centre, tilted, rotated | Sample `stageX`/`stageY`, `tilt`, `rot`, `srot` and `set` after open |
| Column misaligned | Vary twin **seed**; sample `stigX`/`stigY`, `bsX`/`bsY`; leave align knobs at $0$ |
| Out of focus | Sample mismatched `focus` vs `wd` |
| Dust / defects | No API knob — sandbox already full dust |
| Autos off | Never call locked `auto*`; recovery uses `focus=wd` (not AF) |

## Staged-vision pipeline

1. **Recover** — `tilt=rot=srot=0`, `focus=wd` (batched); optional `beamShiftReset`. Pixel→stage is **refused** until untilted ([instrument-usage-guide.md](../research/instrument-usage-guide.md) §2.4).
2. **Coarse** — mag ~600 ETD, $3\times3$ grid (`--grid-half 1`), DC-001 median stack, Claude locate with `locate-prompt-v2`.
3. **Slew** — `pixel_to_stage` (guide sign) → `set(stageX, stageY)`.
4. **Refine** — higher mag, stack, Claude again, slew to centre.
5. **Propose** — log proposed $(x,y)$; never submit (sandbox only). Live practice uses the same engine via `sem_hunt.practice --live` with submit enabled — see [try-hunt-particle-find.md](challenges/try-hunt-particle-find.md).

## Vision engine

`--engine vision` runs `VisionHuntPolicy` in the scripted loop (sandbox: `NullFocus`, no submit). Same locate prompt and untilted `hit_to_stage` as staged-vision. No median stack, no deep profile, no sharpness gate.

1. If tilt, rotation, or scan rotation is nonzero, set them to $0$ and `focus=wd` before any pixel→stage conversion.
2. Set coarse magnification ($150$), then call Claude on the current frame.
3. Slew to the hit and step magnification $150 \to 400 \to 1200$. No hit: a $5\times5$ grid at $0.8\times\mathrm{HFW}$ around the start stage.
4. Propose when the hit is within $8\,\mathrm{px}$ of centre at $1200\times$. Cap is $40$ steps.

Dry-run passes `mock_planted_vision` (no API). Live passes `live_claude_vision`.

## Budget (soft caps)

Practice envelope: $1200\,\mathrm{s}$ / $420$ actions / $3$ proposals. Preflight:

```bash
uv run python -m sem_hunt.sandbox_adversity --estimate-only --grid-half 1 --stack-frames 2
```

Trial `result.json` stores `budget_estimate`, actuals, `budget_delta`, per-stage meters, and `vision_usage` tokens. Conservation log: [budget-conservation.md](budget-conservation.md).

## Run

```bash
uv sync --group dev
# Dry-run: FakeSEM + mock planted projection (geometry/metering; not vision quality)
uv run python -m sem_hunt.sandbox_adversity --dry-run --engine staged-vision --trials 1

# Frame-by-frame locate (FakeSEM mock; live uses Claude)
uv run python -m sem_hunt.sandbox_adversity --dry-run --engine vision --trials 1

# Live sandbox + Claude (SEMTWIN_KEY + ANTHROPIC_API_KEY; never starts a challenge)
uv sync --group live --group vision
uv run python -m sem_hunt.sandbox_adversity --trials 1 --master-seed 1 --model claude-sonnet-5-5
```

## Artifacts

```text
traces/adversity-try-hunt-gap-particle-<utc>/
  launch.json            # written at start: trials, grid_half, started_utc, knobs
  campaign.json          # written at end
  trial-000-seed<N>/
    adversity.json
    initial_pose.json
    start_frame.png
    end_frame.png
    trace.jsonl
    result.json          # proposed answer + budget_* + stages + vision_usage
    report.md            # plaintext trial report (embedded frames + staged/ links)
    staged/              # coarse_*.png, refine.png, raw vision JSON
  campaign_report.md     # index of trials
```

Regenerate reports:

```bash
uv run python -m sem_hunt.report traces/adversity-try-hunt-gap-particle-<utc>
```

## Hard rules

- Sandbox only. Never `Client.start`, never `submit`.
- Does **not** unlock Phase 2 practice.
- Secrets stay out of git; traces are gitignored.
- Do not invent tilted pixel→stage maps.

## Notes

- Dry-run staged vision re-centres near the FakeSEM plant after adversity so the mock FOV can see it; that step is offline-only.
- Live twin uses guide geometry (image left/top ↔ higher stage $X$/$Y$).
- Challenge dust fraction is organiser-only; sandbox dust is always on.
