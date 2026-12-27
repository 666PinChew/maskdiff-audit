"""Run the installed CLI on the public field fixtures, one dataset at a time."""

import argparse
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(".local/real"))
    parser.add_argument("--run", default="rc1")
    parser.add_argument("--tool", choices=["ultra", "sv"], required=True)
    args = parser.parse_args()
    if not args.run.isalnum():
        parser.error("Use a simple alphanumeric run name")
    for key in ("coco", "coco-holdout", "penn", "taco", "taco-holdout"):
        folder = args.root / key
        dest = folder / (args.run + "-" + args.tool)
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "maskdiff",
                "compare",
                "--coco",
                str(folder / "source.json"),
                "--labels",
                str(folder / args.tool),
                "--mapping",
                str(folder / "map.json"),
                "--out",
                str(dest),
                "--limit",
                "5",
            ],
            check=False,
        )
        if result.returncode not in (0, 2) or not (dest / "metrics.json").is_file():
            raise SystemExit(f"Audit failed on {key}/{args.tool}")


if __name__ == "__main__":
    main()
