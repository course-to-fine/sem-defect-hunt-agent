---
name: sem-practice-burn
description: >-
  Live practice-challenge burns (try-hunt-*): resume vs restart, deep profile,
  budget governor, sharp gate / submit_refused, attempt-ledger logging, and
  default status plus report close-out. Use when running or debugging Phase 2+
  practice --live. Never opens scored hunt-*. Human choice only for irreversible
  resume, restart, or submit when attempts are scarce.
---

# Practice challenge burns

Code: [`practice.py`](../../../src/sem_hunt/practice.py), [`staged_hunt.py`](../../../src/sem_hunt/staged_hunt.py), [`policy.py`](../../../src/sem_hunt/policy.py) (`VisionHuntPolicy`), [`budget_governor.py`](../../../src/sem_hunt/budget_governor.py).  
Rules: [playing-field.md](../../../docs/research/playing-field.md) (resume vs restart).  
Ledger: [attempt-ledger.md](../../../docs/campaigns/challenges/attempt-ledger.md).  
Clock: [milestones.md](../../../docs/campaigns/milestones.md).

Never `Start` scored `hunt-*`. Never log API keys.

Before burning live particle-find after a sandbox NO-GO, run the agentic sandbox loop in [sem-particle-find-sandbox](../sem-particle-find-sandbox/SKILL.md) until `sandbox_validate_particle` returns **GO** (machine criteria — not a human PNG veto).

## Resume vs restart

| | Resume (default) | Restart (`--restart`) |
| --- | --- | --- |
| Wire | `Client.start` only | `POST …/restart` then `start` |
| Sample | Same | New |
| Budget | Remaining wall / actions / attempts | Fresh $1200\,\mathrm{s}$ / 420 / 3 |
| When | Attempts left; continue hunting | Old sample exhausted / `budget-time` / need new seed |

Wire `scores.tries` = how many tries (incl. restarts). **Attempt** = one submit on the current try. Client `submit_refused` does **not** spend an attempt.

## Live commands

```bash
# Resume open try
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find \
  --profile deep --grid-half 1 \
  --trace traces/phase2-live-particle-find.jsonl \
  --out-dir traces/phase2-live-particle-find

# New sample (discards remaining attempts on current try)
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find --restart …
```

Check remaining budget before a long deep sweep: twin `state.run.time_used` / `wall_used` / `actions_used`.

Ask the operator only when the next action is irreversible: `--restart` (discards remaining attempts on this try) or a live submit while attempts are scarce. Resume of an open try, status lines, and the close-out report do not wait for a chat reply. Do not `--restart` a practice try that is already `budget-time` unless the operator says so in chat.

An `--operator` sandbox trial uses [sem-operator-loop](../sem-operator-loop/SKILL.md). Unetched focus, contrast, and the three-frame measure use [sem-instrument-operate](../sem-instrument-operate/SKILL.md) and [sem-measure-error](../sem-measure-error/SKILL.md). That loop never submits.

Before the first acquire, and again before a live measure submit, follow [sem-try-hunt-campaign](../sem-try-hunt-campaign/SKILL.md). A live measure submit waits for an accepted outcome (gate pass, with the cluster). A gate fail and a gate pass far from that cluster are not submits.

While the burn is in flight, post phase, progress, ETA, and result with [sem-operator-status](../sem-operator-status/SKILL.md) on that skill’s cadence (start, phase change, finish). Pass `--started-utc` when the burn has no `launch.json`.

## Engines

Default `--engine staged-vision` is the path in the commands above (recover, median stack, Claude locate, deep profile, sharp gate).

`--engine vision` is `VisionHuntPolicy`: Claude locate on each acquired frame (`locate-prompt-v2`), mag ladder $150 / 400 / 1200$, no stack and no sharp gate. Dry-run uses `mock_planted_vision` (no API key). It replaces the retired brightness `BlobHuntPolicy`. Do not use it as the Phase 2 deep burn.

## Deep profile + governor

- `--profile deep`: manual focus, mid+refine locate, sharpness gate, optional burn to ~80–90%.
- Governor soft ≈ 85%, hard ≈ 90% of practice caps. Prior from twin `run.*` on resume (`time_used` / `wall_used` / `actions_used`).
- Past hard or failed sharp gate → `submit_refused` (log it; attempts_left unchanged).
- When prior wall/actions are already high, **shrink** `grid_half`; focus sweeps dominate the write budget.

## Sharp gate

Twin still requires target sharp ≥ 15 px at submit. Local gate compares refine-stack laplacian to parked/refine-dwell reference. Stack can look “softer” than a single parked frame — tune/gate carefully; do not burn attempts on soft FOVs.

## After every live submit, refuse, or early abort

Do this before declaring the burn done. Do not wait to be asked.

1. Append [attempt-ledger.md](../../../docs/campaigns/challenges/attempt-ledger.md).
2. Update Phase 2 bullet in [milestones.md](../../../docs/campaigns/milestones.md).
3. Write `report.md` beside the burn out-dir via [sem-campaign-report](../sem-campaign-report/SKILL.md). If the directory has no `result.json`, write the short hand report (status line, outcome, attempts left, link to the JSONL).
4. Optional lab note in [lab-notes.md](../../../docs/campaigns/lab-notes.md) (question / setup / qualitative only).

## Agent checklist

- [ ] Phase 2 human OK ticked; task is `try-hunt-*` only
- [ ] Know attempts_left vs `scores.tries` before choosing resume vs restart
- [ ] Trace + out-dir under `traces/`; no secrets
- [ ] Status line posted at start and at finish
- [ ] Ledger, milestones, and `report.md` updated before declaring done
- [ ] On refuse: do not claim the twin rejected an answer
- [ ] Scored `hunt-*` still frozen until Phase 4
