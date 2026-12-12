"""Puts two or more evaluation reports side by side, e.g. the base checkpoint and a fine-tuned one."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from finetune import metrics


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="finetune compare", description=__doc__.splitlines()[0]
    )
    ap.add_argument(
        "names", nargs="+", help="report names under --eval, e.g. base my-run"
    )
    ap.add_argument(
        "--eval",
        type=Path,
        default=Path("target/finetune/eval"),
        help="evaluation reports directory",
    )
    args = ap.parse_args(argv)
    if len(args.names) < 2:
        ap.error("give at least two report names")

    reports = {
        n: json.loads((args.eval / n / "report.json").read_text(encoding="utf-8"))
        for n in args.names
    }
    text = metrics.compare_markdown(reports)
    out = args.eval / ("compare-" + "-vs-".join(args.names) + ".md")
    out.write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"Written to {out}")
    return 0
