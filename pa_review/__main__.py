"""Command line: ``python -m pa_review <folder> [--out FILE] [--strict-schema] [--mode auto|rules|llm]``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pa_review.config import Settings
from pa_review.errors import PAReviewError
from pa_review.pipeline import run_folder


def _stderr_progress(message: str) -> None:
    print(f"[pa_review] {message}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """Run the review; exit code 0 for APPROVE and MANUAL_REVIEW alike, 1 on errors."""
    parser = argparse.ArgumentParser(prog="pa_review", description="Prior-authorization AI review")
    parser.add_argument("folder", type=Path, help="folder with the case PDFs")
    parser.add_argument("--out", type=Path, help="write the JSON result to this file")
    parser.add_argument("--strict-schema", action="store_true", help="omit the extra 'audit' object")
    parser.add_argument("--verbose", action="store_true", help="print progress messages to stderr")
    parser.add_argument("--mode", choices=["auto", "rules", "llm"], default="auto")
    args = parser.parse_args(argv)
    try:
        result = run_folder(
            args.folder,
            Settings.from_env(),
            args.mode,
            include_audit=not args.strict_schema,
            on_progress=_stderr_progress if args.verbose else None,
        )
    except PAReviewError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
