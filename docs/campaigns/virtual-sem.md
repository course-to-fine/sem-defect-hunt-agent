# Campaign: Virtual SEM — 3.2 Defect Hunt

**Focus: 3.2 Universal SEM Defect Hunt only.** Research and agent code both live in this repo. Never commit `SEMTWIN_KEY` or invite codes.

| Role | Challenge | Status |
| --- | --- | --- |
| **Primary** | 3.2 Defect Hunt (`sem-defect-hunt`) | active |
| Parked (same API) | 3.3 Metrology | not this campaign |

**Research SoT:** [docs/research/](../research/) — instrument, playing field, Valency spine, submission claims.

## Thesis

Win or place on the Bracara **sem-defect-hunt** leaderboard with one agent on the INL Virtual SEM ([semtwin](https://github.com/daguiam/semtwin-hackathon) → [API docs](https://virtual-sem-hackathon.bracara-photonics.com/docs)). MLM3 Dec 17 submission tells that single story (video + summary + this repo’s code).

```mermaid
flowchart LR
  lit[Valency_and_instrument_docs]
  agent[This_repo_agent]
  api[Bracara_API]
  lit -->|"design_choices"| agent
  agent -->|"practice_score"| api
  agent -->|"video_summary_code"| mlm3[MLM3_Dec17]
```

## Links

| Resource | URL |
| --- | --- |
| Twin hub | https://virtual-sem-hackathon.bracara-photonics.com/ |
| Public SEM simulator (edu) | https://virtual-sem.bracara-photonics.com/ |
| API docs | https://virtual-sem-hackathon.bracara-photonics.com/docs |
| Register / remote | https://virtual-sem-hackathon.bracara-photonics.com/?remote |
| 3.2 guide | https://virtual-sem-hackathon.bracara-photonics.com/guide?competition=sem-defect-hunt |
| 3.2 leaderboard | https://virtual-sem-hackathon.bracara-photonics.com/leaderboard?competition=sem-defect-hunt |
| Python client | https://github.com/daguiam/semtwin-hackathon |
| Twin source | https://github.com/daguiam/virtual-instruments-SEM |
| Upstream 3.2 | [KalininGroup …/3.2_…](https://github.com/KalininGroup/2026_ML_for_Microscopy/tree/main/3.%20Active%20Experiment/3.2_Universal%20SEM%20Defect%20Hunt%20Agent) |

Vendored starter wheel: [`vendor/semtwin-0.3.0-py3-none-any.whl`](../../vendor/).

## Access

1. Request an invite from the organisers, as described in the [participant guide](https://virtual-sem-hackathon.bracara-photonics.com/guide?competition=sem-defect-hunt).
2. Register at the Bracara remote link; save the operator key in local `.env` only.
3. Confirm live guide details before any scoring run.

## Competition rules (summary)

Full detail: [playing-field.md](../research/playing-field.md). Per-challenge briefings: [challenges/index.md](challenges/index.md). Source: upstream starter + UI/guide/OpenAPI scrapes + keyed `GET /v1/challenges` (2026-12-14; wire IDs confirmed).

- **Sandbox**: free instrument (`POST /v1/sessions`); no challenge, no score — Phase 1 validate / anytime control.
- **Practice challenges** (`try-hunt-*`): restarts OK; up to three answers per run; **0** points; **1200** s / **420** actions; does not burn a scored attempt — use live practice sparingly ([attempt-ledger.md](challenges/attempt-ledger.md)).
- **Scored challenges**: **one answer per task per operator; no restarts**; **600** s wall-clock / **150** actions (reserve 1 for submit); ≥ **15** px; units m / rad; scored IDs drop `try-`. **FROZEN until Phase 4.**
- **Leaderboard**: player score = sum of run scores; team score = best operator per challenge, then sum (max **9,000** before decay). Tour: [tutorial-leaderboard.md](challenges/tutorial-leaderboard.md).

## Research map

| Doc | Role |
| --- | --- |
| [challenges/index.md](challenges/index.md) | Practice-first challenge briefings (scored twins frozen) |
| [tutorial-competition-server.md](challenges/tutorial-competition-server.md) | Viewer competition-server tutorial digest |
| [tutorial-leaderboard.md](challenges/tutorial-leaderboard.md) | Leaderboard page tour digest |
| [virtual-sem-instrument.md](../research/virtual-sem-instrument.md) | What the twin is / is not; authors; prior art split |
| [playing-field.md](../research/playing-field.md) | Rules, budgets, task table |
| [twin-api.md](../research/twin-api.md) | Official `/docs` HTTP/WS digest |
| [valency-literature.md](../research/valency-literature.md) | Method claim ledger (Valency) |
| [submission-claims.md](../research/submission-claims.md) | MLM3 honesty checklist |
| [keepers.bib](../research/keepers.bib) | BibTeX keepers |

## Two submission tracks

| Track | What | Deadline |
| --- | --- | --- |
| **Bracara** | Sandbox validate → practice → score all nine 3.2 tasks | contest window (Phase 4) |
| **MLM3** | ~2 min video, 1–2 page summary, public code URL | **2026-12-17 23:59 EST** |

Official MLM3 timeline, agenda, and awards scrape: [mlm3-hackathon.md](mlm3-hackathon.md).

## Working cadence

**Clock + phase checkboxes:** [milestones.md](milestones.md) (SoT for progress).  
**MLM3 hub scrape:** [mlm3-hackathon.md](mlm3-hackathon.md) · **Agent map:** [`AGENTS.md`](../../AGENTS.md) · **Checklist:** [submission.md](../submission.md).

Phase 0–1 done. **Phase 2 current:** live `try-hunt-particle-find` (restarted sample; attempts remain — see [attempt-ledger.md](challenges/attempt-ledger.md)). Scoring only in Phase 4 (late hours). Team **CoarseToFine**. Status SoT: [milestones.md](milestones.md).

Sandbox sample survey (borders / die repeats / anomaly map, no challenge start): [sandbox-survey.md](sandbox-survey.md).
