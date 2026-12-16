# 3.2 result validation — Valency spine

Date: 2026-12-14 (ported into this repo; cluster F added). Clusters C and H refreshed 2026-12-15. Protocol: gaia `valency-handbook-research` via [.cursor/skills/valency-campaign-research/SKILL.md](../../.cursor/skills/valency-campaign-research/SKILL.md).

**Access.** Valency MCP / CLI bridge after login; tokens never committed. Cluster dumps: [`_valency_raw/`](_valency_raw/). BibTeX: [keepers.bib](keepers.bib).

**Claim SoT.** [Campaign brief](../campaigns/virtual-sem.md) + [instrument dossier](virtual-sem-instrument.md) + [playing field](playing-field.md): one agent; misaligned SEM at unknown pose; explore under budget; find/measure defect; one-shot scoring.

**Rules (not literature claims).** 150 actions / 600 s; ≥15 px; units m / rad; one `SUBMIT` per task per operator → see playing-field.

**Instrument vs method.** Product facts and Is/Is-not live in [virtual-sem-instrument.md](virtual-sem-instrument.md). Clusters A–E are **method priors** for agent design. Cluster F asks whether the **Virtual SEM itself** is published.

## Tag legend

| Tag | Meaning |
| --- | --- |
| `historic_confirm` | Matches a known microscopy / ML result |
| `consistent_nuance` | Same direction; different instrument, sample, or scale |
| `candidate_novelty` | Design-specific quantified comparison sparsely covered |
| `competition_constraint` | Driven by Bracara / MLM3 rules |
| `literature_gap` | Little comparable work; do not upgrade to novelty |

---

## Claim ledger

### A. Optical readiness (focus / stig before hunt)

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| Data-driven AF+stig beats brittle classical AF | DeepFocus (`2305.04977`); SparseFocus one-shot (`2502.06452`); autocorr beam-shape SEM (`2610.11414`) | `historic_confirm` | DeepFocus phase-diversity CNN for WD+stig is the primary SEM AF keeper. |
| RL can learn alignment in sim then transfer | Gym/SAC STEM align (`2208.02865`); STEMGym dose-budget SDM (`2606.29592`) | `consistent_nuance` | Gym practice loop matches `semtwin`; STEMGym closer to 150/600 than BF-disk alone. |
| Early actions should buy sharpness before exploration | — | `competition_constraint` | Action budget is contest rules. |

**Design lean.** Short AF/stig bootstrap (DeepFocus-style or twin AF) before stage hunt.

### B. Explore under sparse budget

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| Cheap low-res then selective high-res beats dense scans | Learning-guided SEM (`2101.02746`); adaptive partial STEM RL (`2004.02786`); SPARSE selective rescan (`2604.24769`) | `historic_confirm` | Direct pattern for hunt under time/dose. |
| Policy chooses patches and when to stop | RL SEM defect bbox (`2311.11145`); U-SLADS (`1807.02233`) | `consistent_nuance` | Stop/trigger + next-ROI; domains ≠ Bracara specimens. |
| Coarse FOV → ROI → fine until defect ≥15 px | Starter scoring table | `competition_constraint` | Visibility floor is contest. |

**Design lean.** Hierarchical FOV/mag survey → ROI shortlist → fine scan.

### C. Defect localization / measurement

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| RL iteratively localizes defects on SEM images | `2311.11145` (DQN bbox on after-etch SEM) | `consistent_nuance` | Image-crop MDP, not stage+optics twin. |
| Supervised SEM defect CV is mature | SEMI-CenterNet (`2308.07180`); surveys (`2308.08376`, `2409.06833`); SEM-CLIP (`2502.14884`) | `historic_confirm` | Offline detector option from practice dumps. |
| One generic “defect” class for all nine tasks | — | `literature_gap` / reject | Mix of find / size / angle → task-conditioned heads. |

**Design lean.** Task ID → head (locator vs diameter vs cone angle).

