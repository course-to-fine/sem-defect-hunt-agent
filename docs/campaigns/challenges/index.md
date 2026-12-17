# Defect Hunt challenges — practice-first index

Scraped SoT from the Bracara competition UI (2026-12-14). Raw dumps stay gitignored under `.local/` (`raw_challenges.md`, `raw_tutorial.md`, `raw_leaderboard.md`). This tree is the tracked briefing SoT.

**Campaign thesis:** [virtual-sem.md](../virtual-sem.md). **Clock:** [milestones.md](../milestones.md). **Onboarding:** [HANDOFF.md](../../../HANDOFF.md). **Rules / budgets:** [playing-field.md](../../research/playing-field.md). **Competition flow:** [tutorial-competition-server.md](tutorial-competition-server.md). **Operate the SEM (SOP):** [tutorial-operate-sem.md](tutorial-operate-sem.md) (sim starts ready to image; steps 1–3 optional). **Leaderboard tour:** [tutorial-leaderboard.md](tutorial-leaderboard.md). **Live burns:** [attempt-ledger.md](attempt-ledger.md).

Digest of the same 18 briefings: [challenge_master_list.md](challenge_master_list.md) (nine pairs, tolerances, UI status), [challenge_briefing.md](challenge_briefing.md) (Groups A–D, easiest to hardest), [challenge_details.md](challenge_details.md) (full briefing text). Per-task files below remain the tracked briefing for each wire id.

## Gates

| Lane | Status | Rule |
| --- | --- | --- |
| Practice challenge (`try-hunt-*`) | open after Phase 1 — use sparingly | 0 points; 3 answers per run; restart OK for a new sample |
| Scored challenge (`hunt-*`) | **FROZEN until Phase 4** | 1 attempt; no restart; do not `Start` |
| Sandbox | Phase 1 validate; anytime for free instrument | No challenge, no score — not a practice run |

Wire IDs **confirmed** 2026-12-14 via keyed `GET /v1/challenges` (practice `try-hunt-*`, scored `hunt-*`; all `available`; `timing: wall`).

```mermaid
flowchart TD
  raw[".local scrapes"]
  docs["challenges/*.md"]
  dry["FakeSEM dry-run"]
  validate["Phase1_sandbox_validate"]
  practice["Live try-hunt-*"]
  scored["Live hunt-*"]
  raw --> docs
  docs --> dry
  dry --> validate
  validate -->|"Phase2_confident"| practice
  practice -->|"Phase 4 only"| scored
  scored -.->|"FROZEN"| block[Refuse_until_freeze]
```

**Notes**

- Phase 1: prove key + instrument control via sandbox (`sem_hunt.validate`) — not a practice run or submit.
- Prefer dry-run and sandbox validate before any live practice-challenge submit.
- Log every live practice burn (one run per ledger row) in [attempt-ledger.md](attempt-ledger.md).
- Modes glossary: [playing-field.md](../../research/playing-field.md#modes-and-budgets-glossary).
- Do not invent OpenAPI behavior from these briefings — confirm on live guide / `schema`.

## Track map (18 live IDs → 9 pairs)

Live budgets: practice **1200** s / **420** actions / **3** attempts; scored **600** s / **150** / **1**. Do **not** `Start` scored rows until Phase 4.

| UI # | Lane | Title | Kind | Wire ID | Specimen | Briefing |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Practice | Loose particle | locate | `try-hunt-particle-find` | `varies` | [try-hunt-particle-find.md](try-hunt-particle-find.md) |
| 2 | Practice | Particle diameter | measure | `try-hunt-particle-size` | `varies` | [try-hunt-particle-size.md](try-hunt-particle-size.md) |
| 3 | Practice | Cracked pad | locate | `try-hunt-pad-crack` | `soimems` | [try-hunt-pad-crack.md](try-hunt-pad-crack.md) |
| 4 | Practice | Open track | locate | `try-hunt-track-crack` | `asic` | [try-hunt-track-crack.md](try-hunt-track-crack.md) |
| 5 | Practice | Short circuit | locate | `try-hunt-track-short` | `asic` | [try-hunt-track-short.md](try-hunt-track-short.md) |
| 6 | Practice | Missing pillars | locate | `try-hunt-patch-etched` | `metalens` | [try-hunt-patch-etched.md](try-hunt-patch-etched.md) |
| 7 | Practice | Unetched film | measure | `try-hunt-patch-unetched` | `metalens` | [try-hunt-patch-unetched.md](try-hunt-patch-unetched.md) |
| 8 | Practice | Electrode gap | locate | `try-hunt-gap-particle` | `soimems` | [try-hunt-gap-particle.md](try-hunt-gap-particle.md) |
| 9 | Practice | Pillar taper | measure | `try-hunt-cone-angle` | `metalens` | [try-hunt-cone-angle.md](try-hunt-cone-angle.md) |
| 10 | Scored | Loose particle | locate | `hunt-particle-find` | `varies` | twin in practice file (**FROZEN**) |
| 11 | Scored | Particle diameter | measure | `hunt-particle-size` | `varies` | **FROZEN** |
| 12 | Scored | Cracked pad | locate | `hunt-pad-crack` | `soimems` | **FROZEN** |
| 13 | Scored | Open track | locate | `hunt-track-crack` | `asic` | **FROZEN** |
| 14 | Scored | Short circuit | locate | `hunt-track-short` | `asic` | **FROZEN** |
| 15 | Scored | Missing pillars | locate | `hunt-patch-etched` | `metalens` | **FROZEN** |
| 16 | Scored | Unetched film | measure | `hunt-patch-unetched` | `metalens` | **FROZEN** |
| 17 | Scored | Electrode gap | locate | `hunt-gap-particle` | `soimems` | **FROZEN** |
| 18 | Scored | Pillar taper | measure | `hunt-cone-angle` | `metalens` | **FROZEN** |

First E2E practice target: **`try-hunt-particle-find`**.

## Shared start conditions

All briefings share: stage off-centre, tilted, rotated; column misaligned; image out of focus; dust and other defects present; automatic corrections off.

## Shared locked controls

All 18 challenges lock:

`autoBrightness`, `autoCB`, `autoContrast`, `autoFocus`, `autoLens`, `autoSource`, `autoStig`, `autoStigCentre`, `clearHistory`, `load`, `misalign`, `seed`, `specimen`, `unload`

**Pillar taper** (practice + scored) also locks **`coat`**.

## Source

| Item | Value |
| --- | --- |
| Scrape date | 2026-12-14 |
| Hub | https://virtual-sem-hackathon.bracara-photonics.com/ |
| Raw (gitignored) | `.local/raw_challenges.md`, `.local/raw_tutorial.md` (keyed viewer), `.local/raw_viewer_remote.md` (Operate SOP), `.local/raw_guide.md`, `.local/openapi.json`, `.local/scrape-2026-12-14/` |
