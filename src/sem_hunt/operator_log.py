"""Plain-language log and yes/no gates for an operator-in-the-loop run.

The JSONL trace stays the machine record. This file is the one a person reads.
Every capture names the pipeline it is for and waits for the word ``yes``
before the next instrument step. A vision call waits again, before the send
and after the response. Anything else raises :class:`OperatorStop`, which is
not a ``RuntimeError`` and so does not look like a soft search miss.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence, TextIO

import numpy as np

from sem_hunt.imaging import save_png16
from sem_hunt.vision_detect import VisionHit


class OperatorStop(Exception):
    """The operator did not type ``yes``. Leave the challenge session open."""


# What the frame is for. The phase name stays in the log; this is the pipeline.
_PIPELINE_PURPOSE: dict[str, str] = {
    "adversity-record": "challenge-like start, before recovery. Not used to search or measure.",
    "survey": "recovered column at search magnification. Plans the coarse grid. Not sent to vision.",
    "coarse-search": "search tile, focused and denoised locally. This is the frame sent to vision.",
    "wide-search": "widest field at this stage. Focused and denoised locally, then sent to vision. The stage stays put.",
    "zoom-search": "same stage, higher magnification, after the wide field saw an unresolved target.",
    "denoise": "median stack for the vision frame. Not a focus decision.",
    "coarse-zoom": "after the slew. Edge fit of the square at search magnification.",
    "centre": "centre the kept feature.",
    "mid-zoom": (
        "frame the square at about half the width, with film on every edge. "
        "A yes fits it. Another zoom happens only if the square is still well "
        "off that size."
    ),
    "fine-zoom": (
        "bring the square to about half the width, with film on every edge. "
        "This does not fill the frame."
    ),
    "context": (
        "centered on the candidate and zoomed out, then focused and denoised. "
        "The vision model decides whether this is the film square. A rejection "
        "continues the hunt. An acceptance zooms to half the width and measures."
    ),
    "contrast": "local contrast score. Not sent to vision.",
    "focus": "sharpness score. Not a length.",
    "repeat": (
        "one of three repeats at the measure pose. Logged, not sent alone."
    ),
    "rot-search": (
        "one turn of the specimen at a fixed stage. A single-axis hunt. Not a slew."
    ),
    "measure": (
        "three fine-zoom repeats of the same field, sent together with the measure prompt. "
        "Not a median stack."
    ),
    "close-out": "end pose after the hunt.",
}


def pipeline_for_phase(phase: str) -> str:
    """Map a hunt phase name to the pipeline that frame feeds."""
    if phase == "adversity":
        return "adversity-record"
    if phase == "start":
        return "survey"
    if phase.startswith("coarse-cell"):
        return "coarse-search"
    if phase in _PIPELINE_PURPOSE:
        return phase
    return phase


def _num(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return "na" if value is None else str(value)
    if isinstance(value, (int, float)):
        return f"{float(value):.6g}"
    return str(value)


def _pick(readouts: Mapping[str, Any], controls: Mapping[str, Any], key: str) -> str:
    if key in readouts and readouts[key] is not None:
        return _num(readouts[key])
    if key in controls and controls[key] is not None:
        return _num(controls[key])
    return "na"


class OperatorLog:
    """One flushed line per action, plus the two vision confirmations."""

    def __init__(
        self,
        path: Path | str,
        *,
        answers: Sequence[str] | None = None,
        stream: TextIO | None = None,
        model: str = "",
        append: bool = False,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not append:
            self.path.write_text("", encoding="utf-8")
        self._answers: list[str] | None = None if answers is None else list(answers)
        self._stream = stream if stream is not None else sys.stderr
        self.model = model
        self.phase = "start"
        self.frame_name: str | None = None
        self.pipeline = pipeline_for_phase("start")
        self.last_png: Path | None = None
        self.last_settings = ""
        self.sends = 0

    def arm(self, phase: str, frame_name: str | None = None, pipeline: str | None = None) -> None:
        self.phase = phase
        self.frame_name = frame_name
        self.pipeline = pipeline or pipeline_for_phase(phase)

    def write(self, verb: str, phase: str, rest: str = "") -> None:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = f"{stamp} {verb} {phase}"
        if rest:
            line = f"{line} {rest}"
        with self.path.open("a", encoding="utf-8", buffering=1) as fh:
            fh.write(line + "\n")
            fh.flush()
        print(line, file=self._stream, flush=True)

    def log_acquire(
        self,
        gray: np.ndarray,
        readouts: Mapping[str, Any],
        controls: Mapping[str, Any],
        png: Path | None,
    ) -> None:
        arr = np.asarray(gray)
        counts = (
            f"min={int(np.min(arr))} p50={int(np.percentile(arr, 50))} max={int(np.max(arr))}"
            if arr.size
            else "min=na p50=na max=na"
        )
        png_s = str(png) if png is not None else "na"
        fields = " ".join(
            [
                f"detector={_pick(readouts, controls, 'detector')}",
                f"mag={_pick(readouts, controls, 'mag')}",
                f"dwell={_pick(readouts, controls, 'dwell')}",
                f"contrast={_pick(readouts, controls, 'contrast')}",
                f"brightness={_pick(readouts, controls, 'brightness')}",
                f"focus={_pick(readouts, controls, 'focus')}",
                f"stigX={_pick(readouts, controls, 'stigX')}",
                f"stigY={_pick(readouts, controls, 'stigY')}",
                f"stageX={_pick(readouts, controls, 'stageX')}",
                f"stageY={_pick(readouts, controls, 'stageY')}",
                f"hv={_pick(readouts, controls, 'hv')}",
                f"pixel={_pick(readouts, controls, 'pixel')}",
                f"hfw={_pick(readouts, controls, 'hfw')}",
                f"png={png_s}",
                f"counts {counts}",
            ]
        )
        self.last_png = png
        self.last_settings = fields
        self.write("acquire", self.phase, f"pipeline={self.pipeline} {fields}")
        # Focus and the denoise stack are local. Only the prepared frame waits.
        if self.pipeline in {"focus", "denoise", "contrast", "repeat", "rot-search"}:
            return
        self.confirm_capture()

    def confirm_capture(self) -> None:
        """Show this frame and the pipeline it feeds. Continue only on ``yes``."""
        purpose = _PIPELINE_PURPOSE.get(self.pipeline, self.pipeline)
        png_s = str(self.last_png) if self.last_png is not None else "na"
        block = "\n".join(
            [
                f"capture {self.phase}",
                f"pipeline={self.pipeline}",
                f"purpose={purpose}",
                f"png={png_s}",
                self.last_settings or "settings=na",
            ]
        )
        print(block, file=self._stream, flush=True)
        if not self._yes():
            raise OperatorStop("capture")
        self.write("capture", self.phase, f"confirmed pipeline={self.pipeline} png={png_s}")

    def confirm_frames(self, pngs: list[Path]) -> None:
        """Show the repeats that will be sent together. Continue only on ``yes``."""
        purpose = _PIPELINE_PURPOSE.get(self.pipeline, self.pipeline)
        lines = [
            f"capture {self.phase}",
            f"pipeline={self.pipeline}",
            f"purpose={purpose}",
            *[f"png={path}" for path in pngs],
            self.last_settings or "settings=na",
        ]
        print("\n".join(lines), file=self._stream, flush=True)
        if not self._yes():
            raise OperatorStop("capture")
        shown = " ".join(str(path) for path in pngs)
        self.write("capture", self.phase, f"confirmed pipeline={self.pipeline} pngs={shown}")

    def confirm_request(self, *, system: str, user: str, model: str) -> None:
        """Print the prompt that would be sent. Continue only on ``yes``."""
        self.model = model or self.model
        png = self.last_png
        prompt_path: Path | None = None
        if png is not None:
            prompt_path = png.with_name(f"{png.stem}_prompt.txt")
            prompt_path.write_text(f"{system}\n\n{user}\n", encoding="utf-8")
        png_s = str(png) if png is not None else "na"
        prompt_s = str(prompt_path) if prompt_path is not None else "na"
        block = "\n".join(
            [
                f"vision-request {self.phase}",
                f"png={png_s}",
                self.last_settings or "settings=na",
                "----- prompt -----",
                system,
                "",
                user,
                "----- end prompt -----",
            ]
        )
        print(block, file=self._stream, flush=True)
        if not self._yes():
            raise OperatorStop("before-send")
        self.sends += 1
        self.write(
            "vision-request",
            self.phase,
            f"confirmed png={png_s} prompt={prompt_s}",
        )

    def confirm_context(
        self,
        *,
        keep: bool,
        note: str,
        raw_path: Path | None,
    ) -> None:
        """Print a context judgment. ``yes`` accepts it and continues."""
        nxt = (
            "a yes zooms to half the width and measures"
            if keep
            else "a yes continues the hunt"
        )
        block = "\n".join(
            [
                f"vision-response {self.phase}",
                f"raw={raw_path or 'na'}",
                f"keep={str(keep).lower()} {nxt}",
                f"note={note or 'na'}",
            ]
        )
        print(block, file=self._stream, flush=True)
        if not self._yes():
            raise OperatorStop("after-response")
        self.write(
            "vision-response",
            self.phase,
            f"confirmed keep={str(keep).lower()} raw={raw_path or 'na'}",
        )

    def confirm_length(
        self,
        *,
        edge_u0: float,
        edge_u1: float,
        error_px: float,
        value_m: float,
        error_m: float,
        raw_path: Path | None,
    ) -> None:
        """Print a vision length. Continue only on ``yes``."""
        block = "\n".join(
            [
                f"vision-response {self.phase}",
                f"raw={raw_path or 'na'}",
                f"edge_u0={edge_u0:.4g} edge_u1={edge_u1:.4g} error_px={error_px:.4g}",
                f"value_m={value_m:.6e} error_m={error_m:.6e}",
            ]
        )
        print(block, file=self._stream, flush=True)
        if not self._yes():
            raise OperatorStop("after-response")
        self.write(
            "vision-response",
            self.phase,
            f"confirmed edge_u0={edge_u0:.4g} edge_u1={edge_u1:.4g} "
            f"value_m={value_m:.6e} error_m={error_m:.6e} raw={raw_path or 'na'}",
        )

    def confirm_response(
        self,
        hits: Sequence[VisionHit],
        *,
        raw_path: Path | None,
    ) -> None:
        """Print the detections. Continue only on ``yes``, before any keep or slew."""
        lines = [f"vision-response {self.phase}", f"raw={raw_path or 'na'}"]
        if not hits:
            lines.append("detections=0")
        for hit in hits:
            lines.append(
                " ".join(
                    [
                        f"u={hit.u}",
                        f"v={hit.v}",
                        f"radius_px={hit.radius_px}",
                        f"object_class={hit.object_class}",
                        f"keep={hit.keep}",
                        f"confidence={hit.confidence}",
                        f"label={hit.label}",
                        f"note={hit.note}",
                    ]
                )
            )
        print("\n".join(lines), file=self._stream, flush=True)
        if not self._yes():
            raise OperatorStop("after-response")
        self.write(
            "vision-response",
            self.phase,
            f"confirmed model={self.model or 'na'} hits={len(hits)} raw={raw_path or 'na'}",
        )

    def _yes(self) -> bool:
        print("operator confirm? type yes to continue:", file=self._stream, flush=True)
        if self._answers is not None:
            if not self._answers:
                answer = ""
            else:
                answer = self._answers.pop(0)
                print(answer, file=self._stream, flush=True)
        else:
            answer = sys.stdin.readline()
        return answer.strip().lower() == "yes"


class LoggingSession:
    """Log ``set`` and ``acquire`` around an existing session. Installed only for ``--operator``."""

    def __init__(self, inner: Any, log: OperatorLog, out_dir: Path | None) -> None:
        self._inner = inner
        self._log = log
        self._out_dir = Path(out_dir) if out_dir is not None else None
        self._n = 0

    def set(self, **controls: Any) -> None:
        rest = " ".join(f"{key}={_num(value)}" for key, value in controls.items())
        self._log.write("set", self._log.phase, rest)
        self._inner.set(**controls)

    def acquire(self) -> tuple[Any, Mapping[str, Any]]:
        frame, ro = self._inner.acquire()
        gray = np.asarray(frame)
        name = self._log.frame_name or f"acquire_{self._n:02d}.png"
        self._n += 1
        png: Path | None = None
        if self._out_dir is not None:
            png = self._out_dir / name
            png.parent.mkdir(parents=True, exist_ok=True)
            if not png.is_file():
                save_png16(png, gray)
        controls = self._inner.get_controls()
        self._log.log_acquire(gray, dict(ro), dict(controls), png)
        return frame, ro

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)
