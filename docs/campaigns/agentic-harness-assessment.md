# Agentic harness assessment

Date: 2026-12-16. Audience: engineering retrospective and MLM3 readiness (one artifact). Claims policy: [submission-claims.md](../research/submission-claims.md). Clock: [milestones.md](milestones.md).

## Verdict

The hunt stack is a gated instrument loop: sandbox propose, machine GO, then scarce live practice. Phase gates, the `try-` refuse in [`practice.py`](../../src/sem_hunt/practice.py), `submit_refused`, JSONL traces, and the operator-status CLI are in place. Locate quality is still a proxy: sandbox GO is corroboration, and live `try-hunt-particle-find` has no twin-graded `correct`.

**Phase 2 is current.** Try 7 is open with 3 attempts left. Phases 3–5 are gated. MLM3 packaging (video, summary, public code URL) is still an outline, with the deadline **2026-12-17 23:59 EST**.

**Interactivity vs visibility:** hard gates that protect the twin budget are appropriate. Day-to-day visibility is still chat-polled. Status lines and `report.md` exist, and they are not yet the default close-out. Skills lived only under `.cursor/skills/`, so Claude Code did not load them. This pass dual-homes those skills and makes status plus markdown reports the default while a run is live.

## Campaign status

Source: [milestones.md](milestones.md), [attempt-ledger.md](challenges/attempt-ledger.md), [phase2-particle-find-sandbox-validation.md](phase2-particle-find-sandbox-validation.md).

| Phase | Goal | Status |
| --- | --- | --- |
| 0 / 0b | Research + FakeSEM dry-run | done |
| 1 | Sandbox API; no `Client.start` | done (optional `pytest -m live` still open) |
| Human OK | Phase 2 go | done (2026-12-15) |
| **2** | Live `try-hunt-particle-find` | **current** |
| 3 | Other `try-hunt-*` | gated |
| 4 | Nine scored `hunt-*` | gated (late, one-shot) |
| 5 | MLM3 video + summary + code URL | after a demo exists; templates unfilled |

Live practice (handoff 2026-12-16):

- Task: `try-hunt-particle-find`
- Session: `8tVFDBbOXz6-2CM4Ux3Wrw` (try 7), **open**
- Attempts left: **3** (`attempts_used=0` on this try)
- Budget used: about 72 actions / about $397\,\mathrm{s}$ wall (of 420 / $1200\,\mathrm{s}$)
- Last outcome: `early_abort=mid_miss` after a singleton slew; mid saw a pad-corner false positive; vision retry empty
- Earlier twin grades on tries 1–2 were incorrect (`not at the target`, `target not sharp`). Tries 3–7 spent no attempts.

Sandbox machine GO exists (`…T055137Z` seed 100; `…T110044Z` seed 110). Twin truth is unavailable in sandbox. GO means the locate path produced a gated propose, which is distinct from a practice `correct`.

Honest MLM3 story available today: closed-loop agent on `semtwin`, sandbox GO, practice failure modes. There is no scored row and no practice `correct` to put on a win reel. Upload form URL is still TBA in [mlm3-hackathon.md](mlm3-hackathon.md). Summary skeleton: [templates/summary.md](../../templates/summary.md).

## Agentic stack

```mermaid
flowchart TB
  subgraph harness [Harness]
    smoke[smoke_ladder]
    sot[SoT_phase_gates]
    traces[JSONL_traces]
  end
  subgraph engines [Hunt_engines]
    staged[staged_vision]
    vision[VisionHunt]
  end
  subgraph loops [Agent_loops]
    sandbox[particle_find_sandbox_skill]
    burn[practice_burn_skill]
  end
  smoke --> sandbox
  sandbox -->|GO| burn
  burn --> staged
  sot --> burn
  traces --> staged
```

