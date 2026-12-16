# SEM operator controls — primer for Bracara Defect Hunt

Date: 2026-12-14. How to *think* about controlling an SEM for 3.2, mapped onto the twin.

Companions: [instrument-usage-guide.md](instrument-usage-guide.md) (coordinates) · [virtual-sem-instrument.md](virtual-sem-instrument.md) · [twin-api.md](twin-api.md) · [tutorial-operate-sem.md](../campaigns/challenges/tutorial-operate-sem.md) · [DC-001](decision-cards/DC-001-frame-denoise.md) · [DC-002](decision-cards/DC-002-instrument-snr-controls.md) · [DC-003](decision-cards/DC-003-hv-detector-wd.md) · [valency-literature.md](valency-literature.md) (clusters G/H).

## UI lineage (FEI / Thermo xT conventions)

The simulator panel **terminology** leans **FEI / Thermo Fisher xT** (Quanta / Nova NanoSEM / Apreo–class UIs), not a single literal hardware model and **not** a calibrated twin of those tools.

| Cue | Bracara / xT-style | Contrast |
| --- | --- | --- |
| Panel groups | **Column**, **Vacuum**, **Navigation** | — |
| Beam toggle | **Beam On** (click to switch HV/beam off) | JEOL **HT On/Off**; Zeiss SmartSEM **EHT On/Off** |
| Chamber | **Pump / Vent**; tri-color lamp (green high-vac ready; blinking amber transition; red vented ~760 Torr) | JEOL EVAC/VENT; Zeiss Vac Status |
| Vacuum class (SOP) | Roughing then turbo to ~$3\times10^{-6}$ Torr (~$4\times10^{-4}$ Pa); High Vac / Low Vac (VP) | Analytical HV/VP SEM *architecture* (Quanta/Prisma– or VEGA-comparable), not a named twin |

**Tag:** product / UI convention (`competition_constraint` adjacent). Do not cite Thermo product names as API calibration.

## Session map (simulator SOP)

Full digest: [tutorial-operate-sem.md](../campaigns/challenges/tutorial-operate-sem.md) (from `.local/raw_viewer_remote.md`).

```text
0 Safety
1 Sample exchange   Beam Off → Vent → Unload/Load → optional sputter (insulators)
2 Pump down         roughing → turbo → green HV lamp (beam interlocked)
3 Beam on           pick HV + detector → Beam On (~2.5 s ramp)
4 Find sample       low mag → rough focus
5 Navigate stage    X/Y, WD/Z, tilt, Home; touch alarm
6 Magnify/refocus   step zoom; Reduced area
7 Astigmatism       gun/aperture/lens align; stig; wobble
8 Capture           ABC; spot/dwell; slow scan; Save PNG
9 End               Beam off → Vent → Unload → Pump empty chamber
```

Sim starts **ready to image**; steps **1–3 optional** in-UI. Challenge runs lock exchange (`load`/`unload`/`specimen`/`seed`); contest skill ≈ steps **4–8** + ladder below. In-chamber sputter is pedagogical (real labs use a separate coater).

## Module → twin bridge

HTTP verbs from OpenAPI / [twin-api.md](twin-api.md): `POST .../controls` (SI knobs), `POST .../actions` (panel buttons), `POST .../wait` (clock). **Knob names** come from live `GET .../schema` and challenge `locked` — not from OpenAPI enums. Do not invent Pump/Vent fields.

| UI module / SOP step | Intent | Confirmed twin keys / actions | Typical challenge status |
| --- | --- | --- | --- |
| Vacuum / exchange (1–2, 9) | Vent, pump, load/unload, coat | `load`, `unload`, `specimen`, `seed`, `coat` (names from locks/schema) | Always locked: `specimen`, `seed`, `load`, `unload`, `clearHistory`; pillar taper also locks `coat` |
| Column HV / Beam On (3) | Landing voltage; beam state | `hv` (volts); beam-related actions via `act` if in schema | `hv` writable on practice (confirm live) |
| Detectors (3, 8) | Topography vs Z | `detector` = `etd` \| `bse` \| `inlens` \| `lvd` | writable |
| Navigation / stage (5) | Centre feature; WD | `stageX`, `stageY`, `wd` (and tilt/rot if in schema) | writable |
| Beam focus / stig (4, 6, 7) | Sharpness | `focus`, `stigX`, `stigY`; autos `autoFocus` / `autoStig` | autos usually locked |
| Scan / SNR (6, 8) | Speed vs noise | `dwell`, `spot`, `res`, `reduced`, `rsize`, `mag` | writable |
| Detectors CB (8) | Visibility | `brightness`, `contrast`; `autoCB` / ABC family | autos often locked |
| Capture | Frame for agent | `wait` + image / `acquire` — not a contest SUBMIT | — |

## Sponsor / vendor practice (Thermo Fisher)

