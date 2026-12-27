# Command line and troubleshooting

[Install from the checkout](../README.md#run-locally). The examples below assume an activated environment. Without activation, replace `maskdiff` with `.\.venv\Scripts\maskdiff.exe` in PowerShell or `.venv/bin/maskdiff` in a POSIX shell.

## First run

```sh
maskdiff --version
maskdiff demo --open
maskdiff web --port 8765
```

The demo writes synthetic inputs and results under `maskdiff-output`. Repeated runs automatically choose a numbered directory. The web command stays in the foreground until Ctrl+C. If the port is busy, use `--port 8766` and visit the address in the terminal.

## Reuse a reviewed mapping

For example, an exporter might assign COCO categories 7 and 31 to YOLO indices 0 and 1. Use the **Save mapping.json** button in the local app, or draft the file yourself.

```sh
maskdiff suggest --coco instances.json --yaml data.yaml --out mapping.json
```

Inspect the `map` field against the exporter's actual class list. A blank suggestion means a name has no unique match. Set `confirmed` to `true` only after reviewing all entries. A completed example follows.

```json
{
  "confirmed": true,
  "source_names": {"7": "component", "31": "seal"},
  "target_names": {"0": "component", "1": "seal"},
  "map": {"7": 0, "31": 1}
}
```

```sh
maskdiff compare --coco instances.json --labels labels --mapping mapping.json --yaml data.yaml --out audit --open
```

Omit `--yaml` from both commands if no YAML exists. MaskDiff then suggests sequential indices in sorted category ID order. Each source needs a distinct target. Supplying the current YAML also checks saved target names. Use a **new output folder outside the labels directory**. The tool reads labels and writes separate files.

| Option on `compare` or `demo` | Effect |
| --- | --- |
| `--limit 20` | Include at most 20 image previews by default, range 0–50. Measurements cover every scored class. |
| `--hole-min 4` | Set the size threshold in pixels. Smaller holes stay in the raw counts. |
| `--share` | Replace names with aliases and omit source records. |
| `--no-shapes` | Omit previews. Use with `--share` for a smaller disclosure surface. |
| `--open` | Ask the default browser to open the local HTML after writing the bundle. |

## Interpret the exit code

| Code | Meaning |
| --- | --- |
| 0 | Command completed. A complete audit can contain changes. |
| 1 | Usage or mapping error. Check paths, class IDs and the confirmation flag. |
| 2 | Incomplete or invalid input, extra labels, or no comparable images. Inspect the partial report if present. Invalid syntax or global index errors can stop output entirely. |
| 3 | Runtime or I/O failure. Check file permissions, port and available space. |
| 4 | Reserved. |
| 130 | Interrupted. |

## Resolve common surprises

- **No matching paths.** A COCO path `train/part.png` needs `train/part.txt` relative to the chosen folder. Select the parent of `train`. Match capitalization and avoid two image extensions with the same stem. `classes.txt` and `labels.cache` are reserved.
- **Missing vs empty.** Check whether the exporter omitted a negative image. A missing label does not prove a negative. Verify the original before adding an explicit empty file.
- **All classes look wrong.** Review the saved mapping and the current `data.yaml`. A repeated off-diagonal overlap is a clue, especially for overlapping classes. MaskDiff never remaps the export automatically.
- **Large file or out of memory.** Start with one split and `--limit 0`. Keep each subset's COCO index and labels in sync. The [rules](audit-rules.md) describe limits.
- **HTML opens as text or appears empty.** Download the raw file, keep the `.html` extension and open it in a JavaScript-enabled browser. A viewer embedded in a website may block scripts.
