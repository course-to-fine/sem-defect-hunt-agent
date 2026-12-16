# Agent notes

Human setup: [`README.md`](README.md). Campaign: [`docs/campaigns/virtual-sem.md`](docs/campaigns/virtual-sem.md). Challenge briefings: [`docs/campaigns/challenges/`](docs/campaigns/challenges/). Milestones (clock): [`docs/campaigns/milestones.md`](docs/campaigns/milestones.md). MLM3 timeline/deliverables: [`docs/campaigns/mlm3-hackathon.md`](docs/campaigns/mlm3-hackathon.md).

Do not add always-on `.cursor/rules`; use project skills under [`.cursor/skills/`](.cursor/skills/).

This repository is **sem-defect-hunt-agent**: Bracara Virtual SEM Defect Hunt (3.2) agent + research SoT. Focus: science, ML/data practice, agentic engineering. Awards / prize research lives in the **robo-microscopy** catalog, not here.

**Tooling split:** Cursor for initial development and research; **Claude Code** for demo/UX polish — see [`CLAUDE.md`](CLAUDE.md).

## Product

- One agent on the INL / Bracara Virtual SEM via `semtwin`.
- Practice challenges until freeze; **scored challenges are one-shot** per task per operator.
- MLM3 Dec 17: video + summary + public code (official scrape: [`docs/campaigns/mlm3-hackathon.md`](docs/campaigns/mlm3-hackathon.md); checklist: [`docs/submission.md`](docs/submission.md)).

## Environment

- One virtualenv: **`uv sync`** from repo root creates `.venv` (Python ≥ 3.10).
- Run with **`uv run`** (e.g. `uv run pytest`, `uv run python -m sem_hunt.practice --dry-run`).
- Live twin: `uv sync --group live` (vendored `semtwin` wheel) + local `SEMTWIN_KEY` in `.env` (never commit).
- Never `sudo` / system / Conda interpreter for this project’s Python.

## Smoke ladder

Offline first (no secrets). CI runs the same offline rung via [`.github/workflows/smoke.yml`](.github/workflows/smoke.yml).

| Layer | Command | When |
| --- | --- | --- |
| Offline smoke | `make smoke` | Before code changes; every PR |
| Contract subset | `make smoke-contracts` | Before each particle-find sandbox improve iter |
| Twin ping (opt-in) | `uv sync --group live` + `uv run python -m sem_hunt.practice --ping` | Operator / Phase 1 recheck |
| Live pytest (opt-in) | `uv run pytest -m live` | When `SEMTWIN_KEY` present |
| Domain GO | adversity campaign + `sem-hunt-sandbox-validate-particle <campaign>` exit `0` | Primary closed loop stop |
| Practice burn | [sem-practice-burn](.cursor/skills/sem-practice-burn/SKILL.md) | After sandbox GO; scarce submits |

Adversity campaigns write `launch.json` at start (`trials`, `grid_half`, `started_utc`, …) so `sem-hunt-operator-status` can ETA without chat-side flags.

## Hard rules

- **No scored `SUBMIT`** until Phase 4 freeze (see milestones). No live practice challenges until Phase 2 (after sandbox validation).
- **Phase 1** = sandbox API validation only — never `Client.start(challenge)` in that phase.
- **No secrets** in git — never commit or force-add `.env`, `.local/` (includes local key notes), invites, team codes, or `mcp-auth.json`. Keep filled values only in a password manager or gitignored local files.
- Do not invent OpenAPI / scoring behavior from papers — confirm on live guide / `schema`.
- After Phase 1: **stop for human review** — do not start Phase 2 (live practice challenges) unless milestones say so.

## Source of truth

