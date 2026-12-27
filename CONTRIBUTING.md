# Contributing to MaskDiff

Thanks for helping make export checks reproducible. Code and synthetic examples use the [MIT license](LICENSE). Only contribute work you have permission to share under these terms. Follow [SECURITY.md](SECURITY.md) for sensitive findings.

## Reproduce a finding

Create the smallest artificial COCO JSON and matching YOLO text that demonstrate the issue. Include the mapping, image dimensions, expected integer counts, actual counts and rule version. A tiny hand-drawn bit grid makes a useful reference. Avoid production labels and private reports.

## Local checks

Use an activated Python 3.12 environment. The browser tests require Playwright Chromium. Set `MASKDIFF_CHROMIUM` to a compatible executable when using an existing local installation.

```sh
python -m pip install -e ".[test,browser]"
python -m playwright install chromium
python -m ruff format --check src tests scripts
python -m ruff check src tests scripts
python -m mypy src/maskdiff
python -m pytest -q -rs
python -m build
python scripts/check_release.py
```

Browser tests skip when the optional browser is absent. Check the skip count. For an installation check, install the built wheel in a fresh environment and run the sample from outside the source folder. Test the web routes as well as the CLI. The web assets must ship in the wheel.

## Review checklist

- Add a failing hand-verifiable case before changing geometry. Derive expected masks independently.
- Keep the input snapshot immutable and render both entry points from the same analysis record.
- Explain any change to the schema, raster rule, diagnostics, sampling or exit codes. Bump the affected version when meaning changes.
- Compare private JSON bytes across interfaces. Compare geometric fields separately when order or identifiers have changed.
- Extend the privacy tests for each new output field. Source paths, instance IDs, class names and raw records belong only in the private view.
- Include the smallest relevant regression and note any performance effects on larger images.

See the [release review](docs/release.md) for checked platforms, [verification](docs/verification.md) for additional workloads and [audit rules](docs/audit-rules.md) for definitions.
