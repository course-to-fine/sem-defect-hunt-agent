# SEM Defect Hunt — All 9 Challenge Briefings (Structured Reference)

> **Source:** `raw_challeges.md` (`virtual-sem-hackathon.bracara-photonics.com` · CoarseToFine / Brent)[cite: 1]
> **Total Challenges:** 9 unique tasks (18 entries total: 9 Practice + 9 Scored twins)[cite: 1]
> **Strategy:** Use Practice challenges now to prepare for the single-attempt Scored twins, which are saved for the last day of the competition[cite: 1].

---

## Ranking & Skill-Group Matrix

Challenges are ranked from **Rank 1 (Easiest / Foundational)** to **Rank 9 (Hardest / Advanced)** and grouped in the logical order of SEM skills required:

1. **Group A — Basic Manual Alignment & Coarse Localization** *(High tolerance, large features)*
2. **Group B — Basic Lateral Metrology (1D / 2D Sizing)** *(Measure diameter/length in SI metres)*
3. **Group C — Precision Sub-Micron Localization & Decoy Filtering** *(Tight tolerances, layered windows, fine gaps)*
4. **Group D — Advanced Angled / Charging-Sensitive Metrology** *(Sidewall angle in radians, `coat` locked)*

| Rank | Group | Challenge Title | Kind | Sample | Tolerance | Practice # | Scored # | Primary Skill Focus |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | A | Missing pillars | `locate` | Metalens | 3 µm | #6 | #15 | Low-mag pattern search, square etched gap, manual align |
| 2 | A | Loose particle | `locate` | General | 2 µm | #1 | #10 | Coarse align, find large particle vs. dust |
| 3 | B | Particle diameter | `measure` | General | 4 % rel. err | #2 | #11 | Manual calibration/sizing of large particle in metres |
| 4 | B | Unetched film | `measure` | Metalens | 3 % rel. err | #7 | #16 | Locate flat square patch & measure side length in metres |
| 5 | C | Cracked pad | `locate` | MEMS sensor | 1.5 µm | #3 | #12 | High-contrast edge focus on gold pad, narrow crack center |
| 6 | C | Open track | `locate` | Chip (M4) | 0.6 µm | #4 | #13 | Stepped window navigation, reject surface scratches |
| 7 | C | Short circuit | `locate` | Chip (M3) | 0.6 µm | #5 | #14 | Stepped window navigation, M3 inter-wire metal bridge |
| 8 | C | Electrode gap | `locate` | MEMS sensor | 0.45 µm | #8 | #17 | Sub-µm particle (< 1 µm) in comb fingers, tightest center |
| 9 | D | Pillar taper | `measure` | Metalens | 10 % rel. err | #9 | #18 | Sidewall angle (radians), 0.6 µm pillars, `coat` locked[cite: 1] |

---

## Global Rules, Budgets & Shared Conditions

### Shared Start Conditions (All 18 Runs)
- Stage starts off centre, tilted, and rotated
- Column misaligned and image out of focus
- Dust and other defects present
- Automatic corrections are OFF[cite: 1]

