# SEM Defect Hunt — Practice Exercises & Scored Challenges (Master List)

## Title & Naming Key

- **Practice Prefix:**
  - *UI List:* `Practice (0 points) · [Title]`
  - *Briefing:* `Briefing · Practice (0 points) · [Title]`
- **Scored Prefix:**
  - *UI List:* `SEM Defect Hunt · [Title]`
  - *Briefing:* `Briefing · SEM Defect Hunt · [Title]`
- **Short Title Match:** For all 9 tasks, the core `[Title]` matches 1-to-1 between the UI list and the briefing text.
- **Known Internal IDs:** Practice #6 uses `try-hunt-patch-etched`, and Scored #15 uses `hunt-patch-etched` (provisional).

---

## Practice Exercises (Items 1–9)

*Shared rules: `1200 s` budget, `420` writes, `3` attempts, restartable, always `0` points.*

| # | UI Status | UI Title | Briefing Title | Kind | Tolerance | Key Details |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | In progress (3 left · 8 tries) | Practice (0 points) · Loose particle | Briefing · Practice (0 points) · Loose particle | `locate` | `2 µm` | Large loose particle center `(x, y)` |
| 2 | Ready | Practice (0 points) · Particle diameter | Briefing · Practice (0 points) · Particle diameter | `measure` | `4 %` | Diameter of large loose particle [m] |
| 3 | Ready | Practice (0 points) · Cracked pad | Briefing · Practice (0 points) · Cracked pad | `locate` | `1.5 µm` | Narrow crack in MEMS gold pad |
| 4 | Ready | Practice (0 points) · Open track | Briefing · Practice (0 points) · Open track | `locate` | `0.6 µm` | Complete wire break on M4 layer |
| 5 | Ready | Practice (0 points) · Short circuit | Briefing · Practice (0 points) · Short circuit | `locate` | `0.6 µm` | Metal particle bridging M3 wires |
| 6 | Ready | Practice (0 points) · Missing pillars | Briefing · Practice (0 points) · Missing pillars | `locate` | `3 µm` | Metalens square (no film/pillars) |
| 7 | Ready | Practice (0 points) · Unetched film | Briefing · Practice (0 points) · Unetched film | `measure` | `3 %` | Side length of flat unetched square [m] |
| 8 | Ready | Practice (0 points) · Electrode gap | Briefing · Practice (0 points) · Electrode gap | `locate` | `0.45 µm` | Sub-1 µm particle in MEMS comb fingers |
| 9 | Ready | Practice (0 points) · Pillar taper | Briefing · Practice (0 points) · Pillar taper | `measure` | `10 %` | Sidewall angle [rad]; `coat` locked |

---

## Scored Challenges (Items 10–18)

*Shared rules: `600 s` budget, `150` writes (incl. answer), `1` attempt, **no restart**, base score `1000` (`t_ref = 900 s`, alarm penalty `50`, attempt penalty `100`).*

| # | Twin Practice # | UI Status | UI Title | Briefing Title | Kind | Tolerance |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 10 | #1 | Ready | SEM Defect Hunt · Loose particle | Briefing · SEM Defect Hunt · Loose particle | `locate` | `2 µm` |
| 11 | #2 | Ready | SEM Defect Hunt · Particle diameter | Briefing · SEM Defect Hunt · Particle diameter | `measure` | `4 %` |
| 12 | #3 | Ready | SEM Defect Hunt · Cracked pad | Briefing · SEM Defect Hunt · Cracked pad | `locate` | `1.5 µm` |
| 13 | #4 | Ready | SEM Defect Hunt · Open track | Briefing · SEM Defect Hunt · Open track | `locate` | `0.6 µm` |
| 14 | #5 | Ready | SEM Defect Hunt · Short circuit | Briefing · SEM Defect Hunt · Short circuit | `locate` | `0.6 µm` |
| 15 | #6 | Ready | SEM Defect Hunt · Missing pillars | Briefing · SEM Defect Hunt · Missing pillars | `locate` | `3 µm` |
| 16 | #7 | Ready | SEM Defect Hunt · Unetched film | Briefing · SEM Defect Hunt · Unetched film | `measure` | `3 %` |
| 17 | #8 | Ready | SEM Defect Hunt · Electrode gap | Briefing · SEM Defect Hunt · Electrode gap | `locate` | `0.45 µm` |
| 18 | #9 | Ready | SEM Defect Hunt · Pillar taper | Briefing · SEM Defect Hunt · Pillar taper | `measure` | `10 %` (extra lock: `coat`) |
