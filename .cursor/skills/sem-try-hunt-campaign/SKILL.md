---
name: sem-try-hunt-campaign
description: >-
  Runs a try-hunt sandbox or practice campaign: lock the task contract before
  the first acquire, class each trial, and stop a repeated measure once the
  accepted scatter is inside tolerance. Use for any try-hunt-* campaign.
  Locate tasks still walk the grid. Unetched zooms. Never opens scored hunt-*.
---

# Try-hunt campaign

Briefings: [`docs/campaigns/challenges/`](../../../docs/campaigns/challenges/). Index: [`index.md`](../../../docs/campaigns/challenges/index.md). Instrument: [sem-instrument-operate](../sem-instrument-operate/SKILL.md). Length: [sem-measure-error](../sem-measure-error/SKILL.md). Locate prompt: [sem-vision-prompt](../sem-vision-prompt/SKILL.md). Live burn: [sem-practice-burn](../sem-practice-burn/SKILL.md). Close-out: [sem-campaign-report](../sem-campaign-report/SKILL.md).

Never `Start` scored `hunt-*`. A scarce practice submit stays a human choice in the practice-burn skill. The unetched practice repeat below is the one campaign that submits its median once.

## Task contract

Read that task’s briefing before the first acquire and write the contract down:

| Field | Where it comes from |
| --- | --- |
| Kind | `locate` or `measure` |
| Unit and relative tolerance | the briefing’s answer table |
| Target class | the task cue (square, particle, crack, gap, taper) |
| Budget | practice is $1200\,\mathrm{s}$ / 420 actions / 3 attempts |
| Stage | unetched zooms, then one rotation hunt; every other task walks the grid |

Locate: `try-hunt-particle-find`, `try-hunt-pad-crack`, `try-hunt-track-crack`, `try-hunt-track-short`, `try-hunt-patch-etched`, `try-hunt-gap-particle`.

Measure: `try-hunt-particle-size` (diameter, metres, 4%), `try-hunt-patch-unetched` (length, metres, 3%), `try-hunt-cone-angle` (radians, 10%).

## Four outcomes

Class every finished trial as one of these. Only a new class may change the protocol. A repeat of a class already seen is recorded and the campaign continues.

- **Miss.** The search did not put the target class in frame. Resume. Do not retune focus, contrast, or the prompt, and do not tile the stage on an unetched miss.
- **Gate fail.** A number exists. It is not a measurement. Leave it out of any combined estimate.
- **Gate pass, far from the running median of accepted values.** The gate compared edge uncertainty with the span it just measured, so a sharp measurement of the wrong object can pass. Leave it out of the estimate.
- **Gate pass, with the cluster.** This is a measurement.

## When to stop

A repeated measure sandbox stops once about 30 accepted lengths have a sample standard deviation well inside that task’s relative tolerance. More trials confirm the same median. They do not buy a better size.

A live practice try is one hunt, then the accept rule, then a human if the next action is a scarce submit. It is not a hundreds-of-trials series. The unetched practice repeat is the exception below.

## Unetched practice repeat

`try-hunt-patch-unetched` practice, when this campaign is in flight, is unattended. It opens one new run, repeats until about 80% of that run's server clock, posts the operator-status line after each hunt, and submits the median of this run's accepted cluster once. Practice score stays 0. `correct` and `reason` are the judgment. A resume of an open try can spend the actions still left only while `time_used` is inside the time budget. On this challenge `timing` is `wall`, so `time_used` matches wall time. A write after that cap returns 409 and ends the run; the actions still listed cannot be used. `sim_used` is instrument time and is not that cap. One adversity pose starts a new run. A hunt that frames the square stays on that stage: one more zoom when the fill is outside half the width, and one more scan-rotation set when the edge scatter is outside the allowance. A search miss draws the next pose. The square path does not turn the specimen. The status line carries the gate reason, and a miss is not counted as a gate fail. A new problem and the change that follows go into the lab note. The locate prompt is unchanged. A scarce submit on any other task stays a human choice.

## Etched locate

`try-hunt-patch-etched` is locate. The answer is the stage $(x, y)$ that places the hole at the image centre, within $3\,\mu\mathrm{m}$. The hole is the square where both the film and the pillars are missing. The target stays in view, at least 15 px across, and sharp. It is not a length, and it is not the bright pillar mass or a flat film patch with no hole.

The centre error is the hole's distance from the image centre on the frame just acquired. Arriving at the commanded stage is not that error. One correction slew stays on that stage. If the centre frame leaves the hole off the field centre, stop the process. Do not confirm a zoom.

Before the grid, once, on whatever is already in the field: brightness and contrast until the frame is not black or white, then coarse focus. Stigmation stays where recovery left it during that focus. If `apX` and `apY` are in the schema and a focus rock slides the frame by 3 px or more, step one aperture axis at a time. No slide, or no schema range: leave the aperture. Do not repeat that column work on every cell. Dwell stays the search dwell. A survey keep is provisional. Raise magnification only until the square is at least 15 px across and the pillar texture is in that frame. That raise is not a half-width zoom. Read the tighter frame again. Keep the cell only when the hole is still the box: bare substrate against the textured field. Dust on top of the pattern is a miss, and so is a bright film patch with no hole. A failed check draws the next cell. When the hole is inside $3\,\mu\mathrm{m}$ and at least 15 px, fine-focus with stigmation held, then stigmation X, then stigmation Y, then one focus touch. One more X-then-Y pass only if that frame is still streaked. Measure the offset again. One more slew if that offset is outside $3\,\mu\mathrm{m}$, then stop.

Search walks the stage grid. A miss draws the next cell. A framed hole stays on that stage. Do not turn the specimen. Do not raise dwell to $5\,\mu\mathrm{s}$.

Sandbox GO is two gate-pass centres on one seed, separated by at most $1.5\,\mu\mathrm{m}$, plus one fresh seed that either passes or misses cleanly. Centres from different seeds are not pooled. A dry-run is not GO. No `Client.start` until that campaign report exists.

Practice, when this campaign is in flight, is one start and no restart. The clock is twin `wall_used` / `time_used`. `sim_used` does not authorize a write. Exploration stops at $600\,\mathrm{s}$ and 210 actions. A gate pass submits $(x, y)$ once. A framed gate fail, or a miss, gets one correction in the remaining half, and only while that hunt would finish under $1200\,\mathrm{s}$. A write at or past $1200\,\mathrm{s}$ is not sent. The status line carries the gate reason. A miss is not a gate fail.

## How to quote a size

Quote the median of the accepted lengths. Quote their sample standard deviation as the error on the next trial. Quote the standard error of the mean only for the combined value.

The sample standard deviation of every returned length is the spread of mistakes. On the unetched sandbox seed 237297 that spread was $1.68\times10^{-4}\,\mathrm{m}$ across 218 lengths. The 159 accepted lengths had median $5.995\times10^{-5}\,\mathrm{m}$, single-trial scatter $1.7\times10^{-7}\,\mathrm{m}$, and a standard error of $1.3\times10^{-8}\,\mathrm{m}$. That median is this seed’s repeatability. It is not a prior for the next specimen and not a twin grade.

Hour 1 of that series already had the same median and the same scatter from 35 accepted lengths.
