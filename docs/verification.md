# Historical verification record for 0.1.0rc1

For the latest checks, see the [RC2 release review](release.md).

See the [public data study](field-study.md) for two-exporter results, the 192-image holdout and the distinction between pixel changes and export defects.

The recorded checks were run locally. Runtime, memory and report size are observations on fixed examples. Production accuracy, adoption, hosted CI and other operating systems remain unverified.

## Results

| Check | Observed |
| --- | --- |
| Windows, Python 3.12.10 | 58 tests passed including three real Chromium tests. The wheel also installed in a clean runtime environment, passed `pip check` and loaded the home page and sample report. |
| Ubuntu 24.04 under WSL, Python 3.12.3 | 58 tests passed against the installed wheel including all three Chromium tests. |
| Command line, local form and offline report | Canonical JSON matched byte for byte. A saved HTML file was opened alone with the browser offline and the local service told to stop. Filtering, zoom, switching layers and downloads were exercised. |
| Windows and Linux | The same example produced identical JSON, including the preview order. |
| Browser directory selection | 1,001 real label files with nested Chinese paths and repeated basenames were read. The result matched the reference computation. A truncated request and a disconnected upload were tested separately. |
| Input validation and privacy | Cases include malformed RLE, ambiguous paths, broken rows, empty and missing files, crowd exclusion, rejected mappings, an embedded script string, CSV cell escaping, decoded shared layers and source fields. |
| Code quality | Ruff formatting and lint passed. Mypy checked nine package modules with checks inside untyped functions enabled. External libraries without type stubs are ignored. |
| Toolchain notes | The tested pycocotools / NumPy combination emits a copy-keyword deprecation warning. Starlette also warns about its test client's HTTP dependency. Both remain dependency follow-ups. |

Reference file SHA-256, `examples/demo/metrics.json`

```text
7dce35742b3bb791dd32d048949f79cce71c27bb7838cbd8f30c0895b5121386
```

### Hand-checkable regressions

| Fixture | Expected and observed |
| --- | --- |
| A 40 × 25 bitmap with a 20 × 10 hole compared with a solid bitmap | 800 / 1,000 and 200 newly covered hole pixels. Reverse comparison loses 200. |
| Dividing line x=5 to x=7 on a 10 × 10 foreground | 100 / 100, area L1 of 40, 20 changed internal edges |
| Same-class object already covers an original hole | Instance hole count falls from one to zero. Newly covered class pixels in the hole stay at zero. |
| Split open a 9 × 9 ring | Two foreground pixels lost, no added hole coverage |
| Group four separate corners by columns instead of rows | Only the composition signal changes |
| Four polygon strips forming a 5 × 5 frame | Nine hole pixels survive union. Nested solid polygons have zero hole pixels. |
| Swap class locations in three eligible images | Both directions flagged. One large outlier among five cannot trigger the batch hint. |
| Eight images with larger foreground out of ten | Larger-coverage hint. Another reverse example takes support below 80% and clears the hint. |

See [geometry](../tests/test_geometry.py), [analysis](../tests/test_audit.py), [delivery](../tests/test_delivery.py) and [browser](../tests/test_browser.py) tests for executable expectations.

## External exporter checks

The [fixture script](../scripts/export_fixtures.py) encodes four authored 64 × 64 polygons in both COCO and LabelMe. It was run with Supervision 0.34.2 using its pycocotools mask backend and YOLO export, and LabelMe2YOLO 0.4.0 using polygon export. These are real converters processing synthetic source data. The latter adds suffixes to filenames, so the script copies only the four known outputs under their original stems. MaskDiff never guesses names on a user's dataset.

| Polygon | Supervision inter / union | Added / lost | LabelMe2YOLO inter / union |
| --- | --- | --- | --- |
| Square | 2,209 / 2,304 | 0 / 95 | 2,304 / 2,304 |
| L shape | 999 / 1,080 | 0 / 81 | 1,080 / 1,080 |
| Quadrilateral | 1,505 / 1,592 | 1 / 86 | 1,591 / 1,591 |
| Triangle | 902 / 974 | 0 / 72 | 974 / 974 |

For the square, the source spans [8,56) on both axes. The mask-to-contour output places its far edge near 55, changing the width under center sampling from 48 to 47. The 95-pixel difference equals 48² − 47². This does not establish which representation a training pipeline will use. No measured false-positive rate can be inferred from four examples.

Use a separate activated environment for the export dependencies, then switch back to the MaskDiff environment for the comparisons.

```sh
python -m pip install supervision==0.34.2 labelme2yolo==0.4.0 pycocotools==2.0.11 opencv-python-headless==5.1.0.95
python scripts/export_fixtures.py lab
# Run the following two commands with MaskDiff installed.
maskdiff compare --coco lab/coco.json --labels lab/supervision --mapping lab/map.json --out lab/audit-sv
maskdiff compare --coco lab/coco.json --labels lab/labelme-aligned --mapping lab/map.json --out lab/audit-lm
```

The optional [OpenCV comparison](../scripts/opencv_baseline.py) used OpenCV 5.1.0, integer coordinates, LINE_8 and shift 0. For the square, OpenCV produced 2,401 pixels, MaskDiff 2,304 and the XOR contained 97 pixels. OpenCV is excluded from the core runtime.

## Performance and output size

Windows, Intel Core i9-14900HX, Python 3.12.10, one run per case. [measure.py](../scripts/measure.py) launches a fresh CLI process for each fixture and samples the process tree's RSS approximately every 10 ms. Measurements include interpreter startup and disk I/O. Sampling may miss short spikes and shared pages can be counted twice.

| Case | Seconds | Peak MiB | HTML bytes | JSON bytes |
| --- | ---: | ---: | ---: | ---: |
| 1,001 labels on 8 × 8 grids | 3.073 | 72.4 | 1,414,652 | 927,044 |
| 4,096 × 4,096 foreground | 1.728 | 343.8 | 42,568 | 1,902 |
| 2,048 × 2,048 sawtooth contour | 2.053 | 145.8 | 42,092 | 1,925 |
| 20 previews, two copies of the example set | 0.956 | 70.3 | 238,492 | 21,896 |

For 20 previews the viewer occupied 34,752 bytes and encoded layers 170,648 bytes. Before the outer encoding, SVG paths used 86,372 characters and PNG Base64 strings used 38,752. The 400,000-byte sample target was met. A large batch's full metrics alone can exceed that target. The viewer does not silently discard measurements to fit a size limit.

```sh
python -m pip install -e ".[benchmark,baseline]"
python scripts/measure.py
python scripts/opencv_baseline.py
```
