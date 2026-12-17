# Campaign milestones (clock)

**MLM3 deadline:** Thursday **2026-12-17 23:59 EST** (official agenda).  
**Full MLM3 timeline / deliverables / awards:** [mlm3-hackathon.md](mlm3-hackathon.md).  
**Bracara scored challenges:** one answer per task per operator — **late window only** (Phase 4). Do not burn early.  
**Practice challenges:** live `try-hunt-*` only when confident (Phase 2+); 3 answers per run + restart OK, but treat submits as scarce ([attempt-ledger.md](challenges/attempt-ledger.md)). Scored `hunt-*` **FROZEN** until Phase 4. Modes: [playing-field.md](../research/playing-field.md#modes-and-budgets-glossary).

Status SoT for agents: tick boxes here as phases complete. Campaign thesis/links: [virtual-sem.md](virtual-sem.md). Challenge briefings: [challenges/index.md](challenges/index.md).

## Phase map

| Phase | Goal | Status |
| --- | --- | --- |
| **0** Research / playing field | Instrument + Valency + claims | **done** (2026-12-14) |
| **0b** Dry-run particle-find | FakeSEM E2E + public ping — see [phase0b-dry-run-review.md](phase0b-dry-run-review.md) | **done** (precursor) |
| **1** Live sandbox API validation | Key + sandbox instrument control; no challenge start — see [phase1-sandbox-review.md](phase1-sandbox-review.md) | **done** — HARD STOP / await human OK for Phase 2 |
| — | **Human review pause** | done (Phase 2 go 2026-12-15) |
| **2** `try-hunt-particle-find` live practice | First live practice-challenge burn | **current** — try 8 open; 3 attempts left; a13b weak_consensus (no submit) |
| **3** Generalize practice | More practice challenges (`try-hunt-*`); better focus/policy | gated |
| **4** Freeze + scored challenges | Nine scored challenges (`hunt-*`) | gated (late hours) |
| **5** MLM3 packaging | Video + summary + public code | after demo exists |

```mermaid
flowchart LR
  P0[P0_done]
  P0b[P0b_dry_run]
  P1[P1_sandbox_validate]
  review[Human_review]
  P2[P2_practice_particle]
  P3[P3_generalize]
  P4[P4_score_late]
  P5[P5_MLM3]
  P0 --> P0b --> P1 --> review
  review -.-> P2 --> P3 --> P4 --> P5
```

## Phase 0 — done

- [x] Research tree under `docs/research/`
- [x] Campaign brief + submission claims

## Phase 0b — dry-run precursor (done)

Offline FakeSEM E2E and public `--ping` only. Record: [phase0b-dry-run-review.md](phase0b-dry-run-review.md).

- [x] `uv sync` works; dry-run green
- [x] `--ping` reaches twin (no key)
- [x] Image-based policy submits within practice budget (FakeSEM)
- [x] Trace JSONL under `traces/` (`phase1-dry.jsonl`)

## Phase 1 — live sandbox API validation (done)

Exit: authenticated sandbox session can set / wait / acquire / close; [`phase1-sandbox-review.md`](phase1-sandbox-review.md) written; **stop**. No practice or scored challenge start (`try-hunt-*` / `hunt-*`).

- [x] `SEMTWIN_KEY` in local `.env` (never committed)
- [x] `uv sync --group dev --group live`
- [x] `uv run python -m sem_hunt.practice --ping` / validate ping
- [x] `uv run python -m sem_hunt.validate` (sandbox only; frame + `traces/phase1-sandbox-particle-frame.jsonl`)
- [ ] Live pytest: `uv run pytest -m live` green (optional follow-up)
- [x] [`phase1-sandbox-review.md`](phase1-sandbox-review.md) filled
- [x] **HARD STOP** — no practice/scored challenge start in this phase (await human OK for Phase 2)

## Phase 2 — gated (live practice challenge: particle-find)

- [x] Human OK after Phase 1 sandbox review (2026-12-15; operator go → staged-vision practice path)
- [ ] Live Bracara practice challenge on **`try-hunt-particle-find`** (log [attempt-ledger.md](challenges/attempt-ledger.md)) — sandbox **GO** on `…T122547Z` (`n_positive=2`) after `singleton_min_confidence=0.45`; a13 died `503` during refine focus; a13b **no submit** (`weak_consensus`); try 8 session `5FCiRvX…` **open**, **3 attempts left**, ~186 act / ~553 s — locate still unsolved
- [x] Trace under `traces/` (`phase2-live-particle-find*.jsonl`, incl. `…-a3`…`…-a13b`)

## Phase 3 — gated (generalize practice challenges)

Sandbox before any new practice start. A `try-hunt-*` that has not already been started waits on a propose-only sandbox campaign for that task (right answer shape, `dry_run` false). Close the sandbox before `Client.start`. The open particle-find run is not a new start. Scored `hunt-*` stays frozen until Phase 4.

Feature order, each rung sandboxed on its own specimen before a practice start: unetched side length (`try-hunt-patch-unetched`), etched square centre, particle-find identity (current), particle diameter, pad crack, track short then track crack, gap particle, cone angle. As of 2026-12-17 the etched runner is [`src/sem_hunt/etched_practice.py`](../../src/sem_hunt/etched_practice.py) (sandbox gate, then one practice start; awaiting sandbox GO) and the focused metalens mosaic is [`src/sem_hunt/survey_structured.py`](../../src/sem_hunt/survey_structured.py). Snapshot: [HANDOFF.md](../../HANDOFF.md). The unetched sandbox seed 237297 passed on 2026-12-16 (`traces/adversity-try-hunt-patch-unetched-20261216T200152Z`: 200× / 1069× / 1774×, edge-fit $60.0\,\mu\mathrm{m}$, gate ok). The first practice start the same day refused submit (edges clipped). A `--restart` the same day found the film square (200× / 998× / 1757×) and submitted $59.9\,\mu\mathrm{m}$; the twin rejected it (`value out of tolerance`). An `--operator` resume later the same day stopped on `409: time budget spent`. Status is `budget-time`, score 0, 2 attempts unused, session gone. The 2026-12-17 practice sample (361 actions, `sim_used` 289 s, `time_used` 2266 s) ended the same way on the next write: `budget-time`, attempts 0, session gone. Particle-find practice stays paused. Scored `hunt-patch-unetched` stays closed.

- [ ] Human OK after Phase 2
- [ ] Sandbox pass recorded before each new practice start
- [ ] Additional practice challenges
- [ ] Non-stub focus / policy improvements behind same interfaces

## Phase 4 — gated (late scored challenges)

- [ ] Agent frozen
- [ ] Confirm live guide
- [ ] Open all nine scored challenges (`hunt-*`) carefully (one shot each)

## Phase 5 — MLM3

- [ ] ~2 min video ([templates/video-script.md](../../templates/video-script.md))
- [ ] 1–2 page summary ([templates/summary.md](../../templates/summary.md))
- [ ] Public code URL
- [ ] [docs/submission.md](../submission.md) checklist

## Incoming / TBD

From [mlm3-hackathon.md](mlm3-hackathon.md) (hub/agenda scrape 2026-12-14):

- [x] Official deadline confirmed: Dec 17 **11:59 PM EST**
- [x] Deliverables confirmed: ~2 min video, 1–2 page summary (Google Docs preferred), code URL
- [x] Day map: Dec 15 launch ~10 AM EST; Dec 16 full work; Dec 17 submit
- [ ] Exact MLM3 **upload procedure / form URL** (agenda: “updated soon”)
- [ ] Slack / Valency prize narrative in summary (if pursuing)
- [x] Sandbox + competition-tutorial scrapes digested into [playing-field.md](../research/playing-field.md) (2026-12-14; practice challenges until last day)
- [x] Per-challenge practice-first campaigns under [challenges/](challenges/) (scored twins frozen; attempt ledger ready)
- [x] Confirm wire challenge IDs + `timing` via `GET /v1/challenges` (2026-12-14 keyed scrape: `try-hunt-*` / `hunt-*`, all `timing: wall`, scored `restart: false`; still no start)
- [ ] Any further live-guide rule deltas vs [playing-field.md](../research/playing-field.md)
- [x] Invite email sent (team CoarseToFine); Claude API credits registered; `SEMTWIN_KEY` in local `.env` (Phase 1 sandbox pass)
- [ ] Sandbox sample survey campaign ([sandbox-survey.md](sandbox-survey.md)) — pre–Phase 2 exploration; does not unlock practice
