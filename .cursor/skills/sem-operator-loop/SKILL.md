---
name: sem-operator-loop
description: >-
  Drives an --operator sandbox trial: chat gates, fifo yes, SIGTERM to keep
  the sandbox, and the plain-language log. Use when the operator is in the
  loop, a capture or vision prompt is waiting for yes, or a frame was
  rejected and the trial should continue. Never submits. Never opens scored
  hunt-*.
---

# Operator in the loop

Code: [`operator_log.py`](../../../src/sem_hunt/operator_log.py). Status lines: [sem-operator-status](../sem-operator-status/SKILL.md). Image and length rules: [sem-instrument-operate](../sem-instrument-operate/SKILL.md), [sem-measure-error](../sem-measure-error/SKILL.md).

The human is the operator. The agent never types yes or no on their behalf. `--operator` refuses submit, `--restart`, and `--engine vision` (practice exit 3). Never open scored `hunt-*`. Never print keys.

## Who answers

The process prints `operator confirm? type yes to continue:` on its own stderr. That prompt is not the operator's keyboard. Answer in chat. Write `yes` to the process stdin only after the operator says yes in chat.

Own the stdin fifo and start the process on it:

```bash
rm -f /tmp/sem-op-in && mkfifo /tmp/sem-op-in && exec 3<>/tmp/sem-op-in \
  && PYTHONUNBUFFERED=1 uv run python -m sem_hunt.sandbox_adversity ... <&3
echo yes > /tmp/sem-op-in
```

Before that echo, post the gate in chat: pipeline, PNG path or paths, detector, mag, dwell, contrast, brightness, focus, counts min/p50/max, and what yes does next. Stage X/Y stay in the acquire log. Do not paste them in chat or in the status line.

## What waits

| Pipeline | Wait |
| --- | --- |
| survey, wide-search, zoom-search, context, coarse-zoom, mid-zoom, fine-zoom | yes on that capture |
| measure | yes on `confirm_frames` (all repeat PNGs), then yes on the prompt, then yes on the length |
| focus, contrast, denoise, repeat | logged only. Not sent alone |

`confirm_request` names `last_png`. A three-frame measure still sends every repeat. Say that in the gate. The prompt file is written beside `last_png`.

A yes on a length records it (`proposed_length.json`, fit line `submit was not called`). It does not submit and it does not close the session.

## A rejected frame

Do not write `no`. `OperatorStop` on a sandbox run reaches `close()` and DELETEs the session.

An etched centre frame is rejected when the hole is not at the image centre. Stop there. Do not ask for a zoom. The locate answer is the stage position that centres the target; a matching stage command is not that check.

1. SIGTERM the python. SIGINT runs `finally` and deletes the sandbox.
2. `sessions()` is already a list of `Session` objects. Do not call `.json()`. Confirm the sandbox (`challenge is None`) is still listed. At most one sandbox. `GET /v1/sessions/{id}` is 405.
3. Fix, then continue with `OperatorLog(..., append=True)`. `append=False` truncates the log.
4. `LoggingSession.acquire` will not overwrite an existing PNG. Use a new name, or unlink first.

Never DELETE a challenge session. Never `give_up`. Close an orphan sandbox only when the trial is finished or the operator abandons it. An idle sandbox can disappear from the server; check `sessions()` before saying one is still open. A POST write `ReadTimeout` does not retry.

## Status line

Post the operator-status `line` on that skill's cadence. If search already kept a hit, a coarse `cell 1/9 · eta ~N min` is leftover grid time stretched by gate waits. Say that it is not the zoom plan.

Await a terminal token that is not already in the file (a new PNG name, `pipeline=measure`, `vision-response`). A second frame of the same pipeline reuses the old token.
