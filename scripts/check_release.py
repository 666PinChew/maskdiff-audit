"""Check the built archives without extracting them or publishing anything."""

from __future__ import annotations

import re
import tarfile
from email.parser import BytesParser
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from maskdiff import __version__
from maskdiff.sample import materialize

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/demo"


def check_links(article: Path) -> None:
    for link in re.findall(r"\]\(([^)\s]+)\)", article.read_text("utf-8")):
        if link.startswith(("https://", "http://", "mailto:", "#")):
            continue
        target = (article.parent / link.split("#")[0]).resolve()
        if not target.is_relative_to(ROOT) or not target.exists():
            raise ValueError(f"Unresolved link in {article.name}: {link}")


def demo_files() -> set[str]:
    expected = {"report.html", "metrics.json", "metrics.csv"}
    with TemporaryDirectory() as temp:
        path = Path(temp) / "input"
        materialize(path)
        for file in path.rglob("*"):
            if file.is_file():
                name = file.relative_to(temp).as_posix()
                if file.read_bytes() != (DEMO / name).read_bytes():
                    raise ValueError(f"Unexpected sample data in {name}")
                expected.add(name)
    return {"examples/demo/" + name for name in expected}


def main() -> None:
    base = ROOT / "dist" / f"maskdiff_audit-{__version__}"
    license_text = (ROOT / "LICENSE").read_text("utf-8").strip()
    with ZipFile(str(base) + "-py3-none-any.whl") as wheel:
        if wheel.testzip():
            raise ValueError("Wheel failed its integrity check")
        files = set(wheel.namelist())
        metadata = base.name + ".dist-info/"
        info = BytesParser().parsebytes(wheel.read(metadata + "METADATA"))
        if info["License-Expression"] != "MIT" or info["Version"] != __version__:
            raise ValueError("Wheel metadata does not match the project")
        for name in [metadata + "licenses/LICENSE", "maskdiff/assets/license.txt"]:
            if wheel.read(name).decode("utf8").strip() != license_text:
                raise ValueError(f"License differs in {name}")
        assets = {"home.html", "home.js", "report.html", "report.js", "style.css", "license.txt"}
        expected = {"maskdiff/assets/" + name for name in assets}
        expected.update("maskdiff/" + p.name for p in (ROOT / "src/maskdiff").glob("*.py"))
        if {n for n in files if not n.startswith(metadata)} != expected:
            raise ValueError("Unexpected or missing wheel payload")
        for name in expected:
            if wheel.read(name) != (ROOT / "src" / name).read_bytes():
                raise ValueError(f"Stale build in wheel: {name}")

    with tarfile.open(str(base) + ".tar.gz") as source:
        paths = set()
        for entry in source:
            path = PurePosixPath(entry.name)
            if entry.isdir():
                continue
            if not entry.isfile() or ".." in path.parts or path.parts[0] != base.name:
                raise ValueError(f"Unexpected source entry: {path}")
            name = path.relative_to(base.name).as_posix()
            if (
                path.parts[1]
                not in {
                    "docs",
                    "scripts",
                    "src",
                    "tests",
                    "examples",
                    "LICENSE",
                    "CONTRIBUTING.md",
                    "README.md",
                    "SECURITY.md",
                    "MANIFEST.in",
                    "PKG-INFO",
                    "setup.cfg",
                    "pyproject.toml",
                }
                or "__pycache__" in path.parts
            ):
                raise ValueError(f"Unexpected source path: {name}")
            paths.add(name)
        if {n for n in paths if n.startswith("examples/")} != demo_files() | {"examples/README.md"}:
            raise ValueError("Only the synthetic examples may be distributed")
        articles = [
            ROOT / n for n in ["README.md", "CONTRIBUTING.md", "SECURITY.md", "examples/README.md"]
        ]
        articles.extend((ROOT / "docs").glob("*.md"))
        for article in articles:
            check_links(article)
        required = {p.relative_to(ROOT).as_posix() for p in articles}
        required.update("src/" + name for name in expected)
        required.update(
            "docs/assets/" + name
            for name in ["overview.gif", "report.png", "social-preview.png", "walkthrough.mp4"]
        )
        required.update({"LICENSE", "scripts/check_release.py", "tests/test_release.py"})
        if missing := required - paths:
            raise ValueError(f"Missing from source distribution: {sorted(missing)}")
    print(
        f"Verified {__version__}: {len(files)} wheel entries, {len(paths)} source files, {len(articles)} documents."
    )


if __name__ == "__main__":
    main()
