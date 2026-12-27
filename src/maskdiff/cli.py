"""Command-line entry and failure semantics."""

from __future__ import annotations

import argparse
import sys
import tempfile
import webbrowser
from pathlib import Path

from . import __version__
from .analysis import analyze
from .geometry import Invalid
from .inputs import ConfigError, canonical, labels_on_disk, loads, read_names, suggestion, textfile
from .report import bundle
from .sample import materialize, sample


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ConfigError(message + " (try maskdiff --help)")


def parser() -> Parser:
    p = Parser(
        prog="maskdiff",
        description="Audit a COCO to YOLO segmentation export locally.",
        epilog="Try it first with 'maskdiff demo --open'. No dataset or images needed.",
    )
    p.add_argument("--version", action="version", version=__version__)
    subs = p.add_subparsers(dest="action", required=True)
    check = subs.add_parser("compare", help="Audit an export using a confirmed map")
    suggest = subs.add_parser("suggest", help="Draft a category mapping for review")
    for target in (check, suggest):
        target.add_argument("--coco", required=True, type=Path)
        target.add_argument("--yaml", type=Path, help="Optional data.yaml, only names are read")
    check.add_argument("--labels", required=True, type=Path)
    check.add_argument("--mapping", required=True, type=Path)
    suggest.add_argument("--out", required=True, type=Path, help="New JSON file")
    demo = subs.add_parser("demo", help="Write the local demo and its inputs")
    for target in (check, demo):
        target.add_argument(
            "--out", type=Path, default=None, help="New directory (default: maskdiff-output)"
        )
        target.add_argument("--limit", type=int, default=20, help="Previews, 0 to 50")
        target.add_argument("--hole-min", type=int, default=4, help="Small-hole cutoff in pixels")
        target.add_argument(
            "--share", action="store_true", help="Write a pseudonymous copy without source records"
        )
        target.add_argument("--no-shapes", action="store_true", help="Omit all previews")
        target.add_argument(
            "--open", action="store_true", help="Open the saved report in your default browser"
        )
    web = subs.add_parser("web", help="Start the local review application")
    web.add_argument("--port", type=int, default=8765)
    return p


def _run(args):
    if args.action == "web":
        if not 1 <= args.port <= 65535:
            raise ConfigError("Invalid TCP port")
        import uvicorn

        from .web import app

        print(f"Open http://127.0.0.1:{args.port} in your browser", flush=True)
        try:
            uvicorn.run(
                app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False
            )
        except SystemExit as exc:
            return 3 if exc.code else 0
        return 0
    dest = (args.out or Path("maskdiff-output")).absolute()
    if args.action == "demo" and args.out is None:
        suffix = 1
        while dest.exists() or dest.is_symlink():
            suffix += 1
            dest = dest.with_name(f"maskdiff-output-{suffix}")
    if dest.exists() or dest.is_symlink():
        raise ConfigError(
            "Choose a new output path. Existing files and folders are never overwritten."
        )
    dest = dest.resolve()
    if args.action == "demo":
        data, files, config = sample()
        names = {}
    else:
        if not args.coco.is_file() or (args.yaml and not args.yaml.is_file()):
            raise ConfigError("Check --coco and --yaml file paths")
        data = loads(textfile(args.coco))
        names = read_names(textfile(args.yaml) if args.yaml else None)
        if args.action == "suggest":
            draft = suggestion(data, names)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                out.write(canonical(draft))
            print("Review all class numbers and set confirmed to true in", dest)
            return 0
        if not args.mapping.is_file() or dest.is_relative_to(args.labels.resolve()):
            raise ConfigError("Check the mapping path and choose output outside the label tree")
        try:
            config = loads(textfile(args.mapping))
        except Invalid as exc:
            raise ConfigError("Malformed mapping") from exc
        files = labels_on_disk(args.labels)
    audit = analyze(
        data,
        files,
        config,
        names=names,
        limit=0 if args.no_shapes else args.limit,
        threshold=args.hole_min,
    )
    results = bundle(audit, shared=args.share, demo=args.action == "demo")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Prepare everything in a new sibling first. Expose a report only after all files exist.
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".maskdiff-") as temp:
        folder = Path(temp) / "result"
        folder.mkdir()
        for name, body in results.items():
            (folder / name).write_bytes(body)
        if args.action == "demo" and not args.share:
            materialize(folder / "input")
        if dest.exists():
            raise ConfigError("Destination already in use")
        folder.rename(dest)
    stats = audit.metrics["totals"]
    print(
        f"{stats['compared']} compared | {stats['changed']} changed | {stats['invalid']} invalid | {len(audit.metrics['extra_labels'])} unmatched"
    )
    if not args.share:
        impacts = sorted(
            (
                (row["added_in_void"], im["path"], row)
                for im in audit.metrics["images"]
                for row in im["groups"]
                if row["added_in_void"]
            ),
            key=lambda item: (-item[0], item[1], int(item[2]["class_id"])),
        )
        for pixels, name, row in impacts[:3]:
            print(
                f"  {name} | class {row['class_id']} | +{pixels} px in holes | IoU {row['inter']}/{row['union']}"
            )
    print("Report:", dest / "report.html")
    if args.open:
        try:
            opened = webbrowser.open((dest / "report.html").as_uri())
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            print("Browser unavailable. Open the saved report.html manually.", file=sys.stderr)
    return audit.code


def main(argv: list[str] | None = None) -> int:
    try:
        return _run(parser().parse_args(argv))
    except ConfigError as exc:
        print("Usage:", exc, file=sys.stderr)
        return 1
    except Invalid as exc:
        print("Invalid input:", exc, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    except OSError as exc:
        print("I/O failure:", exc, file=sys.stderr)
        return 3
    except Exception as exc:
        print(f"Processing failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3
