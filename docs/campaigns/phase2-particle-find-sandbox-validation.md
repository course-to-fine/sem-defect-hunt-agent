# Phase 2 sandbox validation — particle-find identity gates

Date: 2026-12-15 (updated: agentic improve-until-pass → **GO**). Sandbox only (`POST /v1/sessions`). No `Client.start`, no submit, no attempt burn.

Prior practice burns: [phase2-particle-find-review.md](phase2-particle-find-review.md). Adversity ops: [sandbox-adversity.md](sandbox-adversity.md). **Loop skill:** [sem-particle-find-sandbox](../../.cursor/skills/sem-particle-find-sandbox/SKILL.md). Related: [sem-campaign-report](../../.cursor/skills/sem-campaign-report/SKILL.md), [anthropic-vision-defect](../../.cursor/skills/anthropic-vision-defect/SKILL.md), [sem-vision-prompt](../../.cursor/skills/sem-vision-prompt/SKILL.md), [sem-practice-burn](../../.cursor/skills/sem-practice-burn/SKILL.md).

**Engine under test:** `--engine staged-vision --profile deep`. Not `--engine vision` (`VisionHuntPolicy`).

## Verdict

**GO** — `sandbox_validate_particle` on `traces/adversity-try-hunt-particle-find-20261216T055137Z/` (master-seed 100): **$n_{\text{positive}}=1$** (trial-000), mid+refine hits, `gate_ok`, mid frame std on 8-bit DN scale $\ge 5$.

Human PNG review is **not** a stop gate. Re-score:

```bash
uv run python -m sem_hunt.sandbox_validate_particle \
  traces/adversity-try-hunt-particle-find-20261216T055137Z --min-positive 1
```

| Criterion | Result |
| --- | --- |
| Twin budget preflight (open practice) | **RESTART** when live — session `QGJ44…` was past hard wall after a7/a8 |
| Machine scorer (`sandbox_validate_particle`) | **GO** on `…T055137Z` (`n_positive=1`) |
| Filters: elongated noncompact + frame-edge geometry | **landed** (seed80 diagnosis) |
| Deep `refine_mag=1000` | **landed** (seed90 blank-refine at $2000\times$) |
| Scorer 16-bit PNG std + propose-stage `gate_ok` | **landed** (false blank / missing `gate_ok`) |
| Mid blank-std abort (`mid_min_std`) | **landed** (skip hallucinated mid on empty FOV) |
| No challenge start / submit | **pass** |

## Machine GO (honest)

A campaign is **GO** when the scorer reports `verdict=GO` ($\ge 1$ trial with non-null `answer`, `gate_ok`, mid+refine hits $\ge 1$ each, mid PNG std $\ge$ floor on an ~8-bit DN scale). Twin truth is unavailable in sandbox — GO means corroborating locate path, not graded score.

## Loop history (short)

| Campaign | Seed | Result |
| --- | --- | --- |
| `…T030843Z` | 30 | NO-GO — singleton → blank mid |
| `…T034604Z` / `…T040441Z` | 40–60 | NO-GO — weak consensus / ranking |
| `…T041957Z` | 70 | NO-GO — refine max-radius killed mid-size hits |
| `…T044833Z` | 80 | NO-GO — elongated comb beat compact beads |
| `…T051823Z` | 90 | NO-GO — mid ok, refine miss at $2000\times$ |
| `…T055137Z` | 100 | **GO** — trial-000 mid+refine+`gate_ok` |
| `…T122547Z` | 121 | **GO** — `n_positive=2` after `singleton_min_confidence=0.45`; one `mid_miss` remains |

## Code deltas (GO path)

- [`vision_filter.py`](../../src/sem_hunt/vision_filter.py): elongated-noncompact reject; die-landmark edges (not bare “frame edge”)
- [`staged_hunt.py`](../../src/sem_hunt/staged_hunt.py): deep `refine_mag=1000`, coarse-only `max_radius`, `mid_min_std` abort
- [`sandbox_validate_particle.py`](../../src/sem_hunt/sandbox_validate_particle.py): 16-bit std; `gate_ok` from `sharp` / propose stage
- [`sandbox_adversity.py`](../../src/sem_hunt/sandbox_adversity.py): persist `gate_ok` + `sharp` on `result.json`

