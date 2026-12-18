# SEM Defect Hunt Agent

> **Archived: this is our first-48-hours agent, Dec 14–17, 2026.** It built the research, instrument interface and test harness for the Universal SEM Defect Hunt, but none of its practice runs was graded correct. It was replaced by [sem-defect-hunt-claude](https://github.com/course-to-fine/sem-defect-hunt-claude), which ported its transport, geometry and fake-SEM layers and took the campaign through practice to its scored attempts. The status notes below are as they stood on Dec 17 and are not current. Project writeup: [course-to-fine.github.io/writeup.html](https://course-to-fine.github.io/writeup.html).

Agent for [3.2 Universal SEM Defect Hunt](https://virtual-sem-hackathon.bracara-photonics.com/guide?competition=sem-defect-hunt) on the INL / Bracara Virtual SEM.

Practice challenges until freeze; scored challenges are **one-shot** per task per operator. Do not burn the leaderboard early. Phase/status SoT: [docs/campaigns/milestones.md](docs/campaigns/milestones.md). Modes glossary: [playing-field.md](docs/research/playing-field.md#modes-and-budgets-glossary).

Grok Build and Claude Code share project skills (canonical [`.cursor/skills/`](.cursor/skills/), Claude Code mirror [`.claude/skills/`](.claude/skills/)). Long runs post a status line and write `report.md` by default; humans read those artifacts. Assessment: [docs/campaigns/agentic-harness-assessment.md](docs/campaigns/agentic-harness-assessment.md).

## Research SoT (read before more agent code)

| Doc | Role |
| --- | --- |
| [HANDOFF.md](HANDOFF.md) | Team and agent onboarding: status, instrument connect/retry, campaign modes |
| [AGENTS.md](AGENTS.md) | Agent map, hard rules, env, full SoT table |
| [docs/campaigns/virtual-sem.md](docs/campaigns/virtual-sem.md) | Campaign brief, links |
| [docs/campaigns/milestones.md](docs/campaigns/milestones.md) | Clock + phases (status SoT) |
| [docs/campaigns/mlm3-hackathon.md](docs/campaigns/mlm3-hackathon.md) | Official MLM3 timeline + deliverables |
| [docs/campaigns/challenges/index.md](docs/campaigns/challenges/index.md) | Practice briefings index; scored twins frozen |
| [docs/campaigns/lab-notes.md](docs/campaigns/lab-notes.md) | Sandbox experiment log |
| [CLAUDE.md](CLAUDE.md) | Claude Code polish handoff |
| [docs/campaigns/agentic-harness-assessment.md](docs/campaigns/agentic-harness-assessment.md) | Harness + campaign assessment (status and reports by default) |
| [docs/research/virtual-sem-instrument.md](docs/research/virtual-sem-instrument.md) | Twin is / is not |
| [docs/research/instrument-usage-guide.md](docs/research/instrument-usage-guide.md) | Usage + coordinate systems (image / stage / HFW) |
| [docs/glossary.md](docs/glossary.md) | Term index (names, modes, instrument, survey) |
| [docs/research/playing-field.md](docs/research/playing-field.md) | Contest rules, budgets, tasks |
| [docs/research/twin-api.md](docs/research/twin-api.md) | Official twin HTTP/WS digest |
| [docs/research/sem-operator-controls.md](docs/research/sem-operator-controls.md) | Operator knobs → twin controls |
| [docs/research/decision-cards/](docs/research/decision-cards/) | Pipeline choice honesty |
| [docs/research/valency-literature.md](docs/research/valency-literature.md) | Method claim ledger |
| [docs/research/submission-claims.md](docs/research/submission-claims.md) | MLM3 honesty |
| [docs/submission.md](docs/submission.md) | Operator deliverables checklist |

## Setup (`uv`)

Requires [uv](https://docs.astral.sh/uv/) and Python ≥ 3.10. Package name `sem-hunt`; import `sem_hunt`.

```bash
uv sync --group dev
make smoke          # offline pytest + practice dry-run + adversity dry-run (no secrets)
make smoke-contracts  # staged / filter / prompt subset before sandbox improve iters
# default engine is staged-vision (mock vision offline). Frame-by-frame Claude
# locate (dry-run mock, live Messages API):
# uv run python -m sem_hunt.practice --dry-run --engine vision --task try-hunt-particle-find
# console scripts also: sem-hunt-practice, sem-hunt-validate, sem-hunt-survey,
#   sem-hunt-survey-review, sem-hunt-report, sem-hunt-survey-hires,
#   sem-hunt-survey-detect, sem-hunt-survey-mosaic-presets,
#   sem-hunt-survey-campaign, sem-hunt-sandbox-adversity,
#   sem-hunt-sandbox-validate-particle, sem-hunt-vision-detect,
#   sem-hunt-vision-fusion-probe, sem-hunt-challenge-status,
#   sem-hunt-operator-status
# python -m only: sem_hunt.unetched_series, sem_hunt.unetched_practice,
#   sem_hunt.etched_practice, sem_hunt.survey_structured
```

Read-only challenge status (leaderboard row, attempts left, open session). Does not start a run. Needs `uv sync --group live` and `SEMTWIN_KEY`.

```bash
uv run python -m sem_hunt.challenge_status
```

Sandbox adversity rehearsal (challenge-like start; no `Client.start` / submit). Default engine: staged-vision (recover → Claude locate → pixel→stage → propose). Details: [`docs/campaigns/sandbox-adversity.md`](docs/campaigns/sandbox-adversity.md).

```bash
uv run python -m sem_hunt.sandbox_adversity --dry-run --engine staged-vision --trials 1
uv run python -m sem_hunt.sandbox_adversity --estimate-only
```

Sandbox sample survey (no challenge start). Details: [`docs/campaigns/sandbox-survey.md`](docs/campaigns/sandbox-survey.md). Prefer [BSE](docs/glossary.md#bse) mosaics for defect review.

```bash
uv sync --group live
# timed multi-specimen campaign (mems/soimems/asic/metalens × 4 presets; no vision API):
uv run python -m sem_hunt.survey_campaign --out-root traces --seed 1
# open traces/survey-asic-mosaic-bse_15kv/report.md
# single-specimen presets still available:
uv run python -m sem_hunt.survey_mosaic_presets --from-map traces/survey-mems-extent
```

Live twin — Phase 1 sandbox validate is **done** (see milestones). Re-check without starting a challenge:

```bash
uv sync --group dev --group live
# SEMTWIN_KEY in local .env only
uv run python -m sem_hunt.practice --ping
uv run python -m sem_hunt.validate --trace traces/phase1-sandbox-particle-frame.jsonl
# Multi-frame denoise (sandbox only); keep stacks short vs 600 s scored-challenge clock
uv run python -m sem_hunt.validate --frames 8 --combine median \
  --save-frame traces/sandbox-stack.png
uv run pytest -m live
```

Live practice challenge (Phase 2+, after human OK on sandbox review). Default engine: staged-vision (recover → Claude locate → submit; never `autoFocus`):

```bash
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find \
  --trace traces/phase2-live-particle-find.jsonl \
  --out-dir traces/phase2-live-particle-find
```

Vendored wheel: [`vendor/semtwin-0.3.0-py3-none-any.whl`](vendor/) (CECILL-B; see `vendor/NOTICE`).

### Invite + `SEMTWIN_KEY`

1. Request an invite from the organisers, as described in the [participant guide](https://virtual-sem-hackathon.bracara-photonics.com/guide?competition=sem-defect-hunt).
2. Register at [Bracara remote](https://virtual-sem-hackathon.bracara-photonics.com/?remote); save the key **locally only**.
3. Put `SEMTWIN_URL` / `SEMTWIN_KEY` in `.env` (gitignored).

`SEMTWIN_KEY` is operator `murder-bot` (`agent`) on team CoarseToFine. Brent stays the human viewer key in `SEMTWIN_KEY_HUMAN` (local `.env` only). Practice history on Brent stays on Brent. `murder-bot` has its own practice slate and its own one-shot scored attempts. The team score is still the best operator on each challenge.

Never commit `.env`, keys, invite/team codes, or anything under `.local/`. Do not `git add -f` those paths.

## Layout

| Path | Role |
| --- | --- |
| [HANDOFF.md](HANDOFF.md) | Incoming team and agent briefing (status, connect, modes) |
| `src/sem_hunt/practice.py` | Practice-challenge / dry-run / ping CLI |
| `src/sem_hunt/validate.py` | Phase 1 sandbox API validation CLI |
| `src/sem_hunt/staged_hunt.py` | Recover → locate → focus → propose or submit |
| `src/sem_hunt/estimators.py` | Edge fit, span, sidewall, etched-square locate |
| `src/sem_hunt/vision_detect.py` / `vision_prompts.py` | Claude calls, timeouts, versioned prompts |
| `src/sem_hunt/manual_focus.py` | Two-frame cross-gradient focus sweep |
| `src/sem_hunt/budget_governor.py` | Soft / hard practice envelope |
| `src/sem_hunt/sandbox_adversity.py` | Propose-only challenge-like sandbox rehearsal |
| `src/sem_hunt/sandbox_validate_particle.py` | Particle-find machine GO/NO-GO |
| `src/sem_hunt/unetched_series.py` / `unetched_practice.py` | Unetched sandbox series and practice repeat |
| `src/sem_hunt/etched_practice.py` | Etched sandbox gate, then one practice start |
| `src/sem_hunt/survey.py` / `survey_map.py` / `survey_campaign.py` | Sandbox sample survey CLI, map, campaign |
| `src/sem_hunt/survey_structured.py` | Focused, contrasted metalens mosaic |
| `src/sem_hunt/challenge_status.py` | Read-only leaderboard and attempts-left table |
| `src/sem_hunt/operator_status.py` | Live phase, progress, and ETA |
| `src/sem_hunt/report.py` | Markdown campaign reports (`report.md`) for survey / adversity |
| `docs/campaigns/sandbox-survey.md` | Survey campaign brief |
| `src/sem_hunt/tasks.py` | Nine-task table + scored-id helper |
| `src/sem_hunt/budget.py` | Practice 1200/420/3; scored 600/150/1; reserve submit |
| `src/sem_hunt/session.py` | `SemSession` protocol |
| `src/sem_hunt/types.py` | Shared types |
| `src/sem_hunt/trace.py` | JSONL action logging |
| `src/sem_hunt/imaging.py` | Frame stack / denoise helpers |
| `src/sem_hunt/backends/fake.py` | Deterministic Fake SEM |
| `src/sem_hunt/backends/twin.py` | Thin `semtwin` wrapper (timeouts, retry, sandbox + challenge) |
| `src/sem_hunt/focus.py` / `policy.py` | Focus + explore policies |
| `src/sem_hunt/agent.py` | Scripted hunt loop (logs every action) |

## Rules (3.2)

- Practice challenges: `try-hunt-*`; restarts OK; 0 points; 1200 s / 420 actions / 3 attempts.
- Scored challenges: drop `try-`; **one** answer per task; 600 s wall-clock / 150 actions (reserve 1 for submit); ≥15 px centered.
- Max team score 9,000. Full detail: [playing-field.md](docs/research/playing-field.md).
