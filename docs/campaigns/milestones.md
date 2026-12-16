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
| **2** `try-hunt-particle-find` live practice | First live practice-challenge burn | **current** — try 7 open; 3 attempts left; a12 mid_miss (vision_retry) |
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
- [ ] Live Bracara practice challenge on **`try-hunt-particle-find`** (log [attempt-ledger.md](challenges/attempt-ledger.md)) — sandbox validate **GO** (seed110); a9–a12 no submit; a12 `mid_miss` after singleton slew despite `vision_retry`; try 7 session `8tVFDB…` **open**, **3 attempts left** — locate still unsolved. **Handoff (other server):** next lever = coarse ranking — see [phase2-particle-find-sandbox-validation.md](phase2-particle-find-sandbox-validation.md) § Handoff
- [x] Trace under `traces/` (`phase2-live-particle-find*.jsonl`, incl. `…-a3`…`…-a12`)

## Phase 3 — gated (generalize practice challenges)

- [ ] Human OK after Phase 2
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
