# Audit rules for maskdiff/2

## Migration from the alpha

The raster rule and integer measurements are unchanged. In JSON and CSV, `signals` describes observed mask changes and their structural clues. Input-only findings `metadata`, `clipped` and `path_review` now live in `notes`. Count changes using `totals.changed` or the presence of a signal. A note alone cannot make an image positive. The schema, diagnostic and sampling versions were incremented. Four-coordinate YOLO rows now receive `bbox_or_two_points` to distinguish possible box fallbacks.

## Inputs and identity

The unit of comparison is an image and a confirmed COCO category. COCO image, annotation and category IDs must be unique integers within their own lists. The reader preserves original IDs as decimal strings for display. Normalize paths to Unicode NFC and forward slashes. Replace the final extension with `.txt`, preserving relative directories. Match exactly, then flag case-only mismatches and collisions. Treat `classes.txt` and `labels.cache` as metadata. Conflicts involving an image called `classes` are explicit. Absolute paths, parent traversal and symlinks in CLI label trees are unsupported.

A map must cover every source class exactly once, with distinct nonnegative YOLO indices, the source names and an explicit `confirmed: true`. When a YAML file is supplied, the saved target names must still agree. Only the names list or dictionary is used. Duplicate keys, aliases and executable YAML tags are rejected. A saved mapping cannot detect changes to a missing YAML file.

| Situation | Result |
| --- | --- |
| Duplicate IDs, invalid global references, malformed JSON | Stop before comparing an ambiguous input index |
| Missing target with ordinary source objects | Invalid, with no IoU |
| Present empty target with ordinary source objects | Compare against empty foreground and report lost pixels |
| No source objects and an empty target | Empty with no score |
| No source objects and no target | Unconfirmed negative, invalid |
| Only crowd annotations | Excluded when the remaining input is valid |
| Mixed crowd and ordinary annotations | Compare ordinary source objects with target rows. Omit the image from batch votes. Check for crowd contamination manually. |
| Broken polygon, bad line, unknown category, missing segmentation or unusable RLE | Invalidate the image and retain the first failure location where available |
| Extra YOLO files | List separately and mark the batch incomplete |

The categories compared, invalid, excluded and empty sum to the source image count. An audit with zero comparable images is incomplete. Source area and box differences are review notes. The area tolerance is the greater of one pixel or the integer part of 1% of measured area. Box sides may differ by one pixel. Continuous areas and discrete coverage can differ even when the source is valid.

## center-evenodd-v1

- Origin at the upper left, x rightward and y downward. Multiply normalized YOLO coordinates by W and H. A normalized 1 lies on the far outer boundary. Negative zero equals zero. Clip only excursions up to 1/1,000,000 and record the original token.
- Read decimal coordinates without a binary floating-point round trip. Compute crossings on a common integer grid. Sample pixel (x,y) at (x+0.5,y+0.5). Close each path and skip horizontal edges. Include nonhorizontal edges for ymin ≤ y+0.5 < ymax. Keep crossing multiplicity, sort and fill paired intervals left-inclusive and right-exclusive.
- Reject insufficient points, collinearity, odd crossing counts and empty rasters. A narrow polygon may have positive geometric area and no covered pixel. A zero signed area alone does not invalidate a self-crossing path. A bounded intersection scan reports repeated vertices, self-intersections or a limited scan when its work budget runs out.
- Rasterize each COCO polygon part independently and OR the masks within an instance. Two nested solid polygons fill the inner region. Four rectangles arranged as a frame can leave a hole. A retraced bridge in a YOLO path can also preserve a hole under this rule.
- Validate RLE dimensions, nonnegative runs and full length before decoding in column-major order with pycocotools. The crowd flag controls exclusion independently of encoding.

These rules specify this tool's comparison frame. External rasterizers can make different choices. An optional OpenCV baseline is documented in [verification](verification.md).

## Integer measurements

For the class foreground unions A and B, store `inter`, `union`, `added` and `lost` in pixels. The three identities are `union = area(A) + area(B) − inter`, `added = area(B) − inter` and `lost = area(A) − inter`. Render IoU as `inter / union` only with positive union. Display a near-perfect rounded value as less than one if a pixel differs. Boxes use exclusive right and bottom coordinates.

