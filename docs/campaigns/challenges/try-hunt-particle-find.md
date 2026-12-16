# Loose particle

| | |
| --- | --- |
| **Practice** | open (use sparingly) |
| **Scored** | **FROZEN until Phase 4** |
| Practice ID | `try-hunt-particle-find` |
| Scored ID (provisional) | `hunt-particle-find` |
| UI title | Loose particle |
| Kind | locate |

Index: [index.md](index.md).

## Task

Find the centre of the large loose particle on the sample. Report stage $x$ and $y$ in metres, within $2\,\mu\mathrm{m}$ of the centre. Keep the target in view, magnified and sharp.

Shared start conditions: stage off-centre, tilted, rotated; column misaligned; image out of focus; dust and other defects; automatic corrections off.

Practice only: $1200$ simulated seconds, $420$ actions, three answers per run. Restart for a new sample. Practice always gives zero points.

## Answer

| | |
| --- | --- |
| Mode | Locate — stage position $(x, y)$ that centres the target |
| Accepted when | within tolerance; target in FOV, $\geq 15$ px across, and sharp |
| Tolerance | $2\,\mu\mathrm{m}$ |
| Fields | `x` [m], `y` [m] |

## Budget (practice)

| Limit | Value |
| --- | --- |
| Wall-clock time | $1200\,\mathrm{s}$ (server time since start, minus engine wait) |
| Actions | $420$ writes |
| Attempts | $3$ answers per run |
| Restart | yes (new sample) |
| Points | always $0$ |

Instrument clock advances only on acquire/wait. Leaving to the challenge list pauses the UI clock; the run stays open.

## Scoring (practice display)

Displayed score is $0$. Constants shown in the briefing: base $1$, $t_{\mathrm{ref}} = 900\,\mathrm{s}$, alarm penalty $0$, attempt penalty $0$.

## Locked controls

`autoBrightness`, `autoCB`, `autoContrast`, `autoFocus`, `autoLens`, `autoSource`, `autoStig`, `autoStigCentre`, `clearHistory`, `load`, `misalign`, `seed`, `specimen`, `unload`

## Exploration policy

1. Dry-run FakeSEM first (`--engine staged-vision` default; mock vision offline). `--engine vision` is the frame-by-frame Claude policy (`VisionHuntPolicy`); it is not the deep profile.
2. Live practice only when Phase 2 human OK is ticked; log burns in [attempt-ledger.md](attempt-ledger.md).
3. Live entrypoint (staged-vision; never `autoFocus`):

```bash
# Resume open run (same sample / remaining budget) — default
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find \
  --profile deep --grid-half 1 \
  --trace traces/phase2-live-particle-find.jsonl \
  --out-dir traces/phase2-live-particle-find

# New sample + fresh 1200 s / 420 / 3 (discards remaining attempts on current sample)
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find --restart …
```

4. **Resume vs restart.** Resume continues the open run. Restart (`--restart` / `POST …/restart`) is a new try on a new sample. Wire `scores.tries` counts restarts; `attempts` / attempts_left are submits on the **current** try.
5. **Deep profile.** Manual focus + sharpness gate + governor (soft ~85% / hard ~90%). Twin `run.time_used` / `wall_used` / `actions_used` seed the governor on resume. Gate fail or past-hard → `submit_refused` (does **not** spend a twin attempt). Prefer lean `grid_half` when wall is already high.
6. Never `Start` the scored twin until Phase 4.

## Scored twin (FROZEN)

Same task text and tolerance. Do not open until Phase 4.

| Limit | Value |
| --- | --- |
| Wall-clock time | $600\,\mathrm{s}$ |
| Actions | $150$ (including the one answer) |
| Attempts | $1$ |
| Restart | **no** |
| Base score | $1000$ |
| $t_{\mathrm{ref}}$ | $900\,\mathrm{s}$ |
| Alarm penalty | $50$ |
| Attempt penalty | $100$ |

$$
\mathrm{score} = \mathrm{base} \cdot q \cdot e^{-t / t_{\mathrm{ref}}} \cdot e^{-\mathrm{charge} / \mathrm{dose}_{\mathrm{ref}}} - \mathrm{alarm\_penalty} \cdot \mathrm{alarms} - \mathrm{attempt\_penalty} \cdot (\mathrm{attempt} - 1)
$$

Locked controls: same as practice.

## Source

Scrape 2026-12-14 · `.local/raw_challenges.md` (gitignored).
