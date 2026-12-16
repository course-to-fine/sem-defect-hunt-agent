# Electrode gap

| | |
| --- | --- |
| **Practice** | open (use sparingly) |
| **Scored** | **FROZEN until Phase 4** |
| Practice ID | `try-hunt-gap-particle` |
| Scored ID (provisional) | `hunt-gap-particle` |
| UI title | Electrode gap |
| Kind | locate |

Index: [index.md](index.md).

## Task

Find the centre of a particle smaller than $1\,\mu\mathrm{m}$ in a gap between the fingers of the MEMS sensor. Report stage $x$ and $y$ in metres, within $0.45\,\mu\mathrm{m}$ of the centre. Keep the target in view, magnified and sharp.

Shared start conditions: stage off-centre, tilted, rotated; column misaligned; image out of focus; dust and other defects; automatic corrections off.

Practice only: $1200$ simulated seconds, $420$ actions, three answers per run. Restart for a new sample. Practice always gives zero points.

## Answer

| | |
| --- | --- |
| Mode | Locate — stage position $(x, y)$ that centres the target |
| Accepted when | within tolerance; target in FOV, $\geq 15$ px across, and sharp |
| Tolerance | $0.45\,\mu\mathrm{m}$ |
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

1. Sandbox adversity first (no `Client.start`): [sandbox-adversity.md](../sandbox-adversity.md). Default engine is staged-vision; `--engine vision` is frame-by-frame Claude locate (dry-run mock, no stack).
2. Live practice only in **Phase 3** (after Phase 2 `try-hunt-particle-find`); log burns in [attempt-ledger.md](attempt-ledger.md).
3. Live entrypoint (staged-vision; never `autoFocus`):

```bash
uv run python -m sem_hunt.practice --live --task try-hunt-gap-particle \
  --trace traces/phase3-live-gap-particle.jsonl \
  --out-dir traces/phase3-live-gap-particle
```

4. Never `Start` the scored twin until Phase 4.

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
