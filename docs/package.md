# MaskDiff

Check COCO instance masks against exported YOLO segmentation polygons. A local audit highlights filled holes, lost pixels, split instances and moved boundaries, including changes hidden by a perfect foreground IoU.

## Install and run

Requires Python 3.11 or newer. Install from PyPI (the package name is `maskdiff-audit`, the command is `maskdiff`):

```sh
python -m pip install maskdiff-audit
maskdiff demo --open
```

On Windows, if `maskdiff` is not on your PATH, run `py -3.12 -m maskdiff demo --open` instead.

The synthetic demo has ten images, six with changes. Choose **IoU 1.00** to inspect a moved boundary. On a headless machine, omit `--open` and copy the saved HTML to a browser.

## Audit your labels

Run `maskdiff web` and visit http://127.0.0.1:8765/ on the same computer. Select the COCO instances JSON, the labels folder and optionally data.yaml. Review and confirm class indices. Use **Generate report**, then **Save HTML**.

For the terminal, run `maskdiff suggest --help` and `maskdiff compare --help`. Each comparison writes an offline HTML report, JSON and CSV. A completed audit may contain findings. Full-resolution counts use a fixed pixel-center rule that may differ from a trainer's rasterizer.

Python 3.11 or later. No source images, GPU or account required. Private reports contain paths and mask geometry. Review reports before sharing. MIT license.