| Layer | Path | Owns | Must not own |
| --- | --- | --- | --- |
| Agent map / env | [`AGENTS.md`](AGENTS.md) | This table, hard rules | Contest physics essays |
| Human setup | [`README.md`](README.md) | Install, CLI | Literature ledger |
| Campaign brief | [`docs/campaigns/virtual-sem.md`](docs/campaigns/virtual-sem.md) | Thesis, links | Action traces |
| Challenge briefings | [`docs/campaigns/challenges/`](docs/campaigns/challenges/) | Per-task practice briefings; scored twins frozen; attempt ledger | Twin OpenAPI invention; secrets |
| Milestones / clock | [`docs/campaigns/milestones.md`](docs/campaigns/milestones.md) | Phases, checkboxes | Agent algorithms |
| Lab notes | [`docs/campaigns/lab-notes.md`](docs/campaigns/lab-notes.md) | Experiment log (question, setup, qualitative result, trace path) | Budgets; claim tags; instrument physics |
| MLM3 hub scrape | [`docs/campaigns/mlm3-hackathon.md`](docs/campaigns/mlm3-hackathon.md) | Official timeline + deliverable wording | Twin OpenAPI; prize rubrics; operator checklist ticks |
| Award pointer | [`docs/campaigns/award-rubrics.md`](docs/campaigns/award-rubrics.md) | One-line catalog/URL pointer | Rubric body; pursuit tables |
| Phase review logs | [`docs/campaigns/phase0b-dry-run-review.md`](docs/campaigns/phase0b-dry-run-review.md), [`phase1-sandbox-review.md`](docs/campaigns/phase1-sandbox-review.md) | Ops gate records | Contest physics; OpenAPI invention |
| Sandbox adversity | [`docs/campaigns/sandbox-adversity.md`](docs/campaigns/sandbox-adversity.md) | Randomized challenge-like starts; propose-only locate rehearsal | Challenge start/submit; twin grading |
| Claude Code handoff | [`CLAUDE.md`](CLAUDE.md) | Demo reliability, UX, Valency narrative polish (imports AGENTS) | Prize-pursuit framing; Cursor research ownership; duplicated hard rules |
| Playing field | [`docs/research/playing-field.md`](docs/research/playing-field.md) | Contest rules, task table, budgets; **modes glossary** (sandbox / practice challenge / scored challenge) | Full OpenAPI; novelty claims |
| Glossary | [`docs/glossary.md`](docs/glossary.md) | Term index and disambiguation | Contest rules; OpenAPI; instrument physics; survey procedures |
| Twin API | [`docs/research/twin-api.md`](docs/research/twin-api.md) | Official HTTP/WS digest (`/docs`) | Contest task table; novelty |
| Instrument usage | [`docs/research/instrument-usage-guide.md`](docs/research/instrument-usage-guide.md) | Operator usage; **coordinate systems** (image / stage / HFW) | Contest task table; OpenAPI invention |
| Instrument | [`docs/research/virtual-sem-instrument.md`](docs/research/virtual-sem-instrument.md) | Is/is-not, authors | Method AF papers |
| Operator controls | [`docs/research/sem-operator-controls.md`](docs/research/sem-operator-controls.md) | Thermo lean → twin knobs; contest ladder | Thermo product = API claim; OpenAPI invention |
| Valency spine | [`docs/research/valency-literature.md`](docs/research/valency-literature.md) | Claim tags / keepers | Bracara scoreboard |
| Keepers bib | [`docs/research/keepers.bib`](docs/research/keepers.bib) | Curated bibliography companion to Valency spine | Raw Valency dumps |
| Valency raw dumps | [`docs/research/_valency_raw/`](docs/research/_valency_raw/) | Optional MCP evidence dumps; prefer `*_summary.md` | Tracked claim tags (spine owns those) |
| Decision Cards | [`docs/research/decision-cards/`](docs/research/decision-cards/) | Pipeline choice honesty (bias, hard numbers, stated rule) | Twin OpenAPI invention; secrets |
| Submission honesty | [`docs/research/submission-claims.md`](docs/research/submission-claims.md) | Will/won’t claim | Code |
| MLM3 checklist | [`docs/submission.md`](docs/submission.md) | Operator upload / Bracara checklist | Official scrape wording (mlm3-hackathon); Twin OpenAPI |
| MLM3 templates | [`templates/`](templates/) | Draft video script + summary | Scored results; secrets |
| Code | [`src/sem_hunt/`](src/sem_hunt/) | Agent, backends, CLI | Secrets |
| Vendored twin | [`vendor/`](vendor/) | `semtwin` wheel + NOTICE/LICENSE | Secrets; contest rules |
| Valency bridge | [`scripts/valency_mcp_bridge.py`](scripts/valency_mcp_bridge.py) | Local Valency MCP helper for skill | Campaign claims ledger |
| Traces | [`traces/`](traces/) (gitignored) | JSONL action logs | — |
| Local scrapes | [`.local/`](.local/) (gitignored) | Raw UI/API evidence | Tracked digests; never commit |

### Skills

| Skill | Owns |
| --- | --- |
| [valency-campaign-research](.cursor/skills/valency-campaign-research/SKILL.md) | Literature audit via Valency; defers to Gaia valency-handbook-research protocol |
| [anthropic-vision-defect](.cursor/skills/anthropic-vision-defect/SKILL.md) | Prepared SEM → Anthropic defect ID (median stack; ETD+BSE; model list / token usage); hunt wiring for staged-vision and VisionHunt; never starts a challenge |
| [sem-vision-prompt](.cursor/skills/sem-vision-prompt/SKILL.md) | Versioned locate prompt contract + task cues; shared by staged-vision and VisionHunt; pixel axes SoT |
| [sem-campaign-report](.cursor/skills/sem-campaign-report/SKILL.md) | Markdown campaign reports (survey + adversity + phase1 sandbox); replaces review.html |
| [sem-practice-burn](.cursor/skills/sem-practice-burn/SKILL.md) | Live `try-hunt-*` resume/restart, deep governor, sharp gate / ledger; `--engine vision` is frame-by-frame Claude; never scored `hunt-*` |
| [sem-particle-find-sandbox](.cursor/skills/sem-particle-find-sandbox/SKILL.md) | Agentic improve-until-pass for particle-find sandbox (machine GO/NO-GO; no human PNG veto gate); never challenge start / scored `hunt-*` |
| [sem-challenge-status](.cursor/skills/sem-challenge-status/SKILL.md) | Read-only leaderboard + challenge list + `scores/me` for every `try-hunt-*` / `hunt-*`; never starts a run |
| [sem-operator-status](.cursor/skills/sem-operator-status/SKILL.md) | Live phase, progress, ETA, and result lines for sandbox and practice runs; read-only, never starts a run |
