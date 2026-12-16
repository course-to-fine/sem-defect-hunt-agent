# Budget conservation (estimate → run → reconcile)

Living SoT for **sandbox metering** and practice/scored **envelopes**. Refine the unit-cost table after every campaign that writes `run.timing` / `budget_delta`.

Challenge rules: [playing-field.md](../research/playing-field.md). Constants: [`sem_hunt.budget`](../../src/sem_hunt/budget.py). Estimator: [`sem_hunt.budget_estimate`](../../src/sem_hunt/budget_estimate.py). Sandbox ops: [sandbox-survey.md](sandbox-survey.md).

## Two lanes (do not conflate)

| Lane | Budget | Typical cost | Role |
| --- | --- | --- | --- |
| Sandbox survey / mosaic | Operator soft caps only | Extent ~50 act / ~64 s; mosaic ~208 act / ~268 s | Measure unit costs; map specimen; **never** spends practice clock |
| Practice hunt (`try-hunt-*`) | $1200\,\mathrm{s}$ / 420 act / 3 | Scripted ~6 wire acts; `VisionHuntPolicy` worst ~40 steps + focus + submit ≈ **~42** acts (one Claude locate per acquired frame) | Live scarce submits; hierarchical / sparse search |

Mosaics inform practice **strategy** (borders, BSE-first review, dwell/frames). They are not a template to replay inside a challenge run. Phase 2 practice is still gated after Phase 1 ([milestones.md](milestones.md)).

**Notes**

- Live twin: `set` / `act` / `submit` count as actions; `wait` and image reads do **not** ([twin-api.md](../research/twin-api.md)).
- FakeSEM still increments on `acquire` — dry-run action counts are inflated. Prefer live sandbox `run.timing.actions` for this table.
- Challenge `budget.time` is wall-clock; we compare **instrument_s** to envelopes as a rough proxy only.

## Challenge envelopes

| Limit | Practice | Scored |
| --- | --- | --- |
| Wall-clock time | $1200\,\mathrm{s}$ | $600\,\mathrm{s}$ |
| Actions | $420$ (reserve 1 for submit → ≤419 agent steps) | $150$ (reserve 1 → ≤149) |
| Attempts | $3$ | $1$ |

## Measured baselines (v0, 2026-12-15)

From gitignored `traces/*/map.json` → `run.timing` (live sandbox):

| Run | Tiles | Actions | Instrument s | Notes |
| --- | --- | --- | --- | --- |
| `survey-mems-extent` / `survey-soimems-extent` | 49 overview | **50** | **63.7** | 1-frame, dwell $1\,\mu\mathrm{s}$, mag 250 |
| `survey-soimems-mosaic-{etd_15kv,etd_5kv,bse_15kv}` | 64 hires (+49 carried overview) | **208** | **268.0** | 2-frame, dwell $5\,\mu\mathrm{s}$, mag 500, AF every 4 |

Campaign rollup `survey-campaign-20261215T223225Z.json`: `total_instrument_s` ≈ $663$ (partial; mems mosaics skipped as already present). Older mems mosaic maps lack `run.timing.actions` (pre-metering).

### Derived unit costs

- **Extent:** ≈ 1 write/tile + 1 beam setup → $\mathrm{actions} \approx n_{\mathrm{tiles}} + 1$; ≈ $1.30\,\mathrm{s}$/tile instrument ($63.7/49$).
- **Mosaic (current code):** 3 writes/tile (`set` stage + `_set_beam` + redundant `set(dwell,mag,hv)`) + 1 `autoFocus` every $N$ → $\mathrm{actions} \approx 3n + \lceil n/N\rceil$ (64 → 208 with $N=4$). Instrument ≈ $4.19\,\mathrm{s}$/tile at 2 frames ($268/64$ ≈ $2.09\,\mathrm{s}$/frame).

### Envelope check (why conservation matters)

- One 64-tile mosaic @ current writes: $208/420$ ≈ 50% practice actions, $268/1200$ ≈ 22% time.
- Full 4-preset mosaic table + extent: ≈ $4\times 208 + 50 = 882$ actions — exceeds practice; **sandbox-only**.
- Scored 150 actions: current mosaic already overruns; even coalesced (~1 set + AF/$N$ ≈ 80) is still >½ of scored.

## Cost models

Implemented in `budget_estimate.estimate_extent` / `estimate_mosaic` / `estimate_campaign`.

- Extent: $a = 1 + n$, $t = n \cdot f \cdot t_{\mathrm{ext,tile}}$
- Mosaic: $a = s\cdot n + \lceil n/N\rceil$, $t = n \cdot f \cdot t_{\mathrm{mos,frame}}$