### Locked Controls
- **Standard (Challenges 1–8 / 10–17):** `autoBrightness`, `autoCB`, `autoContrast`, `autoFocus`, `autoLens`, `autoSource`, `autoStig`, `autoStigCentre`, `clearHistory`, `load`, `misalign`, `seed`, `specimen`, `unload`
- **Pillar taper only (#9 / #18):** Same list **plus `coat`** (cannot apply conductive coating)[cite: 1]

### Practice vs. Scored Twin Budgets

| Parameter | Practice (Challenges 1–9) | Scored Twin (Challenges 10–18) |
| :--- | :--- | :--- |
| Wall-clock time | 1200 s (server time minus engine wait) | 600 s |
| Actions (writes) | 420 | 150 (including final answer) |
| Attempts | 3 answers per run | 1 answer |
| Restart | Yes (new sample) | No |
| Base score | 1 (displayed score always 0) | 1000 |
| `t_ref` | 900 s | 900 s |
| Alarm penalty | 0 | 50 (per touch alarm) |
| Attempt penalty | 0 | 100[cite: 1] |

*Actions note:* A control change, button, or submission each count as a write; waiting does not[cite: 1].
*Clock note:* Instrument time advances only while the page is attached and open (about 1 s/s). Leaving to the challenge list pauses it[cite: 1].

### Scoring Formula (Scored Twins)
```text
score = base * q * exp(-t / t_ref) * exp(-charge / dose_ref) - alarm_penalty * alarms - attempt_penalty * (attempt - 1)
```
*(Never below 0; `q` in [0.5, 1] is answer quality where 1 = exact and 0.5 = at tolerance)*[cite: 1]

---

## Group A — Basic Manual Alignment & Coarse Localization

### Rank 1 — Missing pillars (Practice #6 / Scored #15)
- **Kind:** `locate` · **Fields:** `x` [m], `y` [m]
- **Tolerance:** `3 µm` (target in FOV, ≥ 15 px across, sharp)
- **Task:** Find the centre of a square on the metalens where both the film and the pillars are missing. Report stage X and Y in metres, within 3 µm of the centre. Keep the target in view, magnified and sharp[cite: 1].

### Rank 2 — Loose particle (Practice #1 / Scored #10)
- **Kind:** `locate` · **Fields:** `x` [m], `y` [m]
- **Tolerance:** `2 µm` (target in FOV, ≥ 15 px across, sharp)
- **Task:** Find the centre of the large loose particle on the sample. Report stage X and Y in metres, within 2 µm of the centre. Keep the target in view, magnified and sharp[cite: 1].

---

## Group B — Basic Lateral Metrology (1D / 2D Sizing)

### Rank 3 — Particle diameter (Practice #2 / Scored #11)
- **Kind:** `measure` · **Fields:** `value` [SI] (metres)
- **Tolerance:** `4 %` relative error
- **Task:** Measure the diameter of the large loose particle in metres. Maximum relative error is 4%[cite: 1].

### Rank 4 — Unetched film (Practice #7 / Scored #16)
- **Kind:** `measure` · **Fields:** `value` [SI] (metres)
- **Tolerance:** `3 %` relative error
- **Task:** Measure the side length of the unetched square on the metalens in metres. Look for a flat film with no pillars. Maximum relative error is 3%[cite: 1].

---

## Group C — Precision Sub-Micron Localization & Decoy Filtering

### Rank 5 — Cracked pad (Practice #3 / Scored #12)
- **Kind:** `locate` · **Fields:** `x` [m], `y` [m]
- **Tolerance:** `1.5 µm` (target in FOV, ≥ 15 px across, sharp)
- **Task:** Find the middle of a narrow crack in a gold contact pad on the MEMS sensor. Report stage X and Y in metres, within 1.5 µm of the centre. Keep the target in view, magnified and sharp[cite: 1].

### Rank 6 — Open track (Practice #4 / Scored #13)
- **Kind:** `locate` · **Fields:** `x` [m], `y` [m]
- **Tolerance:** `0.6 µm` (target in FOV, ≥ 15 px across, sharp)
- **Task:** Find the centre of a complete break in a wire on the fourth metal layer (M4). Look in the stepped window on the chip. A surface scratch does not count. Report stage X and Y in metres, within 0.6 µm of the centre. Keep the target in view, magnified and sharp[cite: 1].

### Rank 7 — Short circuit (Practice #5 / Scored #14)
- **Kind:** `locate` · **Fields:** `x` [m], `y` [m]
- **Tolerance:** `0.6 µm` (target in FOV, ≥ 15 px across, sharp)
- **Task:** Find the centre of a metal particle that connects two neighbouring wires on the third metal layer (M3). Look in the stepped window on the chip. Report stage X and Y in metres, within 0.6 µm of the centre. Keep the target in view, magnified and sharp[cite: 1].

### Rank 8 — Electrode gap (Practice #8 / Scored #17)
- **Kind:** `locate` · **Fields:** `x` [m], `y` [m]
- **Tolerance:** `0.45 µm` (target in FOV, ≥ 15 px across, sharp)
- **Task:** Find the centre of a particle smaller than 1 µm in a gap between the fingers of the MEMS sensor. Report stage X and Y in metres, within 0.45 µm of the centre. Keep the target in view, magnified and sharp[cite: 1].

---

## Group D — Advanced Angled / Charging-Sensitive Metrology

### Rank 9 — Pillar taper (Practice #9 / Scored #18)
- **Kind:** `measure` · **Fields:** `value` [SI] (radians)
- **Tolerance:** `10 %` relative error
- **Extra Locked Control:** `coat` (cannot coat the sample)
- **Task:** Measure the angle between the pillar sidewall and the vertical in radians. Use the test area beside the metalens. The pillars are 0.6 µm tall. Maximum relative error is 10%[cite: 1].

