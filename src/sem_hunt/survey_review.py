"""Compatibility shim: survey review is now plaintext ``report.md``.

Interactive ``review.html`` is retired. Prefer ``sem_hunt.report`` /
``python -m sem_hunt.report``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sem_hunt.report import main as report_main
from sem_hunt.report import write_survey_report


def build_review_html(run_dir: Path | str) -> Path:
    """Deprecated alias: write ``report.md`` (no HTML)."""
    return write_survey_report(run_dir)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-survey-review",
        description=(
            "Regenerate report.md for a survey run (review.html is retired). "
            "Prefer: python -m sem_hunt.report"
        ),
    )
    p.add_argument(
        "run_dir",
        type=Path,
        help="Survey artifact directory containing map.json (and tiles/).",
    )
    p.add_argument(
        "--rebuild-overview",
        action="store_true",
        help="Rebuild overview.png from hires (else overview) tiles with SEM stage flip.",
    )
    p.add_argument(
        "--overview-phase",
        default="hires",
        help="Tile phase for --rebuild-overview (default hires; use overview to force).",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    """Delegate to ``sem_hunt.report`` with survey-oriented argv shape."""
    args = build_parser().parse_args(argv)
    cmd = [str(args.run_dir)]
        if args.rebuild_overview:
        cmd.append("--rebuild-overview")
        cmd.extend(["--overview-phase", str(args.overview_phase)])
    return report_main(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