with $s=3$ today ($s=1$ if sets coalesced), $N=$ `autofocus_every`, $f=$ frames. Tile counts: extent $(2\cdot\mathrm{half\_cells}+1)^2$ when no clip; mosaic from `plan_aabb_grid` when borders known, else fallback $n=64$.

## Operator loop

1. **Estimate** — `uv run python -m sem_hunt.survey_campaign --estimate-only …` (or `--estimate-only` on `survey` / `survey_hires`).
2. **Run** — live sandbox campaign; soft-warn if estimate exceeds `--max-total-instrument-s` / `--max-tiles` (pass `--force` to proceed).
3. **Reconcile** — rollup / `map.json` stores `budget_estimate`, `timing` actuals, and `budget_delta`.
4. **Refine** — if $|$pct error$|$ is large, update measured rows above and `UnitCosts` defaults in `budget_estimate.py`.

```bash
uv run python -m sem_hunt.survey_campaign \
  --estimate-only --specimens soimems --only bse_15kv etd_15kv
```

## Conservation rules

### Sandbox metering

- Batch stage+beam into **one** `set` per tile (today’s mosaic does 3).
- Raise `autofocus_every` (measured: $N=4$ → +16 writes / 64 tiles).
- Cap frames (2-frame mosaic ≈ $2\times$ instrument vs single-frame extent).

### Practice hunt (when Phase 2 opens)

- Reserve 1 action for submit (`agent_action_cap`).
- Keep explore grids sparse (`VisionHuntPolicy` `max_steps` / `grid_half`); focus before dense explore.
- Stack soft-cap ~5% of scored $600\,\mathrm{s}$ (~$30\,\mathrm{s}$) per [DC-001](../research/decision-cards/DC-001-frame-denoise.md).
- Prefer ROI after coarse find over full-FOV mosaics.
- Treat live submits as scarce: [attempt-ledger.md](challenges/attempt-ledger.md).

Also: [DC-002](../research/decision-cards/DC-002-instrument-snr-controls.md), [DC-003](../research/decision-cards/DC-003-hv-detector-wd.md), [sem-operator-controls.md](../research/sem-operator-controls.md).

## Staged vision hunt (estimate)

`estimate_vision_hunt(grid_half=1, stack_frames=2)` (write-oriented, **staged-vision** only): adversity+recovery+coarse $3\times3$+slew+refine ≈ **16** actions; instrument proxy $n_{\mathrm{frames}}\times 1.4\,\mathrm{s}$ with $n_{\mathrm{frames}}=1+9\cdot 2+2=21$ → ~$29.4\,\mathrm{s}$ (calibrated from live staged-vision ~2026-12-16). Vision calls ≈ $10$ (9 coarse + 1 refine). Soft-cap well under practice $420$ / $1200\,\mathrm{s}$.

`VisionHuntPolicy` (`--engine vision`) is a different meter: one Claude call per acquired frame, no median stack, `max_steps` $40$ plus focus and submit. Do not plan a deep burn with that estimate.

**Deep profile** (`--profile deep`): survey mag ~200, default `grid_half` 3 (7×7), manual focus/stig sweeps, mid+fine relocate, long-dwell refine stack, sharpness gate, burn toward 80–90% of practice. Live sandbox rehearse 2026-12-16 (`traces/adversity-try-hunt-particle-find-20261216T011200Z/`): ~177 actions / ~55 s instrument with `grid_half=2` (focus-dominated writes).

**Governor (live resume).** `BudgetGovernor` seeds prior from twin `run.actions_used` and `run.time_used` / `wall_used` (see `extract_twin_usage`). Soft ≈ 85%, hard ≈ 90% of practice caps. Past hard or failed sharpness gate → `submit_refused` (no twin attempt spent). When prior wall is already high, shrink `grid_half` (e.g. 1) and expect focus sweeps to dominate writes; do not plan a full 7×7 + burn.

Live deep resume 2026-12-15 (`traces/phase2-live-particle-find-a3-submit/`): prior ≈ 254 act / 499 s; session ≈ 127 act / 337 s; totals past hard actions; gate refused submit (refine stack soft vs parked).

```bash
uv run python -m sem_hunt.sandbox_adversity --estimate-only
```

Reconcile from trial `result.json` → `budget_delta` after each live staged run; refine `frame_instrument_s` here when actuals land.

## Refine log

| Date | Change |
| --- | --- |
| 2026-12-15 | v0 from mems/soimems extent + soimems mosaics |
| 2026-12-15 | staged vision hunt preflight (`estimate_vision_hunt`) |
| 2026-12-15 | governor reads twin `time_used`/`wall_used`; deep resume refuse lessons |