| Piece | Where | Role |
| --- | --- | --- |
| Outer hunt | [`agent.py`](../../src/sem_hunt/agent.py) | Focus, acquire, policy until done; sandbox logs `proposed_answer` and does not call the twin submit |
| Default engine | [`staged_hunt.py`](../../src/sem_hunt/staged_hunt.py) | Recover untilt, median stack, Claude locate, slew, mid/refine, sharp gate, propose or submit |
| Alternate engine | [`policy.py`](../../src/sem_hunt/policy.py) `VisionHuntPolicy` | Frame-by-frame locate; no stack; no sharp gate. Dry-run uses planted mock vision |
| Governor | [`budget_governor.py`](../../src/sem_hunt/budget_governor.py) | Soft ~85% / hard ~90% of the practice envelope; refuse submit past hard or without a reserve |
| Sharp gate | `run_staged_hunt` | Local Laplacian vs parked reference, plus identity / mid / refine floors. Fail logs `submit_refused` and does not spend an attempt |
| Sandbox loop | [sem-particle-find-sandbox](../../.cursor/skills/sem-particle-find-sandbox/SKILL.md) | Skill-orchestrated improve-until-pass. Caps are procedural (`max_iters=5`, `max_campaigns=5`). One lever per iter |
| Scorer | [`sandbox_validate_particle.py`](../../src/sem_hunt/sandbox_validate_particle.py) | Machine GO/NO-GO on answer, `gate_ok`, mid/refine hits, mid-frame std |
| Practice entry | [`practice.py`](../../src/sem_hunt/practice.py) | `--live` opens `try-hunt-*` only; non-`try-` ids exit 1 |
| Smoke | [`Makefile`](../../Makefile), [`.github/workflows/smoke.yml`](../../.github/workflows/smoke.yml) | Offline `make smoke` in CI. `make smoke-contracts` before sandbox iters. Live pytest is opt-in |
| Traces | [`trace.py`](../../src/sem_hunt/trace.py), gitignored `traces/` | JSONL events. Adversity writes `launch.json` so ETA does not depend on chat flags. Logger truncates on open |
| Ledger | [attempt-ledger.md](challenges/attempt-ledger.md) | Live submits and refuses. Sandbox and dry-run stay out |
| Decision cards | [decision-cards/](../research/decision-cards/) | DC-001–003, all provisional |

## Interactivity vs visibility

North star: humans read reports, status, and progress. Agents emit those artifacts while work runs. Human waits stay on irreversible twin actions.

| Surface | Today | Default after this pass |
| --- | --- | --- |
| Phase OK / Phase 4 freeze | Human + milestones | Unchanged. Protects one-shot and practice attempts |
| Resume vs `--restart` | Human when attempts are scarce | Unchanged. Restart discards the open try |
| PNG review of sandbox frames | Skill already says post-hoc, not a gate | Still not a stop. Loop ends on machine GO/NO-GO |
| Live progress | [sem-operator-status](../../.cursor/skills/sem-operator-status/SKILL.md) posts a chat line when the agent is awake | Cadence is the main path (start, phase change, coarse quarters, trial done). Asking is the fallback |
| Campaign close-out | [`report.py`](../../src/sem_hunt/report.py) writes `report.md` / `campaign_report.md` when invoked | Adversity, survey, and sandbox campaigns write the report before the agent declares done |
| Practice close-out | Ledger + milestones when the skill is followed | Same, plus a short `report.md` beside the burn dir |
| Challenge board | [`challenge_status.py`](../../src/sem_hunt/challenge_status.py) text table | Relay the table whenever the skill runs. Read-only |
| Status file on disk | CLI prints JSON/text; nothing is appended for a later reader | Follow-up: write `status.md` from the same snapshot. This pass does not add a daemon or change the CLI |

Gaps that remain procedural:

- The improve-until-pass loop is a skill, not a coded `while`. Caps hold only if the agent follows them.
- Practice burns are often a flat JSONL plus `--out-dir`, without `launch.json`. Status needs `--started-utc` (and trial/grid knobs when known).
- `operator_status` does not score mosaic tiles and must not invent GO before `sandbox_validate_particle`.
- Wall clock on an open try keeps running if the instrument page stays attached. Idle visibility does not freeze the twin clock.

## Harness strengths

- Modes are split in code: `open_sandbox` vs `open_challenge`. Phase 1 validate never starts a challenge.
- Practice refuses scored ids. Skills repeat the same freeze until Phase 4.
- `submit_refused` keeps a soft local gate from spending `attempts_left`.
- Machine GO replaced a human PNG veto as the sandbox stop.
- SoT table in [AGENTS.md](../../AGENTS.md) assigns each fact to one file.
- Observability CLIs: `sem-hunt-operator-status`, `sem-hunt-challenge-status`, `sem-hunt-report`, `sem-hunt-sandbox-validate-particle`.
- Prompt contract is versioned (`locate-prompt-v2`) with tests on locked substrings. Pixel→stage waits until the column is untilted.

