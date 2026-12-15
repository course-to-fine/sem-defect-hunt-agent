# Virtual SEM instrument dossier

Date: 2026-12-14. Primary sources only — do not invent physics or OpenAPI behavior from method papers.

Companion: [instrument-usage-guide.md](instrument-usage-guide.md) (usage + coordinates) · [playing-field.md](playing-field.md) (contest rules) · [twin-api.md](twin-api.md) (HTTP/WS digest) · [valency-literature.md](valency-literature.md) (method priors).

## Identity

| Field | Value |
| --- | --- |
| Product | Virtual SEM / SEM Simulator (INL + Bracara Photonics) |
| Authors | Diogo E. Aguiam, Joana D. Santos (INL); Joana validated realism vs real SEM; Inês S. Garcia helped sample features (LinkedIn) |
| Hosts | [virtual-sem.bracara-photonics.com](https://virtual-sem.bracara-photonics.com/) (edu UI); [virtual-sem-hackathon.bracara-photonics.com](https://virtual-sem-hackathon.bracara-photonics.com/) (hackathon API) |
| Code | [daguiam/virtual-instruments-SEM](https://github.com/daguiam/virtual-instruments-SEM); client [daguiam/semtwin-hackathon](https://github.com/daguiam/semtwin-hackathon) |
| Hackathon competition | `sem-defect-hunt` (3.2 Defect Hunt) |

## Is / Is not

| Is | Is not |
| --- | --- |
| Educational / training FE-SEM with realistic control panel | A calibrated digital twin of a named commercial SEM |
| Control-panel **terminology** that leans FEI / Thermo Fisher xT (Column / Vacuum / Navigation; Beam On; Pump/Vent) | A Quanta, Apreo, or Prisma product twin |
| Empirical, physically *motivated* imaging model (focus, DoF, astig, probe, kV, noise, charging, drift, …) | Monte-Carlo electron transport |
| Procedural, to-scale chip specimens with reproducible **seed** | A published, peer-reviewed SEM twin method paper (none found as of 2026-12-14) |
| Browser WebGL demo + separate hackathon HTTP/WS API (`semtwin`) | Ground truth for real-instrument metrology claims |
| Origin of Defect Hunt mini-game (Joana D. Santos idea — LinkedIn ~2026-09) | Bracara Studio flat-optics inverse-design product |

Public simulator self-description (paraphrase of site copy): training and demonstration tool; physics empirical and not calibrated to a specific instrument; captures stay local in the browser build.

Operator session SOP (UI): [tutorial-operate-sem.md](../campaigns/challenges/tutorial-operate-sem.md). Twin knob bridge: [sem-operator-controls.md](sem-operator-controls.md).

## Physics / imaging (from public simulator copy)

Documented effects the authors claim to model empirically:

- Focus and depth of field; elliptical Gaussian blur from geometric defocus + probe size
- Astigmatism / stigmators; probe size and current; HV and interaction volume
- SE (ETD topographic) and BSE (Z-contrast) detector models; shot noise vs dwell; charging and drift
- Line-edge roughness and etch marks on procedural geometries

**Non-claim:** this dossier does not assert quantitative match to any lab SEM beyond the authors’ qualitative validation note.

## Specimens and Defect Hunt

Procedural dies on a stub (examples named on the public site include MEMS, CPU die, photonic IC, metalens / DOE, photoresist marks, etc.). Random **seed** fixes particles, grain, roughness, hidden column astigmatism, and noise sequence — same seed → same specimen (shareable / repeatable exercises).

Defect Hunt (contest + mini-game lineage): find or measure defects (particles, cracks, opens/shorts, etch issues, cone angle, …) under misaligned column / unknown pose. Contest task table: [playing-field.md](playing-field.md).

## Twin neighborhood (roles, not a bake-off)

| System | Role relative to us |
| --- | --- |
| **Bracara Virtual SEM + semtwin** | Our contest API / practice twin |
| DTMicroscope (pycroscopy) | SPM/STEM digital twin notebooks — different stack |
| STEMGym (`2606.29592`) | Published SDM benchmark under dose budgets — method prior, not our API |
| Coupled digital twins (`2607.05758`) | Conceptual planner↔twin split — method prior |
| EDMORE / TEM-view | Other MLM3 twin tracks — not 3.2 |

## Author prior publications (out of scope for SEM twin claims)

Aguiam / Bracara peer-reviewed trail is dominated by **flat optics, grayscale lithography, MEMS micromirrors**, e.g. Bracara Studio–related papers listed on [bracara-photonics.com/about](https://bracara-photonics.com/about/) (pyMOE, multilevel diffractive lenses, etc.). Those support the authors’ optics/fabrication credibility; they **do not** validate the Virtual SEM imaging model and must not be cited as SEM-twin literature.

Public Virtual SEM announcement: Aguiam LinkedIn (~2026-09-30) describing the simulator and Defect Hunt with Joana D. Santos.

## Publication status (cluster F)

As of the Valency / open search pass logged under [`_valency_raw/`](_valency_raw/): **no peer-reviewed or arXiv paper identified that is specifically about this Virtual SEM / Bracara educational twin.** Tag: `literature_gap` for “published quantified Bracara Virtual SEM method.” See [valency-literature.md](valency-literature.md) cluster F.

## Spike notes (API)

- Hackathon `GET /v1/info` (2026-12-14 catalog spike): twin **v1.15.0**, `registration: invite`, competition `sem-defect-hunt` open.
- Auth: `X-API-Key` / env `SEMTWIN_KEY` (never commit).
- Full HTTP/WS SoT digest: [twin-api.md](twin-api.md) (from official [`/docs`](https://virtual-sem-hackathon.bracara-photonics.com/docs)).
