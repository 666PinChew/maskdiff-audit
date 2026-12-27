# Public-data evaluation · MaskDiff 0.1.0rc1

**What was measured?** Given an exported polygon file and the original instances, does MaskDiff correctly report a change in the multiset of labeled instance bitmaps under its declared pixel-center rule? This test can find missed changes and noisy alerts. It cannot establish whether a change harms model training or whether an annotation is correct in the underlying photograph.

[Alpha results](field-baseline.json) · [Candidate results](field-results.json) · [Injected cases](field-controls.json) · [Measurement rules](audit-rules.md)

## Results by image and exporter

Each image was exported twice. A source image and one exporter count as one comparison. Positive means at least one class differs in exact instance composition. Negative means every instance bitmap and its multiplicity agree in every class. A true negative requires an actual comparison. Empty and unscoreable inputs are reported separately.

| Dataset and exporter | Input pairs | Changed, TP | Identical, TN | FP | FN | Outside the score |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| COCO · Ultralytics | 480 | 166 | 309 | 0 | 0 | 5 |
| COCO · Supervision | 480 | 473 | 0 | 0 | 0 | 7 |
| TACO · Ultralytics | 96 | 95 | 1 | 0 | 0 | 0 |
| TACO · Supervision | 96 | 96 | 0 | 0 | 0 | 0 |
| Penn-Fudan · Ultralytics | 170 | 170 | 0 | 0 | 0 | 0 |
| Penn-Fudan · Supervision | 170 | 170 | 0 | 0 | 0 | 0 |
| **Total** | **1,492** | **1,170** | **310** | **0** | **0** | **12** |

Observed image-level FPR was 0/310 and FNR was 0/1,170. No false positive rate can be estimated for a row without negative examples. Across 3,471 scored image–class groups the reference found 2,276 changed and 1,195 identical. The candidate agreed on every group. All checked area, intersection, union, hole and count measurements agreed. These observations apply to this sample and rule. Export pairs on the same image are correlated. The samples do not represent all datasets, converters or versions.

- **Twelve unscored pairs.** Five COCO images without objects produced explicit empty outputs in the Supervision harness. The same five had no label from Ultralytics and were marked unconfirmed negatives. Two additional Supervision outputs were invalid. In COCO 516316, line 3 had four coordinates, compatible with a box fallback. In 406611, line 16 had no foreground pixel under this rule. Both cases stayed out of the denominator. A failed image contributes no partial score.
- **Small changes are common.** 840 of 1,170 changed pairs had minimum class IoU at least 0.95. In 139 image–class groups exactly one pixel of total foreground changed. These differences may warrant little attention in some projects. The viewer offers filters and retains the original counts. Do not equate every positive with a broken export.
- **Why holes deserve a separate check.** In PennPed00083 the original mask contained one hole. Ultralytics added 1,129 pixels inside its footprint, with no hole remaining. Supervision added seven pixels inside the original footprint and retained one hole. Across both runs there were 128 image–class groups with new hole occupancy. The two exporters use different paths through polygon coordinates and raster masks.
- **Scope.** No batch class or scale hint fired on these correctly mapped inputs. The batch heuristics only have controlled positive tests. Their recall on naturally misconfigured exports remains unknown. This study did not measure user judgment, training loss, individual object identity, or the correctness of every possible diagnosis.

## Findings that changed the release

The initial sample contained 320 COCO, 64 TACO and all 170 Penn-Fudan images. After diagnosing the first run, the next 160 COCO and 32 TACO images in the fixed hash order were set aside for a separate check. No source IDs overlap those splits within a dataset.

| Split | Compared | TP | TN | FP | FN | Unscored |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Initial, 0.1.0a1 | 1,094 | 889 | 86 | 119 | 0 | 14 |
| Same initial sample, 0.1.0rc1 | 1,100 | 895 | 205 | 0 | 0 | 8 |
| Additional holdout, 0.1.0rc1 | 380 | 275 | 105 | 0 | 0 | 4 |

1. **Input notes were counted as geometry changes.** The alpha called 119 of 205 unchanged image pairs positive, all from COCO with Ultralytics. At class level there were 299 false positives. In COCO 776 the path note remained despite 27,147/27,147 foreground. In COCO 885 an area or box advisory accompanied 24,713/24,713. The reference also verified unchanged instance composition. Input notes now have a separate field, filter and CSV column. They no longer count as changes or occupy slots reserved for changed previews.
2. **Six scoreable pairs were refused by the bitmap budget.** Three TACO images, each exported twice, exceeded the old estimate. Bit packing now stores one bit per pixel and expands individual masks on demand under the same storage cap. The six recovered pairs were genuine positives. Rejected comparisons were classified as abstentions, never counted as correct predictions.
3. **Four-coordinate fallback rows needed clearer wording.** They are now identified as a possible bounding box or two points with the line number. The tool never manufactures four polygon corners to obtain a score.
4. **Review ordering matters.** When the preview budget permits it, the report reserves a preview for the largest new hole occupancy after covering change types. Filters can isolate changes at perfect IoU, one-pixel foreground changes, and input notes.