- **Counts and area distribution.** Zero-pad the shorter instance area list at the start and compare ascending lists by L1 distance. A positive count difference equal to the sum of source part counts minus one per instance is a possible split clue.
- **Internal boundaries.** Compare the positions of rightward and downward neighboring pixel pairs where both pixels have distinct, unique, positive instance owners. Count the symmetric difference. Exclude an edge if either endpoint has overlapping ownership on either side. Report excluded edges and changes in overlapping multiplicity.
- **Composition.** Compare multisets of full-position bit-packed masks in each class. A pure regrouping can change composition while preserving coverage, counts and internal boundaries. No object assignment or identity tracking is performed.
- **Holes.** Use eight-connected foreground and four-connected background. Pad each instance, label the background and remove the component touching the padded border. Count all holes and their areas per instance. Report both sides of the size cutoff, initially 4 px. Summing per-instance holes can double count a location. Compute `added_in_void` separately as the intersection of newly covered class pixels and the union of source hole regions. An opening can remove a hole without adding foreground. An object already occupying a hole contributes no newly covered pixels.
- **Context.** Private records preserve annotation IDs, part counts, label lines, measured areas, holes and boxes. When available, `extent_delta` contains changes in enclosing width, height and twice the horizontal and vertical center displacement. It is computed across classes.

## Experimental batch hints

For pixels covered by exactly one class on each side, accumulate a sparse class-pair table in the confirmed category space. Overlaps between different classes are excluded. A source row needs at least 100 eligible pixels to vote. A different target class needs at least 80% of the row to receive that image's vote. Surface a pair when at least three images qualify and at least 80% vote for that pair. A large image still has only one vote per source class. The mapping remains untouched.

For comparable images with a nonempty overall union on each side, store the two areas B and A. The browser shows the median of √(B/A). For an even sample, take the mean of the two middle square roots. With at least ten images, flag a direction when at least 80% exceed 1.05 or fall below 0.95 in the same direction. Threshold comparisons use squared integer ratios. Added holes, crops and other edits can change this number. A uniform resize may leave normalized coordinates identical. This statistic cannot determine image resolution.

## Delivery and limits

Canonical JSON uses UTF-8, LF, sorted keys, fixed separators and stable arrays. The same bytes are saved by the CLI and embedded in private reports. The CSV places one group per row with separate records for unscored images and unmatched labels. A leading apostrophe protects spreadsheet-sensitive file names. Line order may change provenance even when geometry and sampling stay identical.

Rank candidates by geometry flags first, increasing exact IoU, decreasing absolute area difference, normalized path and class ID. Pick representatives for each change type. If space remains, include the image with the most new coverage in original holes before filling the rest in rank order. For a tight budget, greedily cover the most outstanding types with stable ties. The report lists missing types. Each selected image shows its highest-ranked class. The hole coverage filter orders images by newly covered hole pixels across classes.

Preview layers use palette PNG crops and pixel-grid SVG outlines. A busy outline can fall back to a raster edge layer. For a change wider or taller than 704 px, keep up to three 384-pixel tiles ranked by affected pixels. The viewer reports omitted change pixels. A tile is a local inspection window. Measurements use full resolution. A preselected report cannot fetch more previews.

Current safeguards include 64 MiB per input file, 50,000 label entries, 256 MiB for CLI label contents or the entire encoded web submission, one million YAML characters, 16,777,216 pixels per image and 65,536 per axis. If the uncompressed bitmap estimate exceeds 64 MiB, the reader bit-packs ordinary instances with exact dimensions and expands one at a time. Stored instance maps are capped at 128 MiB per image. Working memory can be higher. A path allows up to 100,000 vertices and 8,000,000 scanline crossings. Numeric tokens are limited to 60 characters and decimal exponents to magnitude 24. Split oversized runs into consistent COCO and label subsets.

The local service handles one request at a time. A browser reads files in chunks and submits one bounded request. Snapshots live in memory for the job. Closing the page during computation does not guarantee immediate cancellation. The server provides no session retrieval. Browser downloads and files written by the CLI remain under your control.
