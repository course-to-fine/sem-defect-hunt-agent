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

**Artifacts.** `traces/adversity-try-hunt-gap-particle-<utc>/` (gitignored) after a dry-run or live sandbox invocation.

**Result.** Code path landed; live trials not yet logged here.

**Does not claim.** A twin-graded locate, electrode-gap detectability, or Phase 2 readiness.

## 2026-12-15 — Staged vision adversity (scaffold)

**Question.** Can a vision-led recover→coarse→slew→refine→propose loop rehearse gap-particle adversity under the practice envelope with metered actions and Claude token usage?

**Setup.** Engine `staged-vision` (default): untilt / zero `rot`/`srot` / `focus=wd`; `locate-prompt-v1` contract; guide `pixel_to_stage`. Dry-run uses mock planted projection. Live needs twin + Anthropic. Skill: [sem-vision-prompt](../../.cursor/skills/sem-vision-prompt/SKILL.md).

**Artifacts.** `traces/adversity-try-hunt-gap-particle-<utc>/` with `budget_estimate` / `budget_delta` / `stages` / `vision_usage`.

**Result.** Code path landed; live Claude+twin trial not yet logged here.

**Does not claim.** Twin-graded locate quality or that Claude finds in-gap particles on `soimems`.

## 2026-12-15 — Vision token probe (Claude)

**Question.** What does one wellformed Anthropic defect-ID call cost in tokens, and which model to use for image tasks.

**Setup.** Auth from `.local/keys.md` / env. First plumbing call used `traces/sandbox-particle-find-frame.png` **without** median stacking. Skill now requires prepared frames (DC-001) and prefers ETD+BSE when both exist. Model list via `--list-models`; default `claude-sonnet-5-5`.

**Artifacts.** `traces/vision-probe-sandbox-particle-find-frame/` (undenoised plumbing); `traces/vision-probe-sandbox-mems-stack8-median/` (prepared median stack, `--prepared`). Skill: [anthropic-vision-defect](../../.cursor/skills/anthropic-vision-defect/SKILL.md).

**Result.** Undenoised plumbing: ~2.3k total tokens (Sonnet 4.6). Prepared median stack on Sonnet 5.5: 2599 in / 413 out (3012 total), one low-confidence edge bead. Default for image defect-ID is `claude-sonnet-5-5` (`--list-models`).

**Does not claim.** A calibrated detectability score or that either hit is a confirmed particle.
