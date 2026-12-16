# 3.2 playing field — rules and budgets

Date: 2026-12-14. Rules are **`competition_constraint`**, not literature claims. Confirm live [guide](https://virtual-sem-hackathon.bracara-photonics.com/guide?competition=sem-defect-hunt) before scoring.

Sources: upstream SEM Defect Hunt Starter README; vendored `semtwin` 0.3.0; OpenAPI `/v1/openapi.json` (saved `.local/openapi.json`); official [API reference `/docs`](https://virtual-sem-hackathon.bracara-photonics.com/docs) and [participant guide `/guide`](https://virtual-sem-hackathon.bracara-photonics.com/guide) (raw `.local/raw_guide.md`; digest: [twin-api.md](twin-api.md)); [campaign brief](../campaigns/virtual-sem.md); **keyed viewer** `/?remote` (raw `.local/raw_viewer_remote.md` + `.local/raw_tutorial.md`); leaderboard tour (`.local/raw_leaderboard.md`); live `GET /v1/challenges` (`.local/scrape-2026-12-14/`). Tracked briefing SoT: [challenges/index.md](../campaigns/challenges/index.md).

## Modes and budgets (glossary)

Project-wide term index: [glossary.md](../glossary.md). This section remains the modes source of truth.

Bracara terms of art for contest surface area:

| Mode | Term | Meaning | Wire |
| --- | --- | --- | --- |
| Free instrument | **Sandbox** (sandbox session) | No challenge, no score; pick specimen/seed | `POST /v1/sessions` |
| Zero-point track | **Practice challenge** / **practice run** | `try-hunt-*`; 3 attempts; restart OK; formula `"0"` | `…/challenges/{id}/start` |
| Points track | **Scored challenge** / **scored run** | `hunt-*`; 1 attempt; no restart | same `start` |

Supporting nouns: **track**, **briefing**, **start**, **run**, **resume**, **restart**, **submit**, **try**. An **attempt** is one **submit** when limited — not a whole live outing. A practice **try** is one start→end (or until restart); wire `scores.tries` counts tries/restarts. A **budget** is `time` / `actions` / `attempts` (optional `dose`). **Phase N** is our campaign gate only ([milestones.md](../campaigns/milestones.md)), not a Bracara product term. **Playtest** means organiser drafts — never our practice lane.

### Resume vs restart

| | Resume | Restart (practice only) |
| --- | --- | --- |
| How | `Client.start` / `practice --live` (no `--restart`) | `POST …/restart` then `start` (`practice --restart`) |
| Sample | Same | New |
| Budget | Remaining wall / actions / attempts | Fresh practice envelope ($1200\,\mathrm{s}$ / 420 / 3) |
| Ledger | Same run row | New sample / new ledger annotation |

UI: ☰ Challenges detaches and pauses the UI clock; the run stays open for resume. Do not restart just to “get time back” if attempts remain on a useful sample.

Internal helpers: **dry-run** = FakeSEM offline hunt (no twin); **burn** / **live burn** = informal ledger label for one live practice **run**.

## Practice vs scored challenges

| | Practice | Scored |
| --- | --- | --- |
| Task IDs (**confirmed** live) | `try-hunt-*` | `hunt-*` (drop `try-`) |
| Answers | up to **3** per run | **1** per task per operator |
| Restarts | yes (`restart: true` on wire) | **no** (`restart: false` on wire) |
| Points | **0** (always) | team best per task; max **9,000** |
| Burns scored attempt? | no | yes — treat as one-shot |
| `timing` (live) | `wall` | `wall` |

Wire IDs confirmed 2026-12-14 via keyed `GET /v1/challenges` (all 18 `status: available`; track label **Example track** under competition `sem-defect-hunt`). Specimens on the wire: `varies` (particle pair), `soimems` (pad/gap), `asic` (track), `metalens` (patch/cone).

**Freeze gate:** Phase 1 = sandbox validate only; practice challenges until the last day; then open scored challenges carefully. Do not open scored tasks early. This repo’s CLI refuses scored IDs in the practice entrypoint. Live practice submits: log in [attempt-ledger.md](../campaigns/challenges/attempt-ledger.md).

## Budgets

| Limit | Practice | Scored |
| --- | --- | --- |
| Wall-clock time | **1200** s | **600** s |
| Actions | **420** | **150** (reserve **1** for submit → ≤149 agent steps) |
| Attempts | **3** | **1** |

Briefing task prose also says “simulated seconds”; the budget panel labels the same cap as **wall-clock** (server time since run start, minus engine-page wait). Instrument physics still advances only on acquire/wait. See [Clocks](#clocks-wall-vs-instrument) below.

Locate answers: stage $(x, y)$ in m that **centre** the defect; at submit the target must be in FOV, sharp, ≥ **15** pixels across. Measure answers: one SI value (m or rad).

This repo encodes the same constants in `sem_hunt.budget` / `sem_hunt.tasks` for offline tests. Always re-read `challenge(id)` / live `budget` before a run.

## Clocks (wall vs instrument)

Two clocks matter:

| Clock | What it does on Defect Hunt |
| --- | --- |
| **Budget / score $t$** | Wall-clock since run start (minus engine wait). Counts against `budget.time` and the $e^{-t/t_{\mathrm{ref}}}$ term. |
| **Instrument** | Advances on `wait` / acquire (and in the UI viewer while the instrument page is attached). Leaving the Challenges list pauses the UI clock; the run stays open. |

For Phase 4 planning: do not leave a scored run open while thinking for long wall-clock periods. Prefer plan-then-act. Full API semantics: [twin-api.md](twin-api.md) (`timing`, `clock.mode`).

## Nine tasks

Live wire IDs from keyed `GET /v1/challenges` (2026-12-14); titles/tolerances from briefing scrape + live `answer_format`. Practice and scored pairs share task text and tolerances; only budget, attempts, restart, and scoring constants differ. Practice `scoring.formula` is literally `"0"` (`custom: true`). Full briefings: [challenges/index.md](../campaigns/challenges/index.md).

| Wire ID (practice) | Title (UI) | Kind | Target (briefing) | Max error | Briefing |
| --- | --- | --- | --- | --- | --- |
| `try-hunt-particle-find` | Loose particle | locate | Centre of the large loose particle | 2 µm | [doc](../campaigns/challenges/try-hunt-particle-find.md) |
| `try-hunt-particle-size` | Particle diameter | measure | Diameter of that particle (m) | 4% | [doc](../campaigns/challenges/try-hunt-particle-size.md) |
| `try-hunt-pad-crack` | Cracked pad | locate | Middle of a narrow crack in a gold contact pad (MEMS) | 1.5 µm | [doc](../campaigns/challenges/try-hunt-pad-crack.md) |
| `try-hunt-track-crack` | Open track | locate | Complete break in a wire on **M4** in the stepped window; surface scratch does not count | 0.6 µm | [doc](../campaigns/challenges/try-hunt-track-crack.md) |
| `try-hunt-track-short` | Short circuit | locate | Metal particle bridging neighbouring wires on **M3** (stepped window) | 0.6 µm | [doc](../campaigns/challenges/try-hunt-track-short.md) |
| `try-hunt-patch-etched` | Missing pillars | locate | Centre of a square on the metalens where film and pillars are missing | 3 µm | [doc](../campaigns/challenges/try-hunt-patch-etched.md) |
| `try-hunt-patch-unetched` | Unetched film | measure | Side length of the unetched square (flat film, no pillars) on the metalens (m) | 3% | [doc](../campaigns/challenges/try-hunt-patch-unetched.md) |
| `try-hunt-gap-particle` | Electrode gap | locate | Particle **&lt;1 µm** in a MEMS finger gap | 0.45 µm | [doc](../campaigns/challenges/try-hunt-gap-particle.md) |
| `try-hunt-cone-angle` | Pillar taper | measure | Angle of pillar sidewall from vertical (rad); test area beside metalens; pillars 0.6 µm tall | 10% | [doc](../campaigns/challenges/try-hunt-cone-angle.md) |

Shared start conditions (all briefings): stage off-centre, tilted, rotated; column misaligned; image out of focus; dust and other defects present; automatic corrections off.

First E2E practice target: **`try-hunt-particle-find`**.

## Scoring (planning for Phase 4)

Accepted answer (server rounds to 2 decimals; never below 0):

$$
\mathrm{score} = \mathrm{base} \cdot q \cdot e^{-t / t_{\mathrm{ref}}} \cdot e^{-\mathrm{charge} / \mathrm{dose}_{\mathrm{ref}}} - \mathrm{alarm\_penalty} \cdot \mathrm{alarms} - \mathrm{attempt\_penalty} \cdot (\mathrm{attempt} - 1)
$$

| Parameter | Practice (display) | Scored |
| --- | --- | --- |
| Displayed formula | `0` (always zero points) | default formula above |
| `base` | 1 | **1000** |
| $t_{\mathrm{ref}}$ | 900 s | 900 s |
| Alarm penalty | 0 | **50** |
| Attempt penalty | 0 | **100** |

Quality $q \in [0.5, 1]$: exact → 1; at tolerance → 0.5 (see [twin-api.md](twin-api.md)). Wrong submit scores 0 and consumes an attempt and an action. Dose term only when `dose_ref` is set on the challenge.

Nine scored tasks × 1000 base → theoretical max **9,000** before time/dose/alarm/attempt decay.

### How the leaderboard aggregates

Official `/docs` + `/guide` + leaderboard tour (all `competition_constraint`):

| Aggregate | Rule |
| --- | --- |
| **Player** | Sum of that operator’s run scores |
| **Team** | For each challenge, take the **best** score among team operators; sum those bests (same challenge counts once) |
| **Per challenge (UI)** | Best runs listed under each challenge (tour: 20; API lists up to 50) |
| **Latest plays** | Newest ended runs; **no playtest**; no revoked players |

Page: [`/leaderboard?competition=sem-defect-hunt`](https://virtual-sem-hackathon.bracara-photonics.com/leaderboard?competition=sem-defect-hunt) refreshes ~10 s while visible. May require the operator API key when `public_leaderboard` is false (UI tour); keyed callers only see their own competition. Digest: [tutorial-leaderboard.md](../campaigns/challenges/tutorial-leaderboard.md).

## Locked controls

All 18 challenges (practice + scored) lock:

`autoBrightness`, `autoCB`, `autoContrast`, `autoFocus`, `autoLens`, `autoSource`, `autoStig`, `autoStigCentre`, `clearHistory`, `load`, `misalign`, `seed`, `specimen`, `unload`

**Pillar taper** (practice + scored) also locks **`coat`**.

Do not invent the live list — re-read `schema` / `locked` on the session. Sandbox (free instrument, no challenge) is separate from practice and scored challenge runs.

## Competition flow (UI tutorial)

Full cleaned digests: [tutorial-competition-server.md](../campaigns/challenges/tutorial-competition-server.md) (from `.local/raw_tutorial.md`); [tutorial-leaderboard.md](../campaigns/challenges/tutorial-leaderboard.md) (from `.local/raw_leaderboard.md`).

1. Register once (or paste an existing key). Key and team code are shown once — store offline; never commit. Team code ≠ API key (leaderboard sign-in wants the key only).
2. Track is an ordered list; **Briefing** then **Start** opens the run. Submit costs an **action** and an **attempt** when limited.
3. Locate: stage position shown in the panel. Measure: type one SI number. Wrong answer can end the run when attempts are exhausted.
4. Challenges menu detaches the page and pauses the UI clock; resume later. Sandbox is a free instrument on chosen specimen/seed; not a challenge run.
5. Tutorial text claims a challenge opens when the previous one finishes; the 2026-12-14 scrape showed all 18 rows **Ready**. Treat gating as **confirm live** — do not invent lock order from either source alone.
6. Leaderboard: player sum vs team best-per-challenge; optional key when not public — see [tutorial-leaderboard.md](../campaigns/challenges/tutorial-leaderboard.md).

## Twin API (pointer)

HTTP/WS names, clocks, action accounting, errors, scoring formula, and image geometry: **[twin-api.md](twin-api.md)** (digest of official `/docs`).

Base URL (default): `https://virtual-sem-hackathon.bracara-photonics.com`  
Auth: `X-API-Key` (except public `info` / `status` / `register`).

High-level: `semtwin.Client` / `Session` (`start`, `set`, `wait`, `act`, `acquire`, `submit`). Challenge budgets on the wire may differ from the tables above; always read `challenge(id)`.

## Entrypoints in this repo

| Mode | Command |
| --- | --- |
| Dry-run (Fake SEM, no key) | `python -m sem_hunt.practice --dry-run` |
| Ping (no key) | `python -m sem_hunt.practice --ping` |
| Phase 1 sandbox validate | `python -m sem_hunt.validate` |
| Live practice challenge (Phase 2+) | `python -m sem_hunt.practice --live --task try-hunt-particle-find` |
| Live pytest | `pytest -m live` (skips without `SEMTWIN_KEY`) |
| Challenge status (no start) | `python -m sem_hunt.challenge_status` |

Locate engines (Claude on a live run; planted mock on dry-run): `--engine staged-vision` (default) or `--engine vision` (`VisionHuntPolicy`). [sandbox-adversity.md](../campaigns/sandbox-adversity.md).

## Related docs

- Term index: [glossary.md](../glossary.md)
- Twin API digest: [twin-api.md](twin-api.md)
- Instrument is/is-not: [virtual-sem-instrument.md](virtual-sem-instrument.md)
- Method literature: [valency-literature.md](valency-literature.md)
- Decision Cards (pipeline bias): [decision-cards/](decision-cards/)
- Claim honesty: [submission-claims.md](submission-claims.md)
