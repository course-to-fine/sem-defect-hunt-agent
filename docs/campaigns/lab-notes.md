# Lab notes

Light chronological log of sandbox experiments. Hard numbers stay in the decision cards and in [budget-conservation.md](budget-conservation.md). This file records the question, the setup, where the frames are, and the qualitative result.

**Notes**

- Traces under `traces/` are gitignored.
- Borders, die pitch, and candidate counts stay unfilled until measured on purpose. Do not invent them here.
- Detector method: [sem-operator-controls.md](../research/sem-operator-controls.md#defect-highlight). Hunt survey default: [DC-003](../research/decision-cards/DC-003-hv-detector-wd.md).

## 2026-12-14 — HV, detector, SNR, stacks

**Question.** Which column knobs change grain and brightness on one MEMS field, and what a short median stack costs.

**Setup.** Sandbox, specimen `mems`, seed 1. Same-field HV × detector grid; separate dwell / spot / resolution grid; one 8-frame median stack.

**Artifacts.** `traces/control-hv/`, `traces/control-snr/`, `traces/sandbox-mems-stack8-median.png`.

**Result.** Numbers and the operating rule live in [DC-003](../research/decision-cards/DC-003-hv-detector-wd.md), [DC-002](../research/decision-cards/DC-002-instrument-snr-controls.md), and [DC-001](../research/decision-cards/DC-001-frame-denoise.md). This note does not restate them.

**Does not claim.** A detectability score, a locate error, or a published optimum for the twin.

## 2026-12-15 — MEMS mosaic presets

**Question.** On a full-extent mosaic, which beam setting makes defects easier to see by eye.

**Setup.** Sandbox, specimen `mems`, seed 1. Presets `etd_15kv`, `etd_5kv`, `bse_15kv`, `etd_15kv_dwell` (mag 500, two frames). Table of knobs: [sandbox-survey.md](sandbox-survey.md).

**Artifacts.** `traces/survey-mems-mosaic-etd_15kv/`, `traces/survey-mems-mosaic-etd_5kv/`, `traces/survey-mems-mosaic-bse_15kv/`, `traces/survey-mems-mosaic-etd_15kv_dwell/`. Open `report.md` in each directory (HTML review retired). Extent map: `traces/survey-mems-extent/`.

**Result.** Operator review: material defects are easier to pick out on the `bse_15kv` mosaic. The ETD mosaics keep surface relief (particles, cracks, shape). Review order for material-contrast defects is to open `bse_15kv` first. That is a look at frames already acquired. It does not change the hunt survey default in DC-003 (about 15 kV ETD, then BSE when Z-contrast is the question).

**Does not claim.** A detection rate, a false-positive count, or that BSE is the right channel for topography.

## 2026-12-15 — Other specimens and campaign rollups

**Question.** Repeat the preset table on `soimems`, `asic`, and `metalens`, and meter instrument time.

**Setup.** Seed 1. Campaign rollups record what each invocation finished. Directories on disk are the artifact list.

**Artifacts.**

- `soimems`: extent plus all four presets (`traces/survey-soimems-extent/`, `traces/survey-soimems-mosaic-etd_15kv/`, `…-etd_5kv/`, `…-bse_15kv/`, `…-etd_15kv_dwell/`).
- `asic`: ETD mosaics only (`traces/survey-asic-extent/`, `traces/survey-asic-mosaic-etd_15kv/`, `traces/survey-asic-mosaic-etd_5kv/`). No `bse_15kv` or dwell directory.
- `metalens`: no survey directory.
- Rollups: `traces/survey-campaign-20261215T223225Z.json` (partial; gateway errors on some later presets and on `asic` / `metalens` in that file) and `traces/survey-campaign-20261215T225029Z.json` (no new frames; sandbox session limit).

**Result.** Instrument time and action counts for the runs that wrote `run.timing` are in [budget-conservation.md](budget-conservation.md). Visual conclusions for `soimems` and `asic` are unwritten until those mosaics are reviewed. MEMS is the only specimen with a BSE-versus-ETD look recorded above.

**Does not claim.** That every preset in the rollup finished, or that the MEMS review transfers to `asic` or `metalens`.

## 2026-12-15 — Gap-particle adversity sandbox (scaffold)

**Question.** Can we rehearse challenge start adversity (off-centre, tilt/rot, defocus, stig/beam-shift, autos off) on `soimems` under the gap-particle practice envelope without `Client.start` / `submit`?

**Setup.** New campaign [`sandbox-adversity.md`](sandbox-adversity.md): sample challenge-like `start.controls`, open sandbox (or FakeSEM `--dry-run`), `NullFocus` + `BlobHuntPolicy`, record proposed $(x, y)$ only. Soft caps $1200\,\mathrm{s}$ / $420$ actions.

**Later.** Brightness `BlobHuntPolicy` was replaced by `VisionHuntPolicy` (`--engine vision`); staged-vision stays the default. See [sandbox-adversity.md](sandbox-adversity.md).

**Artifacts.** `traces/adversity-try-hunt-gap-particle-<utc>/` (gitignored) after a dry-run or live sandbox invocation.

**Result.** Code path landed; live trials not yet logged here.

**Does not claim.** A twin-graded locate, electrode-gap detectability, or Phase 2 readiness.

## 2026-12-15 — Staged vision adversity (scaffold)

**Question.** Can a vision-led recover→coarse→slew→refine→propose loop rehearse gap-particle adversity under the practice envelope with metered actions and Claude token usage?

**Setup.** Engine `staged-vision` (default): untilt / zero `rot`/`srot` / `focus=wd`; `locate-prompt-v1` contract; guide `pixel_to_stage`. Dry-run uses mock planted projection. Live needs twin + Anthropic. Skill: [sem-vision-prompt](../../.cursor/skills/sem-vision-prompt/SKILL.md).

**Artifacts.** `traces/adversity-try-hunt-gap-particle-<utc>/` with `budget_estimate` / `budget_delta` / `stages` / `vision_usage`.

**Result.** Code path landed; live Claude+twin trial not yet logged here.

**Does not claim.** Twin-graded locate quality or that Claude finds in-gap particles on `soimems`.

## 2026-12-15 — Practice staged-vision wire (Gate 1)

**Question.** Can live practice use the same recover→Claude locate→pixel→stage path as adversity, with submit under challenge locks?

**Setup.** `sem_hunt.practice --engine staged-vision` (default): dry-run FakeSEM + mock vision + submit; live uses `SemTwinSession.open_challenge` + Claude + submit. Recovery never calls `autoFocus`.

**Artifacts.** Code in `src/sem_hunt/practice.py` / `staged_hunt.py` (`submit=` flag). Trace paths for Phase 2: `traces/phase2-live-particle-find.jsonl`.

**Result.** Offline dry-run path green under pytest. Live Phase 2 burn logged separately in [attempt-ledger.md](challenges/attempt-ledger.md) when executed.

**Does not claim.** That Claude locate quality is ready for gap-particle (Phase 3).

## 2026-12-15 — Deep-profile live attempt (particle-find restart)

**Question.** With manual focus + budget burn toward ~80–90% of practice caps, can one deep submit pass twin locate?

**Setup.** Prior run hit `budget-time` (wall). `POST .../restart` new sample. `practice --live --profile deep --grid-half 3`. Wall metering on challenge sessions; governor soft 85% / hard 90%.

**Artifacts.** `traces/phase2-live-particle-find-a3/` (refine + parked + coarse grid). ~260 actions / ~960 s wall; sharp gate passed (`focus_gain`≈1.35).

**Result.** Submit incorrect: `not at the target`. Location/search still wrong despite focus OK. Stopped; 2 attempts remain on this restarted run.

**Does not claim.** A solved practice particle-find.

## 2026-12-15 — Deep resume refused submit (same restarted sample)

**Question.** With wall already spent on the restarted sample, can a lean deep resume (`grid_half=1`) still clear the sharp gate and submit?

**Setup.** Resume (no `--restart`). `practice --live --profile deep --grid-half 1`. Governor prior from twin `run.time_used` / `actions_used`.

**Artifacts.** `traces/phase2-live-particle-find-a3-submit/` (+ jsonl). Mid-mag hit; refine stack laplacian far below parked; `submit_refused`.

**Result.** No twin attempt spent. Totals ~381 actions / ~836 s (past hard action band). Run still open with 2 attempts left. Lesson: lean grid is not enough if focus+gate fail late; watch hard band before another deep sweep.

**Does not claim.** That the proposed stage was the loose particle.

## 2026-12-15 — Deep-profile sandbox rehearse (particle-find)

**Question.** Does `--profile deep` (manual focus, mid/fine locate, sharp gate) produce a usable refine frame under the practice envelope without submit?

**Setup.** Live sandbox adversity, task `try-hunt-particle-find`, `grid_half=2`, staged-vision deep, submit=False. Trace `traces/adversity-try-hunt-particle-find-20261216T011200Z/`.

**Artifacts.** Trial `trial-000-seed944905/staged/refine.png` (+ parked/retry). ~177 actions / ~55 s instrument; focus_gain ≈ 2.0; first gate compared fast-sweep scores to long-dwell stacks (too strict) — gate logic updated to score at refine dwell.

**Result.** Pipeline ran end-to-end (recover→focus→mid→refine→propose). Refine FOV was an edge/line field on that seed, not an obvious large particle — treat as plumbing OK, not locate-quality OK. Ready for attempt-3 live only after gate fix.

**Does not claim.** Twin-graded sharp locate or that the proposed stage is the loose particle.

## 2026-12-15 — Identity-gate sandbox validate (particle-find deep)

**Question.** After mid/refine corroboration gates, does staged-vision deep refuse when mid/refine find no particle (A3 failure mode)?

**Setup.** Live sandbox adversity, `mems`, `--engine staged-vision --profile deep`, `--master-seed 11`, submit=False. Closed orphan sandbox first (429). Model `claude-sonnet-5-5`.

**Artifacts.** `traces/adversity-try-hunt-particle-find-20261216T020617Z/trial-000-seed133802/` (+ `report.md`). Writeup: [phase2-particle-find-sandbox-validation.md](phase2-particle-find-sandbox-validation.md).

**Result.** Pipeline completed. Mid/refine hits empty on featureless FOVs; `gate_ok=false`, `answer=null` (no coarse fallback). Coarse still over-labels cells. **CONDITIONAL GO** for live resume with operator PNG veto.

**Does not claim.** Twin-graded locate or that coarse hits were real particles.

## 2026-12-15 — Pre-attempt harden + lean sandbox

**Question.** Do strong coarse consensus + mid-miss early abort + stricter geometry filter cut wall waste before the next practice try?

**Setup.** Twin preflight on open `try-hunt-particle-find`: wall $\approx 3423\,\mathrm{s}$, actions $387$ → **RESTART** required. Code: `require_strong_consensus`, mid-miss skip refine, compact-morphology geometry keep, deep `grid_half=1` / `min_confidence=0.55`. Sandbox lean `--master-seed 21` then `22`.

**Artifacts.** `traces/adversity-try-hunt-particle-find-20261216T022750Z/` (seed 21), `…T022916Z/` (seed 22). Writeup updated: [phase2-particle-find-sandbox-validation.md](phase2-particle-find-sandbox-validation.md).

**Result.** Both seeds `early_abort=weak_consensus`, no slew, $\approx 13$ actions. Mid-miss path covered by pytest. **GO-with-veto** for live `--restart` only; positive particle corroboration still unproven.

**Does not claim.** That the next restarted sample will yield strong consensus or a correct locate.

## 2026-12-15 — Complete-practice retune + a5/a6

**Question.** After lowering deep `min_confidence` to $0.35$ and adding singleton-large slew exception, can we submit a corroborated particle on the open try (or a restarted sample)?

**Setup.** Code retune + `--no-burn`. a5: resume sample 3. a6: `--restart` (sample 3 had two empty coarses; wall ~714 s).

**Artifacts.** `traces/phase2-live-particle-find-a5/`, `…-a6/` (+ jsonl).

**Result.** a5: nine coarse raw frames with zero detections (`no vision hits on coarse grid`). The a5 trace total is ~83 s (prior 21 s + session ~62 s); a ~714 s wall at restart is not in that trace. a6: two hits kept (conf 0.55 / $5.5\,\mathrm{px}$ and conf 0.35 / $6\,\mathrm{px}$) → `early_abort=weak_consensus`, no submit. Session `QGJ44iLLv-uQTHmx1Ya6pw` still open, 3 attempts left, `tries=4`, actions 12. Burn was ~68 s; a later server read shows wall $\approx 493\,\mathrm{s}$. **Phase 2 particle practice not closed.**

**Does not claim.** A solved locate.

## 2026-12-15 — Live a4 restart (lean deep, no submit)

**Question.** On a fresh sample after hard-budget exhaustion, does lean deep with strong-consensus / conf filters avoid a bad submit?

**Setup.** `practice --live --restart --profile deep --grid-half 1`. Session `_kiJJ9n-ed61t173Rbx3_g`.

**Artifacts.** `traces/phase2-live-particle-find-a4.jsonl` + out-dir (coarse PNGs only).

**Result.** No submit. One raw coarse hit (conf $0.15$, radius $3\,\mathrm{px}$) dropped by `min_confidence=0.55`; `n_hits=0` after filter; error `no vision hits on coarse grid`. ~12 actions / ~68 s wall; `attempts_used=0`. Run left open with full attempt budget.

**Does not claim.** That the large particle is absent from this sample — only that the lean coarse pass did not keep a high-confidence candidate.

## 2026-12-15 — Agentic sandbox validate loop (particle-find)

**Question.** Can we replace human PNG-veto gates with a machine scorer and an improve-until-pass agent loop?

**Setup.** New skill [sem-particle-find-sandbox](../../.cursor/skills/sem-particle-find-sandbox/SKILL.md); CLI `sem_hunt.sandbox_validate_particle`. Deep: `allow_singleton_large=False`; particle-find cue allows comb-resident contaminants. Caps: 5 code iters / 5 campaigns.

**Artifacts.** Scorer + skill; validation note updated to machine GO/NO-GO.

**Result.** Policy landed. Baseline campaign `…T030843Z` scores NO-GO; loop continued until scorer **GO** (see next note).

**Does not claim.** That the next campaign will GO, or twin-graded locate quality.

## 2026-12-16 — Particle-find sandbox validate GO

**Question.** After filter / refine-mag / scorer fixes, does any adversity trial show mid+refine hits with `gate_ok` and a non-blank mid FOV?

**Setup.** Live sandbox adversity, `mems`, staged-vision deep, `--master-seed 100`, `--trials 4`, propose-only. Levers in the loop: elongated-noncompact + frame-edge geometry filter; `refine_mag=1000`; scorer 16-bit PNG std (was false-blank via `convert("L")`); persist `gate_ok` on `result.json`; `mid_min_std` abort.

**Artifacts.** `traces/adversity-try-hunt-particle-find-20261216T055137Z/` (trial-000 positive). Writeup: [phase2-particle-find-sandbox-validation.md](phase2-particle-find-sandbox-validation.md).

**Result.** Scorer **GO** (`n_positive=1`). Trial-000: non-null answer, `gate_ok`, mid+refine hits, mid std $\approx 35$ DN on the 8-bit scale. Sandbox has no twin truth — GO is corroborating locate path only.

**Does not claim.** Practice `correct` or a scored `hunt-particle-find` result.

## 2026-12-15 — Coverage sandbox campaign (particle-find deep)

**Question.** With deep defaults at mag $100$ / `grid_half=2`, coarse radius floor $8$, and singleton-large $\geq 8\,\mathrm{px}$, does any of six adversity seeds reach mid+refine with a particle-like `gate_ok`?

**Setup.** Live sandbox adversity, `mems`, `--master-seed 30`, `--trials 6`, staged-vision deep, submit=False. Model `claude-sonnet-5-5`.

**Artifacts.** `traces/adversity-try-hunt-particle-find-20261216T030843Z/` (+ `campaign_report.md`). Writeup: [phase2-particle-find-sandbox-validation.md](phase2-particle-find-sandbox-validation.md).

**Result.** All six trials `ok=false`, `early_abort=mid_miss` after `singleton_large` slew. Trial 0 start frame shows a comb contaminant by eye; coarse ranked a different surface singleton and mid FOVs were empty. **NO-GO** for live submit until ranking/cue or consensus policy improves and a positive mid+refine path is shown.

**Does not claim.** Twin-graded locate quality or that the comb blob is the scored “large loose particle.”

## 2026-12-15 — Vision token probe (Claude)

**Question.** What does one wellformed Anthropic defect-ID call cost in tokens, and which model to use for image tasks.

**Setup.** Auth from `.local/keys.md` / env. First plumbing call used `traces/sandbox-particle-find-frame.png` **without** median stacking. Skill now requires prepared frames (DC-001) and prefers ETD+BSE when both exist. Model list via `--list-models`; default `claude-sonnet-5-5`.

**Artifacts.** `traces/vision-probe-sandbox-particle-find-frame/` (undenoised plumbing); `traces/vision-probe-sandbox-mems-stack8-median/` (prepared median stack, `--prepared`). Skill: [anthropic-vision-defect](../../.cursor/skills/anthropic-vision-defect/SKILL.md).

**Result.** Undenoised plumbing: ~2.3k total tokens (Sonnet 4.6). Prepared median stack on Sonnet 5.5: 2599 in / 413 out (3012 total), one low-confidence edge bead. Default for image defect-ID is `claude-sonnet-5-5` (`--list-models`).

**Does not claim.** A calibrated detectability score or that either hit is a confirmed particle.

## 2026-12-16 — False-color mid locate probe

**Question.** On the same registered mid frames, does one false-color ETD+BSE image improve Sonnet locate versus ETD-only and versus two PNGs in one call?

**Setup.** Offline replay, no instrument session. Model `claude-sonnet-5-5`, prompt `locate-prompt-v2`, one call per arm, no retry, no text judge. Identity filter plus deep floors ($r \ge 4\,\mathrm{px}$, confidence $\ge 0.25$). False-color is R = ETD, G = BSE, B = 0 on the ETD grid. Frozen pairs from `traces/adversity-try-hunt-particle-find-20261216T110044Z/`: anchors `trial-000-seed599831` and `trial-001-seed437939`; gain frame `trial-002-seed791655` (saved ETD `n_kept=0`, saved BSE `n_kept=1`). A win required a fused kept hit within $80\,\mathrm{px}$ of the ETD kept hit on both anchors, and a fused kept hit on the gain frame with both controls at zero.

**Artifacts.** `traces/vision-fusion-probe-20261216T114039Z/` (`result.json`, per-arm JSON, `falsecolor.png`). Nine calls, 38541 in / 1923 out (40464 total).

**Result.** **No win.** Both anchors: all three arms kept the same compact particle (trial-000 near $(u,v)=(738,385)$; trial-001 at $(298,527)$). Gain frame: ETD kept 0, false-color kept 0, dual-PNG kept 1 at $(247,287)$, $r=4\,\mathrm{px}$, confidence $0.55$. Mid-hunt stays single-gray ETD. No fused mid wiring and no sandbox campaign for this change.

**Does not claim.** Twin-graded correctness, or that dual-PNG should replace the mid locate.

## 2026-12-16 — Handoff: vision_retry landed; next = coarse ranking

**Question.** After same-frame `vision_retry`, is live particle-find still blocked by mid_miss from a bad slew?

**Setup.** Deep `vision_retry_max=1`. Sandbox master-seed 110 (`…T110044Z`). Practice a12 restart, grid_half=2, `--no-burn`.

**Artifacts.** Handoff writeup: [phase2-particle-find-sandbox-validation.md](phase2-particle-find-sandbox-validation.md) § Handoff. Traces: `…T110044Z/`, `phase2-live-particle-find-a12/`. Ledger a12 row.

**Result.** Sandbox GO; a12 no submit (`mid_miss`). Retry fires but does not fix wrong singleton slew. **Next on other server:** one ranking/cue/consensus lever, then sandbox, then resume/restart — no submit until mid+refine keep.

**Does not claim.** That ranking alone yields practice `correct`.
