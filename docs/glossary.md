# Glossary

Name index for terms of art in this repo. Each entry is a disambiguation. The linked document owns the rule, the numbers, and the wire behavior.

**Notes**

- Contest modes stay in [playing-field.md](research/playing-field.md#modes-and-budgets-glossary).
- Instrument knobs and coordinates stay in [sem-operator-controls.md](research/sem-operator-controls.md) and [instrument-usage-guide.md](research/instrument-usage-guide.md).
- Survey procedure stays in [sandbox-survey.md](campaigns/sandbox-survey.md).

## Names

### Bracara

Bracara Photonics, host of the Virtual SEM hackathon API and the `sem-defect-hunt` scoreboard. [virtual-sem.md](campaigns/virtual-sem.md)

### FakeSEM

Offline stand-in used by a dry-run hunt when no twin session is open. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### INL

Institution named with Bracara Photonics as home of the Virtual SEM authors. [virtual-sem-instrument.md](research/virtual-sem-instrument.md)

### MLM3

Organizer hackathon. Deliverables are a video, a summary, and public code. Timeline: [mlm3-hackathon.md](campaigns/mlm3-hackathon.md).

### semtwin

Python client for the hackathon HTTP/WS API (`semtwin.Client` / `Session`). Vendored wheel under `vendor/`. [virtual-sem.md](campaigns/virtual-sem.md) · [twin-api.md](research/twin-api.md)

### Valency

Literature search used to tag method claims and keep a short bibliography. [valency-literature.md](research/valency-literature.md)

### Virtual SEM

Educational field-emission SEM simulator from INL and Bracara Photonics: a public browser demo and a separate hackathon API. [virtual-sem-instrument.md](research/virtual-sem-instrument.md)

## Contest

### attempt

One **submit** while a challenge still allows answers. The whole outing is a [run](#run). [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### briefing

Task text read before start: target, tolerance, and locks. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### budget

Cap on a run: `time`, `actions`, and `attempts`, with optional `dose`. [playing-field.md](research/playing-field.md#budgets)

### burn

Informal ledger name for one live practice [run](#run). [playing-field.md](research/playing-field.md#modes-and-budgets-glossary) · [attempt-ledger.md](campaigns/challenges/attempt-ledger.md)

### dry-run

Offline hunt on [FakeSEM](#fakesem), with no twin session. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### freeze

Campaign gate that keeps scored `hunt-*` tasks closed until Phase 4. [milestones.md](campaigns/milestones.md) · [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### hunt engine

Which locate loop practice and sandbox adversity run. **staged-vision** (default) recovers an untilted pose, median-stacks a coarse grid, asks Claude, slews, then refines. **vision** (`VisionHuntPolicy`, `--engine vision`) asks Claude on each acquired frame and slews with the same untilted map. Dry-run substitutes a planted mock for the Messages API. The brightness policy `BlobHuntPolicy` is retired. [sandbox-adversity.md](campaigns/sandbox-adversity.md)

### locate

Answer kind: stage $(x, y)$ in metres that centres the defect. [playing-field.md](research/playing-field.md#budgets)

### measure

Answer kind: one SI number, in metres or radians. [playing-field.md](research/playing-field.md#budgets)

### one-shot

Scored rule: one [attempt](#attempt) per `hunt-*` task per operator. [playing-field.md](research/playing-field.md#practice-vs-scored-challenges)

### Phase N

This repo’s campaign gate (Phase 0 through Phase 5). [milestones.md](campaigns/milestones.md)

### playtest

Organiser draft run. Latest-plays on the leaderboard omit these. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### practice challenge

Zero-point `try-hunt-*` run. Restarts are allowed and the score formula is `"0"`. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### restart

`POST …/challenges/{id}/restart` (practice): closes the current try and opens a **new sample** with a **fresh** time / actions / attempts budget. Discards remaining attempts on the old sample. CLI: `practice --restart`. Wire `scores.tries` increments. [playing-field.md](research/playing-field.md#resume-vs-restart)

### resume

`Client.start` / `practice --live` **without** `--restart`: continue the open try on the same sample with remaining wall, actions, and attempts. [playing-field.md](research/playing-field.md#resume-vs-restart)

### run

One outing from start until the session ends. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### try (practice)

One practice outing between start and end (or restart). Wire field `tries` on `GET /v1/scores` counts how many times the operator has opened a try (including restarts). Not the same as an **attempt** (one submit).

### sandbox

Free instrument session: chosen specimen and seed, no challenge and no score. Opened with `POST /v1/sessions`. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### scored challenge

Points-track `hunt-*` run: one attempt, and the wire sets `restart: false`. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### start

Opening a challenge run (`…/challenges/{id}/start`). [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### submit

Sending the locate or measure answer. Costs an action and, when attempts are limited, an attempt. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

### track

Ordered list of challenges on the contest. [playing-field.md](research/playing-field.md#modes-and-budgets-glossary)

## Clocks and score

### action

A budget write: setting controls, calling an instrument action, or submit. `wait` spends time. [twin-api.md](research/twin-api.md#what-counts-as-an-action)

### alarm

Count subtracted in the score through the alarm penalty. [playing-field.md](research/playing-field.md#scoring-planning-for-phase-4)

### charge

Beam charge accumulated on the run. It enters the score’s dose term when `dose_ref` is set. [playing-field.md](research/playing-field.md#scoring-planning-for-phase-4)

### dose

Optional budget and score channel for beam [charge](#charge). [playing-field.md](research/playing-field.md#budgets) · [twin-api.md](research/twin-api.md#default-score-formula)

### instrument clock

Time the column advances on `wait` and acquire. [playing-field.md](research/playing-field.md#clocks-wall-vs-instrument)

### wall clock

Server time since run start, minus engine-page wait. On Defect Hunt this is budget `time` and the score’s decay clock. [playing-field.md](research/playing-field.md#clocks-wall-vs-instrument)

## Instrument

### BSE

Backscattered electrons. Twin detector `bse`; brightness tracks atomic number ([Z-contrast](#z-contrast)). Method: [sem-operator-controls.md](research/sem-operator-controls.md#defect-highlight).

### CBS

Thermo-style name for a backscattered detector. The twin key is `bse`. [sem-operator-controls.md](research/sem-operator-controls.md)

### dwell

Pixel dwell time (`dwell`). Longer dwell raises signal and spends instrument time. [sem-operator-controls.md](research/sem-operator-controls.md)

### ETD

Everhart–Thornley detector. Twin detector `etd`; secondary-electron topography. Method: [sem-operator-controls.md](research/sem-operator-controls.md#defect-highlight).

### focus

Column focus (`focus`). Contest runs lock the autofocus family. [sem-operator-controls.md](research/sem-operator-controls.md)

### FOV

Field of view. Horizontal width is [HFW](#hfw); height follows the frame aspect. [instrument-usage-guide.md](research/instrument-usage-guide.md)

### frames

Repeated acquires at one pose, combined into one tile (median stack in the survey presets). [sandbox-survey.md](campaigns/sandbox-survey.md)

### HFW

Horizontal field width, in metres. Magnification sets it; the formula is in the usage guide. [instrument-usage-guide.md](research/instrument-usage-guide.md)

### HV

High voltage (accelerating voltage). Twin control `hv` is in volts. [sem-operator-controls.md](research/sem-operator-controls.md)

### image (u, v)

Pixel coordinates on the frame. Origin at the top-left; $u$ increases rightward, $v$ downward. [instrument-usage-guide.md](research/instrument-usage-guide.md)

### inlens

Twin detector key `inlens`, listed with `etd`, `bse`, and `lvd`. [sem-operator-controls.md](research/sem-operator-controls.md)

### lvd

Twin detector key `lvd`, listed with `etd`, `bse`, and `inlens`. Confirm the live `schema` before use. [sem-operator-controls.md](research/sem-operator-controls.md)

### magnification

Twin control `mag`. Sets [HFW](#hfw) and therefore pixel size. [instrument-usage-guide.md](research/instrument-usage-guide.md)

### pixel

Metres per pixel along the frame width. Formula is in the usage guide. [instrument-usage-guide.md](research/instrument-usage-guide.md)

### reduced area

Smaller scan window (`reduced`, `rsize`) or lower `res`, used for a faster look. [sem-operator-controls.md](research/sem-operator-controls.md)

### SE

Secondary electrons. Topographic signal; on this twin the [ETD](#etd) is that channel. [sem-operator-controls.md](research/sem-operator-controls.md) · [virtual-sem-instrument.md](research/virtual-sem-instrument.md)

### spot

Twin control `spot`, paired with [dwell](#dwell) when trading signal against time. [sem-operator-controls.md](research/sem-operator-controls.md)

### stage (x, y)

Specimen position under the beam, in metres (`stageX`, `stageY`). [instrument-usage-guide.md](research/instrument-usage-guide.md)

### stigmation

Astigmatism correction (`stigX`, `stigY`). [sem-operator-controls.md](research/sem-operator-controls.md)

### working distance

Working distance (`wd`), in metres, set with [focus](#focus). [instrument-usage-guide.md](research/instrument-usage-guide.md)

### Z-contrast

Brightness that tracks atomic number. That is the [BSE](#bse) channel. [sem-operator-controls.md](research/sem-operator-controls.md)

## Survey artifacts

### borders

Stage-space box of patterned sample versus empty stub, stored on `map.json`. [sandbox-survey.md](campaigns/sandbox-survey.md)

### campaign

Timed multi-specimen sandbox pass: an extent plus mosaic presets, and a rollup JSON. [sandbox-survey.md](campaigns/sandbox-survey.md)

### contaminant

Provisional defect candidate on a survey map, ranked for human review. [sandbox-survey.md](campaigns/sandbox-survey.md)

### extent

Low-magnification sandbox pass that maps sample borders before a hi-res mosaic. [sandbox-survey.md](campaigns/sandbox-survey.md)

### hotspot

Sparse site chosen for a hi-res or mag × HV ladder acquire. [sandbox-survey.md](campaigns/sandbox-survey.md)

### mosaic

Overlapping hi-res tiles covering the borders, so a review click lands in some field of view. [sandbox-survey.md](campaigns/sandbox-survey.md)

### overview

Stage-space stitch (`overview.png`) of survey fields of view. [sandbox-survey.md](campaigns/sandbox-survey.md) · [instrument-usage-guide.md](research/instrument-usage-guide.md)

### preset

Named beam setting for a mosaic (detector, HV, dwell, magnification, frames), such as `bse_15kv`. [sandbox-survey.md](campaigns/sandbox-survey.md)

### review page

Plaintext `report.md` for one survey or adversity directory: embedded representative frames plus links to the full image collection. [sandbox-survey.md](campaigns/sandbox-survey.md); skill [sem-campaign-report](../.cursor/skills/sem-campaign-report/SKILL.md) (repo root `.cursor/skills/`).

## Research process

### claim tag

Label on a literature row in the Valency spine (`historic_confirm`, `competition_constraint`, and the rest of the legend). [valency-literature.md](research/valency-literature.md#tag-legend)

### competition_constraint

Claim tag for a fact that comes from Bracara or MLM3 rules. [valency-literature.md](research/valency-literature.md#tag-legend)

### Decision Card

Short record of a pipeline choice: the choice, a hard number, the biases, and the stated rule. [decision-cards/README.md](research/decision-cards/README.md)

### keeper

Paper kept on the Valency spine and in [keepers.bib](research/keepers.bib). [valency-literature.md](research/valency-literature.md)

### SoT

Source of truth. [AGENTS.md](../AGENTS.md) lists which file owns which facts.
