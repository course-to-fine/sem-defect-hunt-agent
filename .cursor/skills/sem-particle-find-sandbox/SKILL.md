---
name: sem-particle-find-sandbox
description: >-
  Agentic improve-until-pass loop for try-hunt-particle-find sandbox validation
  (staged-vision deep, propose-only). Machine-scored GO/NO-GO; no human PNG veto
  as a stop gate. Never Client.start / scored hunt-*.
---

# Particle-find sandbox improve-until-pass

**SoT writeup:** [`docs/campaigns/phase2-particle-find-sandbox-validation.md`](../../../docs/campaigns/phase2-particle-find-sandbox-validation.md)  
**Scorer:** `uv run sem-hunt-sandbox-validate-particle` (or `python -m sem_hunt.sandbox_validate_particle`)  
**Hunt:** [`staged_hunt.py`](../../../src/sem_hunt/staged_hunt.py) + [`vision_prompts.py`](../../../src/sem_hunt/vision_prompts.py)  
**Adversity:** [`sandbox_adversity.py`](../../../src/sem_hunt/sandbox_adversity.py) (writes `launch.json` at campaign start)

Never `Client.start` a challenge. Never open scored `hunt-*`. Never log API keys. Close orphan **sandbox** sessions only (not the open practice challenge).

## Goal

Iterate code + sandbox adversity until the scorer returns **`verdict=GO`**. Human PNG review is optional post-hoc reading of `report.md` — **not** a loop gate and not a pause.

## Machine GO (honest)

A campaign **GO** when **all** hold:

1. ≥ `min_positive` trials (default **1**) with:
   - `answer` non-null
   - `gate_ok` true (from `result.json` / `sharp`)
   - mid vision had ≥1 kept hit (`mid_refine_raw` / trace `vision_mid`)
   - refine vision had ≥1 kept hit (or propose used refine_best)
   - mid PNG exists and is not blank (`std` ≥ floor; default $5$ DN)
2. No trial evidence of challenge start/submit in the campaign
3. Offline refuse regressions still green:  
   `make smoke-contracts`

**NO-GO** if every trial is refuse-only (`weak_consensus` / `mid_miss` / empty coarse) or mid FOVs are blank after slew (bad ranking).

Scorer does **not** claim twin-graded correctness (sandbox has no truth coords).

## Loop (agent owns)

Cap: **`max_iters=5`** code changes, **`max_campaigns=5`** live sandbox campaigns per session, stop on GO or cap.

While a campaign is in flight, post phase, progress, ETA, and result with [sem-operator-status](../sem-operator-status/SKILL.md). Do not pause for a human acknowledgement between trials.

```text
while not GO and under caps:
  1. Diagnose last campaign (or start from phase2-particle-find-sandbox-validation.md)
  2. One lever only: cue | consensus/singleton | filters | mag/grid | focus/SNR
  3. make smoke-contracts
  4. Close orphan sandboxes; run adversity:
       --task try-hunt-particle-find --specimen mems \
       --engine staged-vision --profile deep --trials 4 \
       --grid-half 2 --master-seed <new> --model claude-sonnet-5-5
  5. Score: sem-hunt-sandbox-validate-particle traces/adversity-…
  6. Write the human-readable close-out with sem-campaign-report
     (campaign_report.md + per-trial report.md). Stop on the scorer
     verdict. Do not wait for PNG review.
  7. Append lab-notes + refresh validation note verdict
```

Prefer changing **cue / ranking / singleton policy** when mid is blank after slew (wrong target). Prefer **coverage** when coarse is empty. Prefer **mid/refine gates** when false proposes appear.

## Commands

```bash
# Score an existing campaign
uv run sem-hunt-sandbox-validate-particle \
  traces/adversity-try-hunt-particle-find-<utc> --min-positive 1

# One sandbox campaign (propose-only)
uv sync --group live --group vision
uv run python -m sem_hunt.sandbox_adversity \
  --task try-hunt-particle-find --specimen mems \
  --engine staged-vision --profile deep \
  --trials 4 --grid-half 2 --master-seed 40 \
  --model claude-sonnet-5-5 --out-root traces
```

## After GO

Update [`phase2-particle-find-sandbox-validation.md`](../../../docs/campaigns/phase2-particle-find-sandbox-validation.md) to **GO**, then live practice only via [sem-practice-burn](../sem-practice-burn/SKILL.md) (restart if wall past hard). Still one submit max on live; twin grade is the only true accept.

## Out of scope

- Human-in-the-loop PNG veto as a required gate
- Scored `hunt-particle-find`
- Re-enabling `autoFocus`
- Treating FakeSEM dry-run plant as locate quality