Refresh 2026-12-15 (`C_refresh_defect.json`, `C_refresh_rl.json`): the same anchors sit in the top hits (`2311.11145`, `2409.06833`, `2308.07180`, `2308.08376`, `2502.14884`). Nearby offline models (`2307.08693` SEMI-DiffusionInst, `2211.02185` Mask R-CNN) stay inside the supervised-CV claim. Tags unchanged. No stage-and-optics twin among the hits.

### D. Agent / twin architecture

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| Separate instrument twin vs sample state for planning | Coupled digital twins (`2607.05758`); generalized EM twin (`2607.29411`) | `consistent_nuance` | Conceptual fit; not Bracara API. |
| Multistep reward / knowledge transfer for automated microscopy | Heterogeneous multistep workflows (`2611.11609`); networked autonomous EM (`2210.09791`) | `consistent_nuance` | Maps to nine hunt IDs. |
| Bracara Virtual SEM + nine hunt tasks has a published quantified twin method | — | `literature_gap` | See cluster F; leaderboard methods are `competition_constraint`. |

**Design lean.** MVP: perception + scripted/search on `semtwin`; RL later.

### E. Gym / sim-to-real (budgeted SDM)

Covered with A/D anchors: STEMGym (`2606.29592`), Augmented Microscopy RL (`2208.02865`). Tag mostly `consistent_nuance` relative to Bracara action/time budgets.

### F. Virtual SEM / educational SEM twin (instrument publication)

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| INL/Bracara Virtual SEM is described publicly as an educational FE-SEM simulator | Public site + Aguiam LinkedIn (~2026-09); see [virtual-sem-instrument.md](virtual-sem-instrument.md) | `competition_constraint` / product fact | Not a literature result; primary-source product copy. |
| A peer-reviewed or arXiv paper documents this Virtual SEM twin / Defect Hunt API as a quantified method | Valency + open search 2026-12-14 (`_valency_raw/F_*`) | `literature_gap` | No matching paper found; do not cite Studio flat-optics papers as SEM-twin validation. |
| Educational / browser SEM training tools exist in the wild | Cluster F search hits (generic simulators / training) if any | `consistent_nuance` | Neighboring education tools ≠ this API or contest. |

**Design lean.** Treat the twin as a **contest instrument API**, not a citable methods paper. Method design cites A–E keepers only.

### G. Acquisition SNR / denoise (Decision Card DC-001)

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| Limited SEM acquisition time forces a dwell / sampling / noise tradeoff | Fixed dwell budget SEM (`1801.04085`); SNR review (`2510.07886`) | `historic_confirm` | Direct match to 600 s clock thinking. |
| Multi-frame integration reduces uncorrelated SEM noise on a static scene | Lab SEM practice; real-time composition (`0910.0213`) | `historic_confirm` | Classic SNR lever; not Bracara-specific. |
| Under hard time budgets, selective acquisition beats dense full-FOV stacks | Learning-guided SEM (`2101.02746`) | `historic_confirm` | Same as cluster B; drives ROI stacks in the hunt loop. |
| Unregistered multi-frame stacks blur under drift | SEM RCC drift (`2410.23390`); multi-frame STEM drift (`2604.20558`) | `consistent_nuance` | Register or keep $n$ small / ROI. |
| Spatial / deep denoise can change extracted measures | DL roughness (`2310.14815`); PnP particle-beam denoise (`2208.14256`) | `consistent_nuance` | Unsafe as uncalibrated measure SoT. |
| Optimal $n$/dwell on Bracara under 600 s is published | — | `literature_gap` | Local MEMS 8-frame evidence only; see [DC-001](decision-cards/DC-001-frame-denoise.md). |
| Stack soft-cap ~5% of scoring clock | Contest budgets | `competition_constraint` | Rules. |

