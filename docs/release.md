# MaskDiff 0.1.0rc2 · local release review

> **Note on public 0.1.0:** Version 0.1.0 is the first public release and promotes 0.1.0rc2 with identical comparison rules and audit logic. This page is the historical RC2 local review; hosted CI and public release checks for 0.1.0 are tracked on the public repository.

This release candidate keeps the RC1 comparison rules. It focuses on reproducibility, setup and safe sharing. The checks below were run locally on 2026-12-27. Hosted CI and a public release are still unverified.

## Changes since RC1

- The [synthetic demo](../examples/demo/report.html) now opens directly into four guided cases. The single-pixel case hides contours so the missing corner remains visible. Regular and shared reports omit the tour.
- `demo --open` and `compare --open` open the saved report. Running the default demo twice uses a fresh folder. Explicit paths are still protected against overwriting.
- The local app checks relative label paths before reading the label bodies. It shows a match count and an example expected path. Reused mappings require confirmation and are checked against source categories and any supplied target names.
- Input checks reject non-finite JSON literals, ambiguous numeric tokens, repeated JSON keys and a symbolic link as the label root. Name lookup in mapping suggestions now indexes target names once.
- The four-color preview encoder writes indexed PNGs using NumPy and the Python standard library. The core install no longer requires Pillow. The optional field-study tools still use separate image libraries.
- [MIT](../LICENSE) terms ship in package metadata and in the HTML viewer. Data supplied by users retains its own terms. Public example files are synthetic.
- The CI workflow uses pinned actions, read-only permissions, a time limit and no persisted checkout credentials. It builds a wheel from the source archive and requires the Chromium tests.

## Local results

| Environment | Test suite with Chromium |
| --- | --- |
| Windows, CPython 3.11.18, installed wheel | 64 passed |
| Windows, CPython 3.12.10, editable source | 64 passed |
| Ubuntu 24.04 on WSL, CPython 3.12.3, installed wheel | 64 passed |

The tests include CLI output protection, private and shared bundles, mapping checks, directory selection, saved HTML under offline conditions and four demo jumps in a 390 px viewport. Chromium decoded all four palette entries correctly across widths 1–9, including partial final bytes. Linux and Windows produced identical demo JSON and CSV. The browser test compares the downloaded JSON to the engine result.

For the [field study](field-study.md), we reran both sets of saved exporter outputs across the five splits. This run reused the original labels and reference measurements. Its [summary](field-results.json) was byte-identical to RC1, SHA-256 `7f00f7bc65e414f6590a8b9415d97da3ffcebe3d9b0d655222bfec4947b16dc5`. All 1,480 scored pairs agreed on whether masks changed. Twelve other pairs were unscored. This checks consistency under the declared rule. It does not estimate the frequency of exporter bugs or model degradation.

The default Windows 3.12 wheel install passed `pip check`. A `pip-audit` scan of 20 resolved runtime dependencies had no skips or known findings at review time. The optional exporter and development environments are outside this result. An offline `zizmor --persona=auditor` check reported no workflow findings. These are point-in-time checks with no guarantee against unknown issues.

## Reproduce the checks

Follow [CONTRIBUTING.md](../CONTRIBUTING.md) for the test environment. Run from a clean checkout, with `MASKDIFF_REQUIRE_BROWSER=1` set in the environment.

```sh
python -m pytest -q -rs
python -m build
python scripts/check_release.py
```

The archive check verifies the viewer assets, license, synthetic input fixtures, expected files and local document links. Install the wheel in a clean environment and run `maskdiff demo` from a separate folder. Compare the generated files with [the reference](../examples/demo/metrics.json). For performance measurements and older controls see the [RC1 verification record](verification.md).

## Remaining limits

- The test runs emitted upstream deprecation warnings in pycocotools with NumPy and the Starlette test client with HTTPX. Recheck those integrations during upgrades.
- macOS, hosted runners and browsers other than Chromium have not been exercised in this review. WSL uses a Linux Python and browser on a Windows host.
- A partial report can omit images from scoring. Inspect missing paths, invalid rows and crowd records before interpreting results. See [audit rules](audit-rules.md) for the treatment of each case.
- Before distributing reports, review the [privacy guidance](../SECURITY.md). Synthetic screenshots and example results can be shared with the project license. External datasets and converter packages are separate.