## Ops after GO

```bash
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find \
  --restart --engine staged-vision --profile deep --grid-half 2 \
  --trace traces/phase2-live-particle-find-a9.jsonl \
  --out-dir traces/phase2-live-particle-find-a9
```

Ledger: [attempt-ledger.md](challenges/attempt-ledger.md). One submit max. Twin grade is the only true accept.

## Handoff — next step (2026-12-16; move to other server)

**Stop here.** Development continues on another host. Do not open scored `hunt-*`.

**Landed this session**

- `vision_retry_max=1` on deep (same-frame identity re-ask) in [`staged_hunt.py`](../../src/sem_hunt/staged_hunt.py) + [`build_vision_retry_notes`](../../src/sem_hunt/vision_prompts.py); unit + forced live smoke OK
- Sandbox `…T110044Z` (master-seed 110): scorer **GO** ($n_{\text{positive}}=1$)
- Practice **a12** (`traces/phase2-live-particle-find-a12/`): try 7 session `8tVFDBbOXz6-2CM4Ux3Wrw` still **open**, **3 attempts left**, ~72 act / ~397 s used — **no submit**; `early_abort=mid_miss` after singleton slew ($r=28$, conf 0.3); mid saw pad-corner FP, retry empty

**Next lever (one change)**

Wrong coarse ranking / singleton target — not more retries. Diagnose a12 coarse winners vs mid PNG, then adjust cue / prefer-largest / singleton floor / consensus. Re-sandbox until GO holds with fewer refine-empty trials; resume a12 or `--restart` only after mid+refine keep a particle. Still one submit max on live.

**Bring / sync:** git tree (incl. uncommitted `vision_retry` if not pushed), `.env` / `.local/keys.md` (never commit), and traces above if useful for diagnosis.

## Explicitly out of scope

- Human PNG veto as a required validation gate
- Treating sandbox GO as practice `correct`
- Scored `hunt-particle-find`
- Re-enabling `autoFocus`

## Singleton confidence floor (2026-12-16)

Deep `singleton_min_confidence=0.45` in [`staged_hunt.py`](../../src/sem_hunt/staged_hunt.py). Coarse keep-filter stays `min_confidence=0.25`. A conf $0.3$ singleton now aborts `weak_consensus` instead of slewing (a12).

Re-score:

```bash
uv run python -m sem_hunt.sandbox_validate_particle \
  traces/adversity-try-hunt-particle-find-20261216T122547Z --min-positive 1
```

**GO** (`n_positive=2` / 4). Surviving singleton slews in this campaign were conf $0.80$–$0.85$, not the a12 $0.3$ band. Trial 2 still `mid_miss` after a conf $0.85$ slew. Live try 7 wall was already past $900\,\mathrm{s}$, so the next practice burn is `--restart`.

## Stage-range correction (2026-12-16)

The GO verdicts above predate the stage-range check. The twin clamps the stage to $\pm 0.6\,\mathrm{mm}$ silently, and the hunt converted hits from the commanded position, so a propose could name a pose the stage cannot reach. The scorer now rejects those. `…T122547Z` re-scores **GO** with $n_{\text{positive}}=1$, not 2 (trial-003 answered $x=-1391.6\,\mu\mathrm{m}$). Campaigns not on this host (`…T055137Z`, `…T110044Z`) have not been re-scored.

Fixes and probe numbers: [lab-notes.md](lab-notes.md) § Stage clamp and noise-driven focus. `…T135258Z` (master-seed 131) was stopped during trial 1. The completed campaign is `…T140206Z` (master-seed 141): scorer **GO**, $n_{\text{positive}}=4/4$, every answer inside $\pm 0.6\,\mathrm{mm}$. Re-score:

```bash
uv run python -m sem_hunt.sandbox_validate_particle \
  traces/adversity-try-hunt-particle-find-20261216T140206Z --min-positive 1
```

## Does not claim

A twin-graded locate, calibrated FP rate, or that sandbox GO equals practice `correct`.