## Gaps and risks

1. **Proxy GO.** The scorer checks a gated propose and a non-blank mid frame. It does not grade against twin truth. Live a12 is `mid_miss` after sandbox GO.
2. **Skill-only loop.** Several levers in one iter, or a skipped `make smoke-contracts`, are not blocked by code.
3. **Coverage.** Machine GO and the deep profile are particle-find. Other `try-hunt-*` tasks have briefings and no staged GO scorer. Phase 3 stays gated.
4. **Open try 7.** About $400\,\mathrm{s}$ of $1200\,\mathrm{s}$ is already used. Resume vs restart is a scarce choice. A stale ledger “server check” must not override the a12 session id.
5. **Packaging vs locate.** Dec 16 is the full work day before the MLM3 upload. Chasing coarse ranking can consume the window for video and summary. The honest packaging path is failure modes plus sandbox GO, under [submission-claims.md](../research/submission-claims.md).
6. **Sharp gate vs twin.** Local Laplacian and the twin “target sharp ≥ 15 px” rule are different checks. `VisionHuntPolicy` skips the local gate.
7. **Trace truncation.** A new burn needs a new JSONL path. Resume must not reopen a file the logger will truncate.
8. **Secrets and claims.** Public code and video must omit `SEMTWIN_KEY`. Do not claim a calibrated Monte-Carlo twin, method novelty, or a score that was not returned by the twin.

## Skills inventory

Canonical bodies: [`.cursor/skills/`](../../.cursor/skills/). Claude Code loads the same directories through [`.claude/skills/`](../../.claude/skills/) symlinks. Grok Build / Cursor keeps discovering `.cursor/skills/`.

| Skill | Purpose | Danger gate | Visibility duty |
| --- | --- | --- | --- |
| sem-practice-burn | Live `try-hunt-*` resume/restart, deep governor, sharp gate, ledger | Never scored `hunt-*`. Human only for resume/restart/submit when attempts are scarce | Status line on start, phase change, and finish. Ledger, milestones, and `report.md` after finish |
| sem-particle-find-sandbox | Improve-until-pass, propose-only | Never `Client.start` / scored `hunt-*`. Stop on machine GO/NO-GO | Operator-status while the campaign runs. Validate, then `campaign_report.md`, each iter |
| sem-operator-status | Phase, progress, ETA, result line | Read-only. Never start, restart, submit | Cadence is the default. A question is the fallback |
| sem-campaign-report | `report.md` / `campaign_report.md` | No challenge start. No `review.html` | Write the report before declaring a survey, adversity, or sandbox campaign done |
| sem-challenge-status | Leaderboard, challenge list, `scores/me` | Read-only. Do not append the ledger for a status read | Always relay the text table |
| sem-vision-prompt | Locate prompt contract and task cues | No invented tilt maps. Untilt before pixel→stage | Prompt diffs stay in code + tests |
| anthropic-vision-defect | Median stack, ETD+BSE, model list, token probe | Never start a challenge. Never log keys | Probe artifacts under `traces/`; prep flag on the CLI |
| valency-campaign-research | Literature audit and claim tags | Do not invent OpenAPI from papers | Briefs under `docs/research/`. In-repo protocol if the Gaia handbook path is absent |

## Recommendations

**This pass (docs + skills, no hunt code):**

1. Dual-home skills so Grok Build and Claude Code share one body.
2. Default visibility: operator-status cadence, campaign `report.md` before done, practice ledger + short report, challenge-status table when queried.
3. Leave Phase human-OK and Phase 4 freeze in place.

**Before the MLM3 deadline (operator choice, not this diff):**

- If packaging is the priority: fill [templates/summary.md](../../templates/summary.md) and [templates/video-script.md](../../templates/video-script.md) from sandbox GO and the practice failure modes. Re-check the agenda for the upload URL. Do not open `hunt-*`.
- If locate is the priority: one ranking lever, re-sandbox until mid and refine keep a particle, then resume or restart with one submit max. Post status lines and write the campaign report without a PNG review pause.

**Follow-ups (not this pass):**

- Persist operator-status lines to `status.md` beside the trace (same CLI snapshot; no daemon).
- Write `launch.json` for practice burns so ETA does not need chat-side flags.
- Optional coded driver for the sandbox loop so caps and `smoke-contracts` are enforced.
- GO scorers for tasks other than particle-find, only after Phase 3 human OK.
