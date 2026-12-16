# Sandbox sample survey

Pre–Phase 2 exploration: open a **sandbox** session, tile the specimen, record every frame, and build a provisional map of sample borders, die repeats, and anomaly candidates. No challenge start, no submit, no attempt-ledger burn.

Status SoT for practice/score gates: [milestones.md](milestones.md). Modes: [playing-field.md](../research/playing-field.md#modes-and-budgets-glossary). Stage/image geometry: [instrument-usage-guide.md](../research/instrument-usage-guide.md). Budget metering: [budget-conservation.md](budget-conservation.md).

## Budget (estimate → reconcile)

Before a live campaign, print predicted actions / instrument time and % of practice/scored envelopes. After the run, `map.json` / campaign rollup store `budget_estimate`, actual `timing`, and `budget_delta`. Soft-warn if the estimate exceeds `--max-tiles` / `--max-total-instrument-s` (pass `--force` to proceed).

```bash
uv run python -m sem_hunt.survey_campaign --estimate-only \
  --specimens soimems --only bse_15kv
```

## Goals

1. Cover the stub / die with an HFW-stepped overview mosaic.
2. Estimate **sample borders** (patterned content vs empty stub) as a stage AABB.
3. Estimate **die pitch** (lattice period) inside the borders when repeats exist.
4. Rank provisional **defect / contaminant** candidates for human review.
5. Persist every survey acquire as a 16-bit PNG plus pose metadata.
6. Capture a **mag × HV ladder** at top hotspots for browser review / later annotation.

## Hard rules

- Sandbox only: `POST /v1/sessions` / `SemTwinSession.open_sandbox`. Never `Client.start`, never `submit`.
- Do not invent die extents or pitch in research SoT until measured; write results into the run `map.json`.
- Secrets stay out of git; write artifacts under gitignored `traces/`.
- Does **not** unlock Phase 2 practice — survey is free-instrument exploration only.

## Specimen / seed

| Default | Notes |
| --- | --- |
| Specimen `asic` | Die-like layout used by track crack/short briefings |
| Seed `1` | Reproducible; change deliberately |

CLI overrides: `--specimen`, `--seed`. Confirm loadable keys via live `schema` / sandbox open (`mems`, `soimems`, `metalens` as available).

## Phase recipe

| Phase | Mag / SNR | Motion | Output |
| --- | --- | --- | --- |
| A Overview | mag ~150, 15 kV ETD, short dwell | HFW-stepped grid (~0.75× hfw) | Tile PNGs + textures |
| B Borders | same | Threshold texture → stage AABB | `borders` in `map.json` |
| C Die repeats | mag ~400 | Mid tiles inside AABB; 2D autocorrelation | `lattice` (or `pitch_uncertain`) |
| D Ladder | see below | Top hotspots + optional lattice cells | Multi-scale / multi-HV tiles + `candidates` |

### Mag × HV ladder (phase D)

| | Default |
| --- | --- |
| Mags | 150, 400, 800, 1600 (`--ladder-mags`) |
| Full HV set (DC-003) | `15000:etd`, `5000:etd`, `15000:bse` (`--ladder-hv`) |
| Full ladder | Top **N=3** scored hotspots (`--full-ladder-hotspots`) |
| Other sites | Mag ladder only at survey **15 kV ETD** |

Dedup key: stage rounded to $1\,\mu\mathrm{m}$, mag, hv, detector (overview / pitch tiles count). Caps: `--max-tiles`, `--max-instrument-s`. Always `close()` the session.

## Artifacts

```text
traces/survey-<specimen>-<seed>-<utc>/
  survey.jsonl
  map.json              # borders, lattice, tiles (+ hv/detector), overview_meta, candidates
  review.html           # click overview → mag/HV gallery; export annotations.json
  tiles/*.png
  overview.png
```

Each tile record: path, stage $x$/$y$, `mag`, `hfw`, `pixel`, `hv`, `detector`, optional `res`/`dwell`, shape, phase, optional score/labels.

`overview_meta` maps the sidebar image → stage for click-to-zoom.
After a hi-res mosaic, the overview is a **stage-space stitch** of those FOVs
(correct aspect, SEM +X/+Y toward image left/top)—not a square contact sheet of
the old low-mag extent pass. Rebuild anytime with:

```bash
uv run python -m sem_hunt.survey_review traces/survey-mems-mosaic --rebuild-overview
```

## Review

Current keep under gitignored `traces/`: **`survey-mems-mosaic`** (plus Phase‑1 JSONL/PNGs and `control-snr` / `control-hv` for decision cards).

```bash
uv run python -m sem_hunt.survey_review traces/survey-mems-mosaic
# Open review.html:
# - stage-space mosaic: zoom out shows neighboring FOVs, not a lone shrunk tile
# - click overview → zooms mosaic on that stage point
# - drag to pan; scroll to zoom (focus follows view centre)
# - Mark sphere (or press s): click bead centre, drag to rim, Save sphere
#   → annotations store stage centre + radius_m (export JSON)
```

## Hi-res / denoise pass (after extent)

Uses DC-002 long dwell (~5 µs) + DC-001 median stack at blob hotspots, **or** a full-extent overlapping mosaic so every overview click has a covering hi-res tile. Produce a fresh extent run first, then mosaic from that map:

### Hotspots (sparse)

```bash
uv run python -m sem_hunt.survey_hires \
  --from-map traces/survey-mems-extent \
  --out traces/survey-mems-hires \
  --hires-mag 1200 --frames 4 --combine median \
  --max-hotspots 8 --grid-half 1
```

### Full-extent mosaic (click-anywhere coverage)

Tiles the mapped `borders` AABB at mag ~500 with ~0.7×HFW steps, copies overview tiles into the out map for review click→stage, and stacks 2 frames by default. Beam knobs: `--hv`, `--detector`, `--dwell`, `--hires-mag`, `--frames`.

```bash
uv run python -m sem_hunt.survey_hires \
  --from-map traces/survey-mems-mosaic \
  --out traces/survey-mems-mosaic-etd_15kv \
  --mosaic --hires-mag 500 --frames 2 --hv 15000 --detector etd \
  --autofocus-every 4 --max-tiles 80 --max-instrument-s 1800
open traces/survey-mems-mosaic-etd_15kv/review.html
```

### Multi-setting mosaic presets

Small sandbox A/B table (not exhaustive). Reuses borders from `--from-map`; writes `traces/<from>-<id>/`. Stops remaining presets if `--max-total-instrument-s` is exhausted.

| id | hv | detector | dwell | mag | frames |
| --- | --- | --- | --- | --- | --- |
| `etd_15kv` | $15000$ | etd | $5\times10^{-6}\,\mathrm{s}$ | $500$ | $2$ |
| `etd_5kv` | $5000$ | etd | $5\times10^{-6}\,\mathrm{s}$ | $500$ | $2$ |
| `bse_15kv` | $15000$ | bse | $5\times10^{-6}\,\mathrm{s}$ | $500$ | $2$ |
| `etd_15kv_dwell` | $15000$ | etd | $1\times10^{-5}\,\mathrm{s}$ | $500$ | $2$ |

**Review tip:** `bse_15kv` mosaics highlight defects well — open those first.

```bash
uv sync --group live
uv run python -m sem_hunt.survey_mosaic_presets \
  --from-map traces/survey-mems-mosaic \
  --max-tiles 80 --max-instrument-s 1800
# subset: --only etd_15kv etd_5kv
```

### Multi-specimen timed campaign (preferred exploration)

Extent + full preset table for loadable specimens `mems`, `soimems`, `asic`, `metalens` (seed 1). Records wall-clock stage timing and a `run` block in every `map.json` (instrument, initial pose, sample width/height, feature/lattice, zoom, timing). **No vision / Anthropic.** Resume skips dirs that already have `map.json`.

```bash
uv sync --group live
uv run python -m sem_hunt.survey_campaign \
  --out-root traces --seed 1 \
  --max-tiles 80 --max-instrument-s 1800
# subset: --specimens asic metalens --only bse_15kv etd_15kv
open traces/survey-asic-mosaic-bse_15kv/review.html   # prefer BSE for defects
```

Layout:

```text
traces/survey-<specimen>-extent/
traces/survey-<specimen>-mosaic-<preset>/
traces/survey-campaign-<utc>.json    # rollup; review_bse_first per specimen
```

`map.json` → `run`: `instrument`, `initial_pose`, `sample` (`width_m`/`height_m`), `feature`, `zoom`, `timing` (`overview_wall_s`, `borders_wall_s`, `mosaic_wall_s`, `stage_move_wall_s`, `acquire_wall_s`, `instrument_s`, …).

## Contaminant scoring

### Vision agent (preferred)

Offline Anthropic multimodal pass on hi-res tiles. Challenge briefing conditions the prompt; classical blob CV is **not** contaminant truth (too many patterned-MEMS false positives). Auth: `ANTHROPIC_API_KEY` in local `.env`, or a `Claude API Key` line in gitignored `.local/keys.md`. Secrets are never logged. CLI JSON and `raw_responses.jsonl` include `usage` (`input_tokens` / `output_tokens`).

**Always prepare frames** (median stack per [DC-001](../research/decision-cards/DC-001-frame-denoise.md)) before vision. Prefer **both ETD and BSE** when available. Agent skill: [anthropic-vision-defect](../../.cursor/skills/anthropic-vision-defect/SKILL.md). Default model: `claude-sonnet-5-5` (`--list-models` to refresh).

Prepared probe (denoised stack preferred over a raw single frame):

```bash
uv sync --group vision
uv run python -m sem_hunt.vision_detect --list-models
uv run python -m sem_hunt.vision_detect \
  --image traces/sandbox-mems-stack8-median.png \
  --challenge try-hunt-particle-find \
  --prepared
# dual-detector when both mosaics exist:
uv run python -m sem_hunt.vision_detect \
  --etd traces/survey-mems-mosaic-etd_15kv/overview.png \
  --bse traces/survey-mems-mosaic-bse_15kv/overview.png \
  --challenge try-hunt-particle-find \
  --prepared
```

Mosaic tile scoring:

```bash
uv run python -m sem_hunt.vision_detect \
  --from-map traces/survey-mems-mosaic-etd_15kv \
  --challenge try-hunt-particle-find \
  --phase hires --max-tiles 16
open traces/survey-mems-mosaic-etd_15kv/vision/gallery.html
```

Artifacts under `vision/` (mosaic) or `traces/vision-probe-*/` (probe):

```text
candidates.json / probe.json   # hits + usage totals; labels vision:*
tXXXX_highlight.png            # per-tile magenta/yellow overlay
mosaic_highlight.png           # full stage mosaic with all vision hits
gallery.html
raw_responses.jsonl            # model text + per-call usage (no API keys)
```

Also merges `vision:*` candidates into `map.json` (keeps non-vision entries) and refreshes `review.html`.

### Classical detect (cheap prior / overlay helper only)

Blob pass remains available for quick overlays; do not treat it as ground truth on patterned MEMS.

```bash
uv run python -m sem_hunt.survey_detect \
  --from-map traces/survey-mems-mosaic \
  --phase hires
```

**Color legend (both paths):** magenta translucent fill = candidate mask; yellow contour = rim.

## CLI

```bash
uv sync --group live     # live twin; dry-run needs only uv sync --group dev
uv sync --group vision   # Anthropic client for vision_detect
uv run python -m sem_hunt.survey --dry-run --out traces/survey-dry
uv run python -m sem_hunt.survey --specimen mems --seed 1 --out traces/survey-mems-extent
```

## Results

Qualitative review of the mosaics already acquired: [lab-notes.md](lab-notes.md). Metered action and instrument-time counts: [budget-conservation.md](budget-conservation.md). Measured borders, die pitch, and candidate counts stay unfilled until a run is reduced for those quantities. Do not invent them.