**Design lean.** Survey with short dwell + lower `res`/`reduced`; fine frames: **longer dwell** before large full-FOV stacks; short **median** / ROI stacks per [DC-001](decision-cards/DC-001-frame-denoise.md) + [DC-002](decision-cards/DC-002-instrument-snr-controls.md). No uncalibrated ML denoise for measure answers. Raw: [`_valency_raw/G_summary.md`](_valency_raw/G_summary.md).

### H. SEM operation / imaging practice (primer + DC-003)

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| Lower landing / accelerating voltage helps surface / small-feature SEM contrast | LVSEM CNT/SiO₂ (`2304.12999`); low-voltage imaging (`2212.02964`); Thermo semiconductor SEM page | `consistent_nuance` / product fact | Motivates twin `hv` policy; Thermo ≠ Bracara API |
| Focus / stig / beam shape before fine acquisition | Autocorr beam-shape SEM (`2610.11414`); DeepFocus lineage (A) | `historic_confirm` | Align before long dwell/stacks |
| Detector choice (SE vs BSE) changes topography vs Z contrast | Twin ETD/BSE models; SE DQE (`2008.01917`); Thermo ETD vs CBS examples | `historic_confirm` / product fact | Default ETD topography; BSE when materials contrast needed |
| SEM defect CV surveys do not prescribe column knobs | `2409.06833` (systematic review of offline inspection) | `historic_confirm` (CV) + `literature_gap` (controls) | Perception ≠ operating point |
| Dwell / dose / scan still dominate SNR under clock | `1801.04085`; `2510.07886` (also G) | `historic_confirm` | Ladder after HV/detector choice |
| Optimal Bracara HV / detector / WD under 600 s is published | — | `literature_gap` | Local A/B only; see [DC-003](decision-cards/DC-003-hv-detector-wd.md) |

**Design lean.** Survey at moderate HV + ETD; lower HV for small surface defects when contrast allows; set WD/focus/stig before burning dwell/stacks; BSE only when Z-contrast helps. Sandbox review of material-contrast defects opens the BSE mosaic first and keeps ETD for relief ([lab-notes.md](../campaigns/lab-notes.md)); that order is a local observation, and the hunt survey default remains [DC-003](decision-cards/DC-003-hv-detector-wd.md). Primer: [sem-operator-controls.md](sem-operator-controls.md). Raw: [`_valency_raw/H_summary.md`](_valency_raw/H_summary.md).

Refresh 2026-12-15 (`H_refresh_low_kv.json`, `H_refresh_bse_etd.json`): low-kV contrast again tops out at `2304.12999`. The detector-channel query was an ambiguous match (top similarity about 0.76) and returned channelling, forescatter, SE counting, and magnetic-domain contrast, not a contest-twin knob recipe. SE versus BSE stays `historic_confirm` / product fact on the existing anchors. The mosaic review order is not retagged.

---

## Historic / novelty summaries

**Historic.** DeepFocus-class AF/stig; learning-guided / adaptive / SPARSE EM scan; supervised SEM defect CV; Gym sim-to-real EM alignment; SEM multi-frame / dwell SNR practice; low-kV / detector operator practice (cluster H).

**Consistent nuance.** STEMGym dose budgets; RL SEM bbox localization; coupled / generalized EM twins; multistep workflow rewards; spatial/DL denoise metrology bias; stack drift blur.

**Candidate novelty (hedged).** Quantified end-to-end agent on **Bracara Virtual SEM** with unknown pose + nine heterogeneous answers under 150/600 — *not found as a published twin*.

**Explicit non-claims.** Do not claim novelty for RL autofocus, sparse SEM, or digital-twin SEM. Do not invent OpenAPI behavior from papers. Do not claim the Virtual SEM is a published calibrated twin.

---

## Cite-action table

### Keepers (BibTeX: [keepers.bib](keepers.bib))

