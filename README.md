# MaskDiff

**English** · [简体中文](docs/quickstart-zh.md)

[![Checks](https://github.com/666PinChew/maskdiff-audit/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/666PinChew/maskdiff-audit/actions/workflows/checks.yml) [![PyPI](https://img.shields.io/pypi/v/maskdiff-audit)](https://pypi.org/project/maskdiff-audit/) [![Python](https://img.shields.io/badge/python-%3E%3D3.11-blue)](https://pypi.org/project/maskdiff-audit/) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Check what changed when you exported COCO instance masks to YOLO polygons.** Run a local comparison before training and send a teammate one interactive HTML file. No source photos, model, GPU or account required.

[Try the demo](#try-the-demo) · [Install from PyPI](#install-from-pypi) · [30-second video](docs/assets/walkthrough.mp4) · [Report screenshot](docs/assets/report.png) · [Real-data study](docs/field-study.md) · [中文上手](docs/quickstart-zh.md)

![A synthetic COCO flange has nine holes. The exported YOLO polygon covers all nine. The overlay highlights 29,200 added pixels inside the original holes.](docs/assets/overview.gif)

## Try the demo

**No installation needed.** Use **Code → Download ZIP**, extract it and open [examples/demo/report.html](examples/demo/report.html) in a browser with JavaScript enabled. On GitHub, you can also use **Download raw file** on that file. The GitHub source viewer shows the HTML as text.

Select **IoU 1.00**. Both masks cover exactly the same pixels, and both contain two instances. Switch between **COCO** and **YOLO** to see the moving divider. **Overlay** shows the two positions together.

| Try another case | What to check |
| --- | --- |
| **Filled holes** | The instance count stays at one. The orange overlay shows 29,200 added pixels inside the nine original holes. |
| **200 pixels** | A 20 × 10 opening disappears. Verify the mask IoU by hand with 800 / 1,000. |
| **One pixel** | Zoom into the blue corner to find one lost pixel. |

The demo uses [ten synthetic examples](examples/README.md). Six change and four stay identical. Use **Measurements & source records** to find the source annotation IDs and YOLO line numbers.

## Install from PyPI

Requires Python 3.11 or newer. The package installs a command named `maskdiff`:

```sh
python -m pip install maskdiff-audit
maskdiff demo --open
```

On Windows, if `maskdiff` is not on your PATH, run `py -3.12 -m maskdiff demo --open` instead.

## Run locally

From the extracted project folder, use Python 3.11 or newer. The first install needs access to Python packages. These commands install the source tree in its own environment.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\maskdiff.exe demo --open
```

**Linux or macOS**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/maskdiff demo --open
```

Expect `10 compared | 6 changed | 0 invalid | 0 unmatched`. The terminal prints the saved report path. Rerunning the demo chooses a fresh folder. Omit `--open` on a headless machine.

## Check your own export

1. Start the local app. If you installed from PyPI, run `maskdiff web` (on Windows, `py -3.12 -m maskdiff web` also works). If you used the source `.venv` install below, run `.\.venv\Scripts\maskdiff.exe web` on Windows or `.venv/bin/maskdiff web` on Linux or macOS. Open [127.0.0.1:8765](http://127.0.0.1:8765/).
2. Select your COCO instances JSON and YOLO **labels folder**. If the JSON says `train/part.png`, that folder should contain `train/part.txt`. Add `data.yaml` if available.
3. Click **Review class mapping**. Check the path count and each class index. Confirm the mapping, then select **Generate report**. For a dry run, use [the sample inputs](examples/demo/input) from this GitHub repository (included in Code → Download ZIP and in the Release source archive).
4. Start with invalid inputs, then try **IoU 1 + change** to catch structural changes that a coverage score misses. Use **Save HTML** before closing the tab. Stop the server with Ctrl+C.

**Prefer the terminal?** Run this from the root of the extracted source archive with the bundled sample mapping:

```sh
maskdiff compare --coco examples/demo/input/coco.json --labels examples/demo/input/labels --mapping examples/demo/input/mapping.json --out first-audit
```

The output contains `report.html`, `metrics.json` and `metrics.csv`. For your own dataset, save a mapping in the web app or run [`maskdiff suggest`](docs/cli.md). Exit code 0 means the audit completed, even if masks changed. Code 2 means some input could not be compared.

## What the numbers mean

MaskDiff compares coverage, internal edges, grouping, overlaps and holes by image and class without pairing instance IDs. It reads COCO polygons and RLE, plus one normalized YOLO polygon per line. Detection boxes alone are insufficient. Metrics use full resolution. The default report embeds up to 20 previews, each focused on one class.

A change can be an expected conversion effect. The [pixel-center rule](docs/audit-rules.md) gives a reproducible comparison. Your trainer may rasterize polygons differently.

We checked **746 public images** from COCO, TACO and Penn-Fudan with Ultralytics and Supervision. A separate reference implementation agreed on 1,170 changed and 310 unchanged image–export pairs. Twelve more pairs were unscored. The [study](docs/field-study.md) explains the exclusions, holdout and limits of these results.

**Before sharing** · Private reports contain paths, class names and mask shapes. `--share --no-shapes` removes source records and previews. Counts and dimensions may still be sensitive. Review [privacy guidance](SECURITY.md) before sending files.

[CLI and troubleshooting](docs/cli.md) · [Release checks](docs/release.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
