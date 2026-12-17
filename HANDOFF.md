# Team and agent handoff — SEM Defect Hunt

**Date:** 2026-12-17. **Team:** CoarseToFine. **Campaign:** [3.2 Universal SEM Defect Hunt](https://virtual-sem-hackathon.bracara-photonics.com/guide?competition=sem-defect-hunt) on the INL / Bracara Virtual SEM.

This file is the onboarding snapshot for an incoming team and their agents (Grok Build / Cursor and Claude Code). Phase gates stay in [`docs/campaigns/milestones.md`](docs/campaigns/milestones.md). HTTP behavior stays in [`docs/research/twin-api.md`](docs/research/twin-api.md). This page does not override either.

**Read next:** [`AGENTS.md`](AGENTS.md) → this file → [`docs/campaigns/milestones.md`](docs/campaigns/milestones.md) → [`docs/research/playing-field.md`](docs/research/playing-field.md) → [`docs/research/twin-api.md`](docs/research/twin-api.md) → [`docs/research/instrument-usage-guide.md`](docs/research/instrument-usage-guide.md).

## Status snapshot (2026-12-17)

Two clocks. **MLM3** (video, 1–2 page summary, public code URL) is due **2026-12-17 23:59 EST**. **Bracara scored `hunt-*`** stays frozen until Phase 4. Practice score is always 0.

| State | What |
| --- | --- |
| **Done** | Phase 0 research and Valency spine (`DC-001`–`DC-003`). Phase 0b FakeSEM dry-run. Phase 1 live sandbox API validation. Stage-clamp readback fix and two-frame cross-gradient focus (`4/4` sandbox GO on `try-hunt-particle-find`). `try-hunt-patch-unetched` sandbox series and practice repeat runner. Structured survey mosaic tooling. 12 skills under [`.cursor/skills/`](.cursor/skills/), mirrored by symlink from [`.claude/skills/`](.claude/skills/). |
| **In progress** | Phase 2 live `try-hunt-particle-find`: try 8 open, 3 attempts left, no twin `correct`. Phase 3 `try-hunt-patch-unetched`: practice hit `value out of tolerance`, then `budget-time`; retry/fill logic is ready for the next sandbox or practice run. `try-hunt-patch-etched` runner is in [`src/sem_hunt/etched_practice.py`](src/sem_hunt/etched_practice.py) and waits on sandbox GO before a live start. Metalens structured survey is [`src/sem_hunt/survey_structured.py`](src/sem_hunt/survey_structured.py). |
| **Frozen** | All nine scored `hunt-*` challenges are unstarted. MLM3 templates ([`templates/summary.md`](templates/summary.md), [`templates/video-script.md`](templates/video-script.md)) are still outlines. Upload form URL is still TBA on the agenda. |

Live burns: [`docs/campaigns/challenges/attempt-ledger.md`](docs/campaigns/challenges/attempt-ledger.md). Experiment log: [`docs/campaigns/lab-notes.md`](docs/campaigns/lab-notes.md).

## Instrument connection

### Setup and authentication

```bash
uv sync --group dev --group live --group vision
cp .env.example .env
```

`uv sync --group live` installs the vendored wheel [`vendor/semtwin-0.3.0-py3-none-any.whl`](vendor/semtwin-0.3.0-py3-none-any.whl). `--group vision` installs `anthropic`. `load_dotenv()` in [`src/sem_hunt/backends/twin.py`](src/sem_hunt/backends/twin.py) reads `.env` and does not override variables already set in the environment.

| Variable | Role |
| --- | --- |
| `SEMTWIN_URL` | Twin base URL. Default `https://virtual-sem-hackathon.bracara-photonics.com`. |
| `SEMTWIN_KEY` | Agent operator key (`murder-bot` on team CoarseToFine). Header `X-API-Key`. |
| `SEMTWIN_KEY_HUMAN` | Optional browser viewer key. Practice history on that key stays on that key. |
| `ANTHROPIC_API_KEY` | Claude locate / measure calls. Fallback file: `.local/keys.md` (gitignored). |

`.env`, `.local/`, `traces/`, invite codes, and team codes stay out of git. See [`.gitignore`](.gitignore) and [`.env.example`](.env.example).

Connectivity checks:

```bash
# Unauthenticated GET /v1/info
uv run python -m sem_hunt.practice --ping

# Authenticated GET /v1/me, /v1/challenges, /v1/scores/me, /v1/leaderboard
# Prints a text table. Does not start a run.
uv run python -m sem_hunt.challenge_status
```

All live sessions go through `make_client()` / `SemTwinSession` in [`src/sem_hunt/backends/twin.py`](src/sem_hunt/backends/twin.py). The shared control surface is the `SemSession` protocol in [`src/sem_hunt/session.py`](src/sem_hunt/session.py) (FakeSEM and the twin implement the same methods).

### Network connect, retry, timeout, and liveness

Verified by [`tests/test_net.py`](tests/test_net.py).

**Twin timeouts.** `apply_client_timeout()` replaces `semtwin`'s single 120 s budget with a split `httpx` timeout: connect 10 s, read 90 s, write 30 s, pool 10 s. Connect fails fast. The 90 s read covers the twin's 45 s engine-page wait plus margin, so a black-holed socket does not sit on the client default. Calls that take 20 s or more (`SLOW_CALL_S`) print a flushed timing line on stderr. Hunt loops use HTTP (`POST .../wait` then `GET .../image`). They do not use the vendored WebSocket `stream()`.

**API refusals.** `with_retry()` / `retry_delay_s()` allow 6 attempts. Backoff is `2 * 2^attempt` seconds, capped at 30 s, and honors `Retry-After` when the exception carries one. Branch on `exc.code`, not on HTTP status and not on the message text.

| `code` | HTTP | What the client does |
| --- | --- | --- |
| `busy`, `capacity`, `rate_limited` | 503 / 429 | Sleep and retry. The write was not applied. |
| `session_limit` | 429 | Propagate at once. Stderr tells the operator to close the leftover sandbox. Sleeping does not free the slot. |
| bare 429 / 503 with no `code` | 429 / 503 | Propagate. |
| `instrument_refused`, `unknown_control`, `unknown_action`, `bad_answer` | 422 | Propagate. |
| `budget_spent`, `run_over`, `not_a_run`, `challenge_done` | 409 | Propagate. Stop writes. |
| `session_not_found` | 404 | Propagate. |
| `unauthorized` | 401 | Propagate. |

**Transport drops (action-safe split).** `transport_retry_delay_s()` classifies the exception by class name so this module does not import `httpx` at import time.

- Never sent (`ConnectError`, `ConnectTimeout`, `PoolTimeout`, `ConnectionRefusedError`, `ConnectionAbortedError`): retry reads and writes. The call never reached the twin.
- Maybe sent (`ReadTimeout`, `ReadError`, `WriteTimeout`, `WriteError`, `RemoteProtocolError`, `LocalProtocolError`, `ProtocolError`, `NetworkError`, `CloseError`, `TimeoutError`, `ConnectionResetError`, `BrokenPipeError`): retry only idempotent reads (`GET`, `HEAD`, `OPTIONS`, including `GET .../image`). A write (`POST .../controls`, `.../actions`, `.../wait`, `.../submit`) propagates at once so a stalled write cannot spend the action twice.

**Vision client.** `make_anthropic_client()` / `call_anthropic_messages()` in [`src/sem_hunt/vision_detect.py`](src/sem_hunt/vision_detect.py) replace the SDK's 10-minute read timeout with connect 10 s, read 120 s, write 30 s, pool 10 s, and `VISION_MAX_RETRIES = 2`. Stderr logs start, elapsed time, and status. Error bodies and keys stay off the log. Key order: explicit argument, then `ANTHROPIC_API_KEY`, then `.env`, then `.local/keys.md`.

**Liveness.** `configure_stdio_line_buffering()` in [`src/sem_hunt/trace.py`](src/sem_hunt/trace.py) plus `flush=True` keeps a redirected operator log from sitting in a block buffer. `SemTwinSession.attach_trace()` writes an `acquire` event with `phase=start` before the socket blocks and `phase=done` with `elapsed_s` when the frame returns, so the JSONL mtime moves for [`src/sem_hunt/operator_status.py`](src/sem_hunt/operator_status.py). Unattended series in [`src/sem_hunt/unetched_series.py`](src/sem_hunt/unetched_series.py) kill a quiet child after `IDLE_S = 150` s, which is longer than the 90 s twin read timeout and shorter than the 1200 s wall cap. `TraceLogger` truncates its file on open: a resume needs a new `--trace` path.

### Control surface and coordinates

Coordinate SoT: [`docs/research/instrument-usage-guide.md`](docs/research/instrument-usage-guide.md). Knob map: [`docs/research/sem-operator-controls.md`](docs/research/sem-operator-controls.md).

| Call | Budget | What it does |
| --- | --- | --- |
| `schema()` | 0 | `GET .../schema`. Ranges and which controls and actions this session can see. Locked `auto*` names are absent and return `422 unknown_action`. |
| `get_controls()` / `twin_state()` | 0 | Current SI controls, and server `state.run` counters: `wall_used` / `time_used`, `sim_used`, `actions_used`, `attempts_used`. Prefer these over local counters when resuming. |
| `set(**controls)` | 1 action | One write even when many keys are batched. The twin clamps out-of-range values with no error. `stageX` / `stageY` clamp at ±0.6 mm. Read the returned `applied` (`last_applied`) and the readout object `stage: {x, y}`. |
| `act(name)` | 1 action | A panel action such as `beamShiftReset`. Leave locked `auto*` alone on a challenge. |
| `wait(seconds)` / `acquire()` | 0 actions | Advance the simulated clock, or grab `(uint16 H×W, readouts)`. Readouts include `hfw`, `pixel`, `frameTime`. Acquire mirrors readback stage into `stageX` / `stageY`. |
| `submit(**answer)` | 1 action + 1 attempt | Locate `(x, y)` in metres, or measure `value` in SI (m or rad). Raises on a sandbox session. |
| `close()` | — | Sandbox: `DELETE /v1/sessions/{sid}`. Challenge: skip `DELETE` (the twin returns 409) so the run stays resumable. |

**Slots.** One sandbox and two open sessions per operator. A leaked sandbox returns `429 session_limit`. `close_orphan_sandboxes()` in [`src/sem_hunt/unetched_series.py`](src/sem_hunt/unetched_series.py) closes leftovers. Close the sandbox before `Client.start`.

**Geometry.** Untilt first: `tilt = rot = srot = 0` and `focus = wd` via [`src/sem_hunt/recovery.py`](src/sem_hunt/recovery.py). Pixel-to-stage is refused while the column is tilted. Default frame is 1024×768, origin top-left, centre `(512, 384)`.

```text
hfw = 0.127 / mag
pixel = hfw / W
ΔstageX = -(u - u_c) * pixel
ΔstageY = -(v - v_c) * pixel
```

### How to open each campaign mode

```mermaid
flowchart TB
  env[".env SEMTWIN_KEY"]
  client["make_client timeouts and retry"]
  sandbox["open_sandbox POST /v1/sessions"]
  practice["open_challenge try-hunt start or restart"]
  scored["open_challenge hunt restart false"]
  env --> client
  client --> sandbox
  client --> practice
  client --> scored
  sandbox -->|"close sandbox first"| practice
  practice -->|"Phase 4 human OK"| scored
```

**Sandbox.** Free instrument. No score. No challenge locks. `SemTwinSession.open_sandbox(specimen=..., seed=...)` is `POST /v1/sessions`.

```bash
uv run python -m sem_hunt.validate
uv run python -m sem_hunt.sandbox_adversity \
  --task try-hunt-particle-find --engine staged-vision --trials 1 --master-seed 1
uv run python -m sem_hunt.sandbox_validate_particle --help
uv run python -m sem_hunt.unetched_series --dry-run --once
uv run python -m sem_hunt.etched_practice --sandbox
uv run python -m sem_hunt.survey_structured --out traces/survey-metalens-structured
uv run python -m sem_hunt.survey_campaign --out-root traces --seed 1
```

`--dry-run` uses FakeSEM and needs no key. Live sandbox needs `SEMTWIN_KEY` and, for Claude locate, `ANTHROPIC_API_KEY`.

**Practice.** `try-hunt-*`. 0 points. 1200 s wall, 420 actions, 3 attempts. Restart opens a new sample. `SemTwinSession.open_challenge(task_id, restart=...)` is `POST /v1/challenges/{id}/start`, and `restart=True` posts `.../restart` first. `sandbox_gate.practice_start_block()` refuses a task that has not already passed a propose-only sandbox campaign.

```bash
# Resume the open sample. New trace path (the logger truncates on open).
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find \
  --profile deep \
  --trace traces/phase2-live-particle-find-NEXT.jsonl \
  --out-dir traces/phase2-live-particle-find-NEXT

# New sample. Human choice: restart discards the attempts left on the open try.
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find --restart ...

# Interactive gates. Submit stays off. Refuses --restart.
uv run python -m sem_hunt.practice --live --operator --task try-hunt-particle-find ...

uv run python -m sem_hunt.unetched_practice --live
uv run python -m sem_hunt.etched_practice --practice --live
```

Log every live burn in [`docs/campaigns/challenges/attempt-ledger.md`](docs/campaigns/challenges/attempt-ledger.md) and write `report.md` before calling the run done. Skills: [sem-practice-burn](.cursor/skills/sem-practice-burn/SKILL.md), [sem-try-hunt-campaign](.cursor/skills/sem-try-hunt-campaign/SKILL.md).

**Scored (Phase 4, frozen).** `hunt-*`. One shot: 600 s wall, 150 actions, 1 attempt, no restart. Wire ids drop the `try-` prefix via `scored_id()` in [`src/sem_hunt/tasks.py`](src/sem_hunt/tasks.py). Constants live in `SCORED_BUDGET` in [`src/sem_hunt/budget.py`](src/sem_hunt/budget.py). `agent_action_cap` reserves 1 action for submit, so the agent has 149 steps.

**Code boundary today.** [`src/sem_hunt/practice.py`](src/sem_hunt/practice.py) returns 1 when `--live` is given a task id that does not start with `try-`. There is no scored CLI. After the agent is frozen and a human opens Phase 4:

1. Re-read the live guide and `GET /v1/challenges`.
2. Add a separate entrypoint (for example `sem_hunt.score`) that calls `SemTwinSession.open_challenge(scored_id(task), restart=False)` under `SCORED_BUDGET`.
3. Close any open sandbox first.
4. Keep the scored run attached only while it is acting. Wall time counts while the instrument page stays open. Plan, then act.

## Hard rules

- Scored `hunt-*` stays closed until Phase 4. `sem_hunt.practice --live` accepts only `try-hunt-*`.
- A human decides resume, `--restart`, and a scarce practice submit. Restart throws away the attempts left on the current sample.
- `.env`, `.local/`, `traces/`, API keys, and invite codes stay untracked.
- Stage commands outside ±0.6 mm come back clamped. Convert pixels from the readback `stage: {x, y}`, not from the commanded value.
- On Defect Hunt the budget clock is `wall_used` / `time_used`. A write at or past 1200 s returns `409` (`budget_spent` / `time budget spent`). `sim_used` is instrument time and does not authorize that write.
- Focus on a single fast frame measures shot noise. The sweep scores the gradient product of two frames and moves only on a clear gain.
- Challenge locks: `autoBrightness`, `autoCB`, `autoContrast`, `autoFocus`, `autoLens`, `autoSource`, `autoStig`, `autoStigCentre`, `clearHistory`, `load`, `misalign`, `seed`, `specimen`, `unload`. Pillar taper (`try-hunt-cone-angle` / `hunt-cone-angle`) also locks `coat`.
- `busy`, `capacity`, and `rate_limited` retry. `session_limit` means close the other session.

Claims we will and will not make: [`docs/research/submission-claims.md`](docs/research/submission-claims.md).

## What to do next

### Track A — MLM3 (due 2026-12-17 23:59 EST)

1. Fill [`templates/summary.md`](templates/summary.md) and [`templates/video-script.md`](templates/video-script.md) from sandbox GO and the practice failure modes. Honesty rules: [`docs/research/submission-claims.md`](docs/research/submission-claims.md).
2. Record the ~2 minute video. No `SEMTWIN_KEY` on screen.
3. Confirm the public code URL and re-check the agenda for the upload form. Checklist: [`docs/submission.md`](docs/submission.md). Official wording: [`docs/campaigns/mlm3-hackathon.md`](docs/campaigns/mlm3-hackathon.md).

### Track B — Bracara practice, then Phase 4

1. `uv run python -m sem_hunt.challenge_status` before any live start.
2. Sandbox GO, then practice, in this order: `try-hunt-patch-etched`, `try-hunt-particle-find`, `try-hunt-patch-unetched`, then particle diameter, pad crack, track short, track crack, gap particle, cone angle.
3. Freeze the agent. Open the nine `hunt-*` tasks only after an explicit Phase 4 go, one shot each.

## Where the docs and challenges live

| Need | Path |
| --- | --- |
| 18 wire ids, gates, specimens | [`docs/campaigns/challenges/index.md`](docs/campaigns/challenges/index.md) |
| Nine pairs, tolerances, UI status | [`docs/campaigns/challenges/challenge_master_list.md`](docs/campaigns/challenges/challenge_master_list.md) |
| Ranked Groups A–D | [`docs/campaigns/challenges/challenge_briefing.md`](docs/campaigns/challenges/challenge_briefing.md) |
| Full briefing text | [`docs/campaigns/challenges/challenge_details.md`](docs/campaigns/challenges/challenge_details.md) |
| One task | `docs/campaigns/challenges/try-hunt-*.md` |
| Operate / server / leaderboard tours | [`tutorial-operate-sem.md`](docs/campaigns/challenges/tutorial-operate-sem.md), [`tutorial-competition-server.md`](docs/campaigns/challenges/tutorial-competition-server.md), [`tutorial-leaderboard.md`](docs/campaigns/challenges/tutorial-leaderboard.md) |
| Live practice log | [`docs/campaigns/challenges/attempt-ledger.md`](docs/campaigns/challenges/attempt-ledger.md) |
| Budgets and mode glossary | [`docs/research/playing-field.md`](docs/research/playing-field.md) |
| HTTP / WS digest | [`docs/research/twin-api.md`](docs/research/twin-api.md) |
| Term index | [`docs/glossary.md`](docs/glossary.md) |
| Decision cards DC-001–003 | [`docs/research/decision-cards/`](docs/research/decision-cards/) |
| Valency claim ledger | [`docs/research/valency-literature.md`](docs/research/valency-literature.md) |
| What the twin is | [`docs/research/virtual-sem-instrument.md`](docs/research/virtual-sem-instrument.md) |

### Agent skills

Canonical bodies: [`.cursor/skills/`](.cursor/skills/). Claude Code loads the same files through [`.claude/skills/`](.claude/skills/).

| Skill | Use it for |
| --- | --- |
| [sem-try-hunt-campaign](.cursor/skills/sem-try-hunt-campaign/SKILL.md) | Task contract, four trial outcomes, stop rule. Every `try-hunt-*` campaign. |
| [sem-practice-burn](.cursor/skills/sem-practice-burn/SKILL.md) | Live resume / restart, governor, ledger, `report.md`. |
| [sem-particle-find-sandbox](.cursor/skills/sem-particle-find-sandbox/SKILL.md) | Improve-until-pass particle-find sandbox. Machine GO/NO-GO. |
| [sem-instrument-operate](.cursor/skills/sem-instrument-operate/SKILL.md) | Focus, brightness, contrast, mag, dwell before denoise. |
| [sem-measure-error](.cursor/skills/sem-measure-error/SKILL.md) | Half-width length and `error_m` on every measurement. |
| [sem-vision-prompt](.cursor/skills/sem-vision-prompt/SKILL.md) | Versioned locate prompt and pixel axes. |
| [sem-operator-status](.cursor/skills/sem-operator-status/SKILL.md) | Phase, progress, ETA while a run is in flight. Read-only. |
| [sem-campaign-report](.cursor/skills/sem-campaign-report/SKILL.md) | `report.md` / `campaign_report.md` before declaring done. |
| [sem-challenge-status](.cursor/skills/sem-challenge-status/SKILL.md) | Leaderboard and attempts left. Read-only. |

Also present: `sem-operator-loop`, `anthropic-vision-defect`, `valency-campaign-research`.

## Project structure

```mermaid
flowchart TB
  subgraph entry [CLI entrypoints]
    practice[sem_hunt.practice]
    adversity[sem_hunt.sandbox_adversity]
    unetched[sem_hunt.unetched_practice]
    etched[sem_hunt.etched_practice]
    survey[sem_hunt.survey_structured]
    status[sem_hunt.challenge_status]
  end
  subgraph core [Hunt and metrology]
    staged[staged_hunt.py]
    estimators[estimators.py]
    vision[vision_detect.py and vision_prompts.py]
    focus[manual_focus.py recovery.py geometry.py]
    gov[budget_governor.py and sandbox_gate.py]
  end
  subgraph io [Backends and artifacts]
    fake[backends/fake.py]
    twin[backends/twin.py]
    traces[trace.py report.py operator_status.py]
  end
  practice --> staged
  adversity --> staged
  unetched --> staged
  etched --> staged
  staged --> estimators
  staged --> vision
  staged --> focus
  staged --> gov
  staged --> fake
  staged --> twin
  survey --> twin
  staged --> traces
  status --> twin
```

| Path | Role |
| --- | --- |
| [`src/sem_hunt/practice.py`](src/sem_hunt/practice.py) | Practice CLI: `--dry-run`, `--live`, `--ping`, `--restart`, `--operator` |
| [`src/sem_hunt/staged_hunt.py`](src/sem_hunt/staged_hunt.py) | Recover → search → centre → focus → estimate → propose or submit |
| [`src/sem_hunt/estimators.py`](src/sem_hunt/estimators.py) | Edge fit, span, sidewall, etched-square locate |
| [`src/sem_hunt/vision_detect.py`](src/sem_hunt/vision_detect.py), [`vision_prompts.py`](src/sem_hunt/vision_prompts.py) | Claude calls, timeouts, versioned prompts |
| [`src/sem_hunt/manual_focus.py`](src/sem_hunt/manual_focus.py), [`recovery.py`](src/sem_hunt/recovery.py), [`geometry.py`](src/sem_hunt/geometry.py) | Two-frame focus, untilt, stage limits, pixel→stage |
| [`src/sem_hunt/budget.py`](src/sem_hunt/budget.py), [`budget_governor.py`](src/sem_hunt/budget_governor.py), [`sandbox_gate.py`](src/sem_hunt/sandbox_gate.py) | Practice 1200/420/3, scored 600/150/1, start gate |
| [`src/sem_hunt/sandbox_adversity.py`](src/sem_hunt/sandbox_adversity.py), [`sandbox_validate_particle.py`](src/sem_hunt/sandbox_validate_particle.py) | Propose-only rehearsal and particle-find GO/NO-GO |
| [`src/sem_hunt/unetched_series.py`](src/sem_hunt/unetched_series.py), [`unetched_practice.py`](src/sem_hunt/unetched_practice.py), [`etched_practice.py`](src/sem_hunt/etched_practice.py) | Unetched repeat series and practice; etched sandbox then one practice start |
| [`src/sem_hunt/survey.py`](src/sem_hunt/survey.py), [`survey_map.py`](src/sem_hunt/survey_map.py), [`survey_campaign.py`](src/sem_hunt/survey_campaign.py), [`survey_structured.py`](src/sem_hunt/survey_structured.py) | Extent mosaics and the focused metalens mosaic |
| [`src/sem_hunt/backends/fake.py`](src/sem_hunt/backends/fake.py), [`backends/twin.py`](src/sem_hunt/backends/twin.py) | Offline SEM and live `semtwin` wrapper |
| [`src/sem_hunt/challenge_status.py`](src/sem_hunt/challenge_status.py), [`operator_status.py`](src/sem_hunt/operator_status.py), [`trace.py`](src/sem_hunt/trace.py), [`report.py`](src/sem_hunt/report.py) | Board, live status, JSONL, markdown reports |
| [`tests/`](tests/) | Offline pytest. `live` and `vision` markers are opt-in. |
| [`vendor/`](vendor/) | `semtwin` 0.3.0 wheel, NOTICE, LICENSE |
| [`scripts/`](scripts/) | Valency MCP bridge |
| [`templates/`](templates/) | MLM3 summary and video outlines |
| `traces/`, `.local/` | Gitignored run artifacts and raw scrapes |

Console scripts from [`pyproject.toml`](pyproject.toml): `sem-hunt-practice`, `sem-hunt-validate`, `sem-hunt-survey`, `sem-hunt-survey-review`, `sem-hunt-report`, `sem-hunt-survey-hires`, `sem-hunt-survey-detect`, `sem-hunt-survey-mosaic-presets`, `sem-hunt-survey-campaign`, `sem-hunt-sandbox-adversity`, `sem-hunt-sandbox-validate-particle`, `sem-hunt-vision-detect`, `sem-hunt-vision-fusion-probe`, `sem-hunt-challenge-status`, `sem-hunt-operator-status`.

`unetched_series`, `unetched_practice`, `etched_practice`, and `survey_structured` run as `python -m sem_hunt.<module>`.

### Quick start

```bash
uv sync --group dev --group live --group vision
make smoke
make smoke-contracts

uv run python -m sem_hunt.practice --ping
uv run python -m sem_hunt.practice --dry-run --task try-hunt-particle-find
uv run python -m sem_hunt.sandbox_adversity --dry-run --engine staged-vision --trials 1

# After .env is filled:
uv run python -m sem_hunt.challenge_status
```