Paraphrase of Thermo’s semiconductor SEM imaging overview ([thermofisher.com …/sem-imaging](https://www.thermofisher.com/us/en/home/semiconductors/sem-imaging.html)) — **vendor practice**, not a peer-reviewed method claim and **not** a description of our API.

- Device miniaturization pushes FA and process imaging toward **lower landing / accelerating voltages** so small features are not washed out by deep interaction volume, substrate bleed-through, or beam damage; high kV that once maximized signal/time-to-data is often wrong for advanced nodes.
- **Detector choice** matters: Everhart–Thornley (SE/ETD) for topography; backscattered (BSE / CBS-style) for materials / Z contrast (Thermo example images use ETD vs CBS on wire bonds).
- Thermo product lines (Apreo, Verios, Quattro, Phenom, …) illustrate commercial capability ranges — they are **not** the Bracara Virtual SEM.

**Tag:** product / sponsor fact (`competition_constraint` adjacent). Do not cite Thermo marketing as novelty or as twin calibration.

## Control map (intent → Thermo lean → Bracara key)

| Operator intent | Thermo-style lean | Twin key(s) | Practice locked? | Bias if wrong |
| --- | --- | --- | --- | --- |
| See small / surface features | Prefer lower kV | `hv` | no | High kV → deep interaction, bleed-through, damage |
| Topography / particles / cracks | SE / ETD | `detector=etd` | no | BSE may hide relief |
| Z / materials contrast (shorts, metals) | BSE | `detector=bse` (also `inlens`, `lvd`) | no | Wrong channel → false negatives |
| Sharpness | Focus / WD / stig | `focus`, `wd`, `stigX`, `stigY` | autos locked | Soft edges → locate/measure fail |
| SNR vs time | Dwell / current / integration | `dwell`, `spot`; stacks [DC-001](decision-cards/DC-001-frame-denoise.md) | no | Noise or clock burn [DC-002](decision-cards/DC-002-instrument-snr-controls.md) |
| Survey speed | Fast scan / reduced FOV | short `dwell`, low `res`, `reduced`/`rsize` | no | Miss fine defects until refine |
| Field of view / scale | Mag / stage | `mag`, stage X/Y | no | Wrong scale vs ≥15 px rule |
| Visibility (not physics SNR) | Brightness / contrast | `brightness`, `contrast` | autos locked | CB ≠ electron statistics |

Always re-read live `schema` / `challenge.locked`. Typical practice locks: autos + `specimen`/`seed`/load-unload family — **not** `hv`/`dwell`/`detector` (confirmed on `try-hunt-particle-find`). Twin **`hv` is in volts** (schema: $1000$–$30000\,\mathrm{V}$; 15 kV → `hv=15000`). Detectors: `etd` | `bse` | `inlens` | `lvd`.

## Defect highlight

How this campaign uses the two common channels when reviewing a mosaic. Hunt survey default stays [DC-003](decision-cards/DC-003-hv-detector-wd.md): about 15 kV ETD, then BSE when Z-contrast is the question. Mosaic review order is a separate step, logged in [lab-notes.md](../campaigns/lab-notes.md).

- **BSE** (`detector=bse`). Backscattered electrons leave the sample after a wide-angle scatter. The yield scales with atomic number, so the frame shows materials (Z) contrast: metals, shorts, and composition differences.
- **ETD** (`detector=etd`). Everhart–Thornley detector. It collects secondary electrons and shows topography: particles, cracks, and surface shape.
- **Review order.** For material-contrast defects on a mosaic already acquired, open the `bse_15kv` set first. Keep the ETD mosaic when the defect is relief. That order does not replace the DC-003 hunt survey default.

## Contest operating ladder

```text
1. Survey   short dwell, lower res/reduced, moderate HV, ETD
2. Align    manual focus + stig (autos locked)
3. Fine     longer dwell and/or short median stack; full res; lower HV if small surface defect
4. Commit   target in FOV, sharp, ≥15 px; submit (reserve action)
```

Ties: stacks [DC-001](decision-cards/DC-001-frame-denoise.md); dwell/spot/res [DC-002](decision-cards/DC-002-instrument-snr-controls.md); HV/detector/WD [DC-003](decision-cards/DC-003-hv-detector-wd.md). Budget: scored challenges **600 s** / **150** actions ([playing-field.md](playing-field.md)).

## Literature vs knobs

Survey [`2409.06833`](https://arxiv.org/abs/2409.06833) (SEM automatic defect inspection) and related CV papers teach **offline detection/classification on SEM images**, not how to set dwell/kV/WD on a live column. Use them for perception heads (cluster C); use cluster G/H + this primer for **instrument control**.

## Honesty

- Bracara twin is educational / empirically motivated — **not** a calibrated Thermo tool ([virtual-sem-instrument.md](virtual-sem-instrument.md), [submission-claims.md](submission-claims.md)).
- Panel language leans FEI/xT; physics remain empirical ([tutorial-operate-sem.md](../campaigns/challenges/tutorial-operate-sem.md)).
- Do not invent OpenAPI control names; confirm on live `schema` / `locked` ([twin-api.md](twin-api.md)).