| Key | Cluster | arXiv |
| --- | --- | --- |
| DeepFocus2023 | A | `2305.04977` |
| LearningGuidedSEM2021 | B | `2101.02746` |
| AdaptivePartialSTEM2020 | B | `2004.02786` |
| SPARSE2026 | B | `2604.24769` |
| AugmentedMicroscopyRL2022 | A/E | `2208.02865` |
| STEMGym2026 | E | `2606.29592` |
| RLDefectLocalize2023 | C | `2311.11145` |
| CoupledTwins2026 | D | `2607.05758` |
| SparseFocus2025 | A | `2502.06452` |
| GeneralizedEMTwin2026 | D | `2607.29411` |

### Optional (similar / survey)

SEMI-CenterNet `2308.07180`; SEM defect surveys `2308.08376`, `2409.06833`; multistep workflows `2611.11609`; SEM-CLIP `2502.14884`.

### Cluster G keepers (denoise)

| Key / id | Role |
| --- | --- |
| `1801.04085` | Fixed dwell-time budget in SEM |
| `2510.07886` | SEM SNR comprehensive review |
| `2101.02746` | Selective acquisition under budget (also B) |
| `2410.23390` | SEM multi-frame drift correction |
| `0910.0213` | Real-time multi-frame composition |
| `2208.14256` | PnP denoise for particle-beam micrographs |
| `2310.14815` | DL denoise ↔ roughness measure bias |
| `2604.20558` | Multi-frame STEM drift compensation (nuance) |

### Cluster H keepers (operator practice)

| Key / id | Role |
| --- | --- |
| `2304.12999` | LVSEM contrast / low-kV imaging |
| `2212.02964` | Low-voltage imaging motivation |
| `2610.11414` | Beam-shape / focus–stig optimization |
| `2008.01917` | Secondary-electron counting / DQE |
| `1801.04085` | Dwell budget (also G) |
| `2510.07886` | SEM SNR review (also G) |
| `2409.06833` | Offline SEM defect-inspection survey (not knobs) |

### Valency session notes

- `search_by_title` expects `query=` (not `title=`).
- `get_citing_papers` / `export_papers_bibtex` expect bare arXiv base ids (`2305.04977`).
- Cluster F (2026-12-14): no Bracara Virtual SEM twin paper in arXiv hits; see `_valency_raw/F_virtual_sem.json`.
- Cluster G (2026-12-14): Valency MCP ok via `scripts/valency_mcp_bridge.py` (`G_valency_*.json`). Earlier public-arXiv-only dumps retained but superseded for tagging.
- Cluster H (2026-12-14): low-kV / WD–detector / `2409.06833` dumps (`H_*.json`); summary [`H_summary.md`](_valency_raw/H_summary.md).
- Clusters C and H (2026-12-15): `list_sources` ok (`CH_list_sources.json`). C reconfirmed the same offline-CV and RL-bbox anchors. H detector query ambiguous; tags unchanged.

---

## Agent stack (literature → 3.2)

1. Practice `try-hunt-particle-find` E2E; log traces (STEMGym-style budget awareness).
2. Focus module (DeepFocus / SparseFocus lineage or twin AF).
3. Coarse→fine explore (Learning-guided / SPARSE / adaptive partial); stop at ≥15 px centered.
4. Task-specific answer head; units per starter table.
5. Reserve actions for `SUBMIT` (one-shot).
6. Denoise per [DC-001](decision-cards/DC-001-frame-denoise.md): short median / ROI stacks; no uncalibrated ML denoise for measure.

## Port / refresh log

- [x] Ported A–E spine + keepers + `_valency_raw` from robo-microscopy catalog (read-only seed)
- [x] Retargeted paths to this repo; instrument vs method split
- [x] Cluster F Virtual SEM instrument search
- [x] Cluster G acquisition SNR / denoise + [DC-001](decision-cards/DC-001-frame-denoise.md) (Valency MCP)
- [x] Cluster H SEM operator practice + [sem-operator-controls.md](sem-operator-controls.md) + [DC-003](decision-cards/DC-003-hv-detector-wd.md)
- [x] 2026-12-15 refresh of clusters C and H (tags unchanged; mosaic BSE-first review stays a lab note)