## Independent reference and controls

[The reference](../scripts/field_reference.py) imports no MaskDiff code. It uses vertical parity toggles accumulated by column. At a boundary it evaluates a symbolic rightward perturbation with a smaller downward perturbation. The application sorts horizontal crossings and fills paired spans. The reference computes four-connected background using OpenCV and excludes every component touching a border. MaskDiff uses a padded SciPy label pass. The two implementations share the declared convention, NumPy and the RLE decoder, so shared assumptions or decoding defects can escape detection. The reference is intended for these pinned datasets, not arbitrary malformed inputs.

[Controls](../scripts/field_controls.py) take 12 eligible real contours from each of six dataset–export streams. Each contour is isolated at its original dimensions, with a one-class RLE baseline rendered by the reference. Six checks per contour produced 432 cases. All 72 unchanged cases were negative, including 36 with deliberately inconsistent source area. All 288 edits were detected, comprising 72 each for dropping a row, duplicating an instance without changing union coverage, changing the class and filling a deliberately punched one-pixel hole. All 72 missing files were rejected with the expected reason. These cases are constructed tests and are excluded from the natural comparison totals.

## Sources and sampling

Only aggregate results and evaluation scripts ship with the project. Obtain the source files separately and follow the original terms. Keep reports containing real shapes local.

| Source | Local file under `.local/real/` | Selected images | Instance records |
| --- | --- | ---: | ---: |
| [COCO val2017 annotation mirror at EEMBC](https://github.com/eembc/mlmark/blob/main/datasets/COCO2017/annotations/instances_val2017.json) | `coco.json` | 480 | 3,463 |
| [TACO by Proença and Simões](https://github.com/pedropro/TACO/blob/master/data/annotations.json) | `taco.json` | 96 | 275 |
| [Penn-Fudan by Wang, Shi, Song and Shen](https://www.cis.upenn.edu/~jshi/ped_html/) | `penn.zip`, the [original archive](https://www.cis.upenn.edu/~jshi/ped_html/PennFudanPed.zip) | 170 | 423 |

The Penn-Fudan archive includes 78 additional labels listed in `added-object-list.txt`. We checked the 423 positive instance IDs across the masks against the sum in the archive's annotation text. Only the mask PNGs are used as inputs. Each nonzero instance is converted losslessly to COCO RLE. The original webpage describes 345 pedestrians. COCO contributes 35 crowd records, excluded from source scoring. The total 4,161 includes those records. No training images are needed.

The [preparation script](../scripts/field_inputs.py) checks raw-file SHA-256 and orders images by the digest of `maskdiff-field-v1/{key}/{image_id}`. Use raw files without GitHub HTML or newline conversions. A changed upstream file requires a deliberate new study.

## Reproduce

Use Python 3.12. Run from the checkout root and keep each exporter in a separate virtual environment. The original run used Windows. Supervision 0.34.2 used its pycocotools mask rasterizer, zero approximation, merged disconnected segments and crowd exclusion. The harness supplied class indices explicitly and wrote a file even for an empty list. [Ultralytics convert_coco](https://docs.ultralytics.com/reference/data/converter/) used segments and disabled the built-in 91-to-80 map. Only the temporary converter input was reindexed to contiguous one-based IDs. The source for MaskDiff preserves original IDs. Supervision's [YOLO writer](https://github.com/roboflow/supervision/blob/develop/supervision/dataset/formats/yolo.py) and Ultralytics are evaluation dependencies only.

```sh
# In the MaskDiff environment
python -m pip install -e ".[field]"
python scripts/field_inputs.py prepare
python scripts/field_inputs.py prepare --holdout

# In the Supervision environment
python -m pip install supervision==0.34.2 pycocotools==2.0.11 opencv-python-headless==5.1.0.95
python scripts/field_inputs.py sv
python scripts/field_inputs.py sv --holdout

# In the Ultralytics environment
python -m pip install ultralytics==8.4.260 pycocotools==2.0.11 faster-coco-eval==1.8.1
python scripts/field_inputs.py ultra
python scripts/field_inputs.py ultra --holdout

# Back in the MaskDiff environment
python scripts/field_reference.py sv --datasets coco taco penn coco-holdout taco-holdout
python scripts/field_reference.py ultra --datasets coco taco penn coco-holdout taco-holdout
python scripts/field_run.py --tool sv
python scripts/field_run.py --tool ultra
python scripts/field_score.py --strict --out .local/real/summary.json
python scripts/field_controls.py --tool sv
python scripts/field_controls.py --tool ultra
```

Use a fresh directory for exports. For another audit of existing labels, specify the same new alphanumeric `--run` name for both CLI runs and the scorer. Strict scoring fails on incorrect classifications or measurement differences. Inspect unscored reasons and confirm the denominators against the table separately. No datasets, model weights or exporter dependencies are downloaded by MaskDiff itself.
