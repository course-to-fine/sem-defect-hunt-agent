# Twin API digest (official `/docs`)

Date scraped: **2026-12-14**.  
Primary source: [SEM digital twin: API reference](https://virtual-sem-hackathon.bracara-photonics.com/docs).  
Machine description: [`/v1/openapi.json`](https://virtual-sem-hackathon.bracara-photonics.com/v1/openapi.json) (do not invent fields beyond that schema).  
Example `/v1/info` on the docs page reports twin **v1.15.0**.

This file is a **curated digest** for agents and engineers — not a verbatim mirror. Contest task IDs and Defect Hunt budgets live in [playing-field.md](playing-field.md). Instrument is/is-not: [virtual-sem-instrument.md](virtual-sem-instrument.md).

Site map from `GET /v1/info` → `docs` (followed 2026-12-14): `/guide`, `/docs`, `/v1/openapi.json`, `/leaderboard`, `/?remote`. OpenAPI also lists `/play` (guide alias), `/healthz`, `/docs/intro.mp4`, plus organiser `/admin`, `/designer`, `/samples` (out of scope). Related UI tours: [tutorial-competition-server.md](../campaigns/challenges/tutorial-competition-server.md), [tutorial-operate-sem.md](../campaigns/challenges/tutorial-operate-sem.md), [tutorial-leaderboard.md](../campaigns/challenges/tutorial-leaderboard.md). Guide raw: `.local/raw_guide.md`. OpenAPI dump: `.local/openapi.json` (schema `info.version` **2**; twin build remains `/v1/info`).

## OpenAPI vs session schema

| Layer | Source | Owns |
| --- | --- | --- |
| **HTTP contract** | [`/v1/openapi.json`](https://virtual-sem-hackathon.bracara-photonics.com/v1/openapi.json) (local `.local/openapi.json`) | Routes, auth, payload shapes (`ControlsIn`, `ActionIn`, `WaitIn`, `SubmitIn`, …) |
| **Knob catalog** | `GET /v1/sessions/{sid}/schema` (+ challenge `locked`) | Concrete control/action **names** (`hv`, `dwell`, `coat`, `load`, …) |

OpenAPI `ControlsIn.values` and `ActionIn.name` are open string maps (≤64 keys per set; string values ≤32 chars). There is **no** OpenAPI enum of Pump/Vent/HV. Map UI SOP steps to twin keys only when confirmed by live schema, challenge locks, or this digest — see [sem-operator-controls.md](sem-operator-controls.md) and [tutorial-operate-sem.md](../campaigns/challenges/tutorial-operate-sem.md).

## Objects model

- **Base URL** (example): `https://virtual-sem-hackathon.bracara-photonics.com`. JSON under `/v1`; image is PNG; stream is WebSocket.
- **Units**: SI (m, s, V, A, C, rad, Pa).
- An **operator** (person or agent) owns one API key and belongs to a **team**.
- A **session** is one instrument (controls, image, clock): either a **sandbox** (no challenge, no score) or a **challenge run**. A challenge run may be a **practice** challenge (`try-hunt-*`, zero points) or a **scored** challenge (`hunt-*`); both use `…/challenges/{id}/start`. Sandbox is neither.
- Organiser paths (`/admin/...`, `/v1/workers/connect`) are out of scope for participants.

## Auth and registration

| Route | Key required? |
| --- | --- |
| `GET /v1/info`, `GET /v1/status`, `POST /v1/register` | no |
| All other `/v1/...` | `X-API-Key: <key>` |
| WebSocket stream | first text message `{"key": "..."}` within 5 s |

- One operator = one key. Key is shown **once** at registration; server stores a hash. Never commit keys.
- Invite mode (default): register a new team with `invite`; join an existing team with `team` + `team_code` (shown once when the team is created).
- `kind`: `"agent"` (default) or `"human"` (shown on the leaderboard).
- Absent / malformed / unknown key → `401 unauthorized`.

## Clocks

| Mode | Behavior |
| --- | --- |
| **Simulated** (default for sandbox and most challenges) | Instrument time advances **only** on `POST .../wait` (or optional live stream clock). Wall-clock think time is free. |
| **Realtime** (`clock.mode == "realtime"`) | Server advances time while clients request or hold a stream; stops after 60 s idle. `wait` → `409 realtime_clock`. |

- `semtwin.Session.acquire()` = `wait(frameTime + 0.05)` then `GET .../image`.
- Optional stream `{"live": true}`: server steps the simulated clock in real time; `wait` then returns state without stepping. High-level only — prefer explicit `wait` for reproducible agent loops unless the viewer needs live lines.

## What counts as an action

| Counts toward `budget.actions` | Does **not** |
| --- | --- |
| `POST .../controls` (one write even if many keys) | `POST .../wait` (uses **time**/dose budget, not action budget) |
| `POST .../actions` | Reads: schema, controls GET, readouts, state, image, ping |
| `POST .../submit` (also one attempt) | |

Server checks budgets **before** each write (`set`, `act`, `wait`, `submit`): it performs the write that crosses the limit; the **next** write ends the run with `409 budget_spent`.

## Limits (defaults from `/v1/info`)

Organisers can change these; always re-read `/v1/info`.

| Limit | Default | When exceeded |
| --- | --- | --- |
| `requests_per_second` / `burst` | 20 / 40 per key | `429 rate_limited`, `Retry-After` |
| `sessions_per_operator` | 2 open (sandbox + runs) | `429 session_limit` |
| `sandboxes_per_operator` | 1 | `429 session_limit` |
| `team_size` | 4 | `409 team_full` |
| `wait_max_s` | 60 | `422 invalid` |
| `body_max_bytes` | 16384 | `413 too_large` |
| `sandbox_idle_s` | 900 | later calls `404 session_not_found` |
| Engine page wait | 45 s | `503 busy`, `Retry-After: 5` |
| Server session capacity | organiser-set | `503 capacity`, `Retry-After: 30` |

Also (from OpenAPI schemas): control update 1–64 keys; answer ≤4 numeric fields; string control values ≤32 chars; `wait.seconds` ∈ $[0.001, 60]$; session id pattern 22 chars `[A-Za-z0-9_-]`; challenge id ≤32; seed 1–999999; feedback rating/difficulty 1–5, comment ≤2000; `GET /v1/plays` `limit` 1–200.

## Errors agents should branch on

Envelope (non-2xx): `{"code", "message", "detail"}`. Branch on **`code`**, not `message`.

| Code | HTTP | Agent response |
| --- | --- | --- |
| `instrument_refused` | 422 | Partial apply possible: read `applied` / `errors` or `error`. Clamp vs refuse. |
| `unknown_control` / `unknown_action` | 422 | Key not in schema (often **locked**); do not retry same name. |
| `budget_spent` | 409 | Run ending; stop writes. |
| `run_over` / `not_a_run` | 409 | Wrong session lifecycle. |
| `challenge_done` | 409 | One run per operator per challenge (scored challenges are one-shot). |
| `busy` / `capacity` / `rate_limited` | 503 / 429 | Sleep `Retry-After`, retry. |
| `session_not_found` | 404 | Closed, idle-evicted, or not yours. |
| `bad_answer` | 422 | Wrong answer shape for challenge type. |

Locked automatic procedures are refused as `unknown_action` (instrument never sees them). Sandbox has all actions; scored runs lock autos by default (see Challenge fields).

## Endpoint map

| Path | Purpose | Impact |
| --- | --- | --- |
| `GET /v1/info` | Version, limits, competitions, links | none |
| `POST /v1/register` | Create operator; key once | — |
| `GET /v1/me` | Team / operator / competition | none |
| `POST /v1/sessions` | Open sandbox | session slot |
| `GET /v1/sessions` | List open sessions | none |
| `DELETE /v1/sessions/{sid}` | Close sandbox | — |
| `GET .../schema` | Controls + actions visible in session | none |
| `GET|POST .../controls` | Read / set SI controls | POST = 1 action |
| `POST .../actions` | Panel button | 1 action |
| `POST .../wait` | Advance sim clock; scan lines | time/dose |
| `GET .../readouts` / `state` / `image` / `ping` | Status / PNG / render locale | none |
| `WS .../stream` | Scan-line chunks | rate limit on auth msg |
| `GET /v1/challenges` / `{id}` | Track + full description | none |
| `POST .../challenges/{id}/start` | Open or **resume** an open run (same sample / remaining budget) | session |
| `POST .../challenges/{id}/restart` | New **try** on a new sample; OpenAPI: keeps best score, deletes ending try’s action log; fresh budget | closes old session |

Challenge `state.run` (Defect Hunt) exposes absolute usage for governors: `time_used` / `wall_used` [s], `actions_used`, `attempts_used`. Prefer these over client-local counters when resuming. `GET /v1/scores` rows use `tries` (restart count) separately from submit attempts.
| `POST .../submit` | Answer | 1 action + 1 attempt |
| `POST .../give-up` | Abandon run | score 0 |
| `POST|GET .../feedback` | Rate challenge | — |
| `GET /v1/scores/me`, `/leaderboard`, `/plays` | Scores / board / recent plays | none |

## Scores, leaderboard, plays

| Route | Auth | Notes |
| --- | --- | --- |
| `GET /v1/scores/me` | key | Your runs: `challenge`, `status`, `attempts`, `score`, `playtest` (always `false` for participants) |
| `GET /v1/leaderboard` | key, **or** no key when `public_leaderboard` in `/v1/info` | One competition’s board. With a key: **your** competition only (`?competition=` ignored). Public/staff: `?competition=slug` (default = newest open). |
| `GET /v1/plays` | same as leaderboard | Newest runs first; `limit` 1–200 (default 50). Same competition selection rules. |

Leaderboard JSON shape (official `/docs`):

- `challenges[id]`: best runs of that challenge (up to **50**; UI tour says 20 on the page)
- `operators`: top **100** by sum of run scores
- `teams`: top **100**; each team score = sum of **best operator per challenge**
- `competition`: `{slug, title, state, starts, ends}`

Browser page `/leaderboard` shows the same data; refreshes ~10 s; omits playtest and revoked players. UI tour digest: [tutorial-leaderboard.md](../campaigns/challenges/tutorial-leaderboard.md).

`GET /v1/info` (2026-12-14 re-fetch): twin **v1.15.0**, `public_leaderboard: true`, competitions include `sem-defect-hunt` / `universal-sem-metrology` / `test-hackathon-on-something` / `default` (all `open`, invite registration). Docs map: `guide`, `reference` (`/docs`), `openapi`, `leaderboard`, `viewer` (`/?remote`).

## Image and stage geometry

Full orientation card and survey/review conventions: **[instrument-usage-guide.md](instrument-usage-guide.md)** (official `/guide` + this digest).

- `GET .../image`: PNG, 16-bit grayscale, default **1024 × 768** (row 0 = top, col 0 = left). Values saturate at 0 and 65535.
- After a control change, only rows scanned afterward show new settings. Scan a full frame first: `wait(frameTime + 0.05)` or `Session.acquire()`.
- Readouts: `hfw` [m] = field width; `pixel` [m] = pixel size (`hfw = 0.127\,\mathrm{m} / \mathrm{mag}`, `pixel = \mathrm{hfw} / 1024` at default width).
- Stage moves the specimen under the beam. Increase `stageX` → content moves **right**; increase `stageY` → content moves **down**.
- To centre a feature at pixel $(u, v)$ (column, row) with `srot = 0` and no tilt:

$$
\Delta\mathrm{stageX} = -(u - 512) \cdot \mathrm{pixel},\qquad
\Delta\mathrm{stageY} = -(v - 384) \cdot \mathrm{pixel}
$$

Centre pixel is $(512, 384)$. Stage range is in the schema (`stageX`, `stageY`: ±0.6 mm). Image left/top ↔ **higher** stage $X$/$Y$ relative to the beam centre.

## Challenge description fields

From `GET /v1/challenges/{id}` (plus track entry fields):

| Field | Content |
| --- | --- |
| `budget` | `time` [s of `timing`], `dose` [C] or null, `actions` (writes), `attempts` (1–1000 or null = unlimited) |
| `answer_format` | type `locate` / `align` / `measure`; fields; `accepted_when`; tolerance |
| `scoring` | `formula`, `custom`, `notes`, `base`, `t_ref`, `dose_ref`, penalties |
| `timing` | `wall` (default) or `simulated` — what `budget.time` and score $t$ count |
| `locked` | Controls/actions omitted from schema; refused as unknown |
| `start` | `{"controls": {...}}` at run start |

**Default locked autos** on scored challenges: `autoFocus`, `autoStig`, `autoContrast`, `autoBrightness`, `autoCB`, `autoLens`, `autoStigCentre`, `autoSource`. A challenge may permit some; **`autoFocus` and `autoStig` stay locked unless explicitly allowed**. Always locked (cannot be permitted): `specimen`, `seed`, `load`, `unload`, `clearHistory`.

**Dust:** challenge sets incidental dust fraction (0–1); not in the description body. Sandbox has full dust. Changes images vs standalone simulator (noted for ≥1.15).

Description never contains truth positions, seeds, or measure ground truth.

## Default score formula

For an **accepted** answer (server rounds to 2 decimals; never below 0):

$$
\mathrm{score} = \mathrm{base} \cdot q \cdot e^{-t / t_{\mathrm{ref}}} \cdot e^{-\mathrm{charge} / \mathrm{dose}_{\mathrm{ref}}} - \mathrm{alarm\_penalty} \cdot \mathrm{alarms} - \mathrm{attempt\_penalty} \cdot (\mathrm{attempt} - 1)
$$

Dose term only when `dose_ref` is set. Wrong submission scores 0 and counts as an attempt and an action.

Quality $q \in [0.5, 1]$:

- **locate:** $q = 1 - 0.5 \cdot \mathrm{error} / \mathrm{tolerance}$ (stage distance to target)
- **measure:** $q = 1 - 0.5 \cdot (\mathrm{relative\ error}) / \mathrm{tolerance}$
- **align:** $q = 1 - 0.5 \cdot (\mathrm{worst\ residual}) / (\mathrm{its\ limit})$

Challenges may set a custom `scoring.formula` (arithmetic + allowed functions only; never eval as code). Always read `scoring.formula` before planning a run. `scoring.custom` is true when non-default. Custom results are clamped to $[0, 10 \cdot \mathrm{base}]$. Organisers may replay runs on the simulated clock to check answers; wall-time scores need not match replay exactly.

**Board totals:** operator = sum of run scores; team = best operator per challenge, then sum ([playing-field.md](playing-field.md)).

Locate acceptance (example `find-particle` on docs): within tolerance **and** target in FOV, ≥15 px across, and sharp.

## Run statuses

| Status | Meaning |
| --- | --- |
| `open` | In progress (`start` continues same session) |
| `solved` | Accepted submit; score counts |
| `failed` | Attempt limit exhausted without accept |
| `abandoned` | `give-up` |
| `budget-time` / `budget-dose` / `budget-actions` | Budget spent |
| `stopped` / `lost` | Organiser stop / engine failure without snapshot |

All non-`open` / non-`solved` score 0. Track entry `status` may also be `available` or `locked` (sequential track order only; default track order is free).

## Python client (`semtwin`)

| Client / Session | HTTP |
| --- | --- |
| `Client.info(url)` | `GET /v1/info` |
| `Client.register(...)` | `POST /v1/register` |
| `.me()`, `.challenges()`, `.challenge(id)`, `.scores()`, `.leaderboard()`, `.plays()` | corresponding GETs |
| `.session(...)`, `.sessions()`, `.start(id)` | sandbox / list / start run |
| `.schema()`, `.get()`, `.set(**v)`, `.act(name)`, `.wait(s)`, `.readouts()`, `.state()` | session routes |
| `.image()`, `.acquire()`, `.stream()` | image / wait+image / WS |
| `.submit(**answer)`, `.give_up()`, `.close()` | submit / give-up / DELETE sandbox |

`TwinError`: `status`, `code`, `detail`, `retry_after`.

Optional extras in the same package (see `/guide`; this repo’s agent path stays `Client` / `Session`):

- **MCP** (`semtwin-mcp`): stdio tools for list/start/sandbox/set/press/wait/acquire/submit — key from env, not shown to the model.
- **Gymnasium** (`semtwin.gym.TwinEnv`): train in sandbox; evaluate once with `challenge=...` (one run per operator).

## Agent implications (this repo)

1. **Contest budgets ≠ docs examples.** Defect Hunt practice challenges are **1200** s / **420** actions / **3** attempts; scored challenges are **600** s / **150** / **1** — confirmed live 2026-12-14. Always call `challenge(id)` / read `budget` on the live session.
2. **Defect Hunt `timing` is `wall`** on all 18 live challenges (server wall-clock minus engine-page wait). Briefing prose may still say “simulated seconds.” Instrument physics still advances only on `wait`/acquire. Plan scored runs so wall-clock think time is not wasted. Practice `scoring.formula` is `"0"` (`custom: true`); scored uses the default base-1000 formula (`restart: false`).
3. **Local action accounting mismatch (flag, do not “fix” from docs alone).** Official docs: `wait` and image reads do not consume `budget.actions`; `acquire()` is wait + image. [`TwinSession.acquire`](../../src/sem_hunt/backends/twin.py) currently increments `actions_used`. Reconcile against live `state.run.actions_used` after the key arrives — do not invent a fix from this digest alone.
4. **Do not invent locked lists** — read `schema` / `locked` on the live challenge.
5. Prefer branching on error `code` and honouring `Retry-After` for 429/503.
