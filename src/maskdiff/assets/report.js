"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const originalHTML = "<!doctype html>\n" + document.documentElement.outerHTML;
  const bytes = (id) => Uint8Array.from(atob($(id).textContent), (c) => c.charCodeAt(0));
  const decode = (id) => JSON.parse(new TextDecoder().decode(bytes(id)));
  const m = decode("metrics-data"),
    layers = decode("layer-data"),
    t = m.totals;
  const fmt = (n) => (n == null ? "—" : n.toLocaleString("en-US"));
  const esc = (s) =>
    String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  const text = (s) => esc(String(s ?? "").replaceAll("_", " "));
  const ratio = (n, d) => {
    if (!d) return "—";
    const value = (n / d).toFixed(4);
    if (n < d && value === "1.0000") return "&lt;1";
    if (n > 0 && value === "0.0000") return "&lt;0.0001";
    return value.replace(/0{1,2}$/, "");
  };
  const items = m.images,
    className = (k) => esc(m.mapping.source_names[k] ?? k);
  const flags = (im) => [...new Set(im.groups.flatMap((g) => g.signals))];
  const notes = (im) => [...new Set(im.groups.flatMap((g) => g.notes))];
  const names = {
    hole_coverage: "Hole coverage",
    holes: "Holes",
    boundary: "Internal edge",
    multipart_hint: "Multi-part",
    coverage: "Area",
    count: "Count",
    overlap: "Overlap",
    composition: "Grouping",
    metadata: "Metadata",
    clipped: "Clipped",
    path_review: "Path review",
  };
  const note = (s) => '<span class="note">' + s + "</span>";
  const tag = (s, type = "") => '<span class="tag ' + type + '">' + s + "</span>";
  const table = (heads, rows) =>
    "<table><thead><tr>" +
    heads.map((x) => "<th>" + x + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows.map((r) => "<tr>" + r.map((x) => "<td>" + x + "</td>").join("") + "</tr>").join("") +
    "</tbody></table>";
  const previews = new Map(m.previews.map((path, i) => [path, i]));
  const preview = (i) => layers[previews.get(items[i]?.path)];
  const order = items
    .map((_, i) => i)
    .sort(
      (a, b) => (previews.get(items[a].path) ?? Infinity) - (previews.get(items[b].path) ?? Infinity),
    );
  let active = order[0],
    mode = "diff",
    zoom = 1,
    tile = 0,
    page = 0,
    visible = order;
  function download(data, name, type) {
    const url = URL.createObjectURL(new Blob([data], { type })),
      a = document.createElement("a");
    a.href = url;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }
  $("json").onclick = () => download(bytes("metrics-data"), "metrics.json", "application/json");
  $("csv").onclick = () => download(bytes("csv-data"), "metrics.csv", "text/csv");
  $("save").onclick = () => download(originalHTML, "report.html", "text/html");
  const cases = document.querySelectorAll("[data-case]");
  $("offline").textContent = cases.length ? "Synthetic demo" : m.shared ? "Shared report" : "Local report";
  $("coverage").textContent =
    fmt(layers.length) +
    " previews • " +
    (m.incomplete ? "Partial results" : "All inputs accounted for") +
    " • " +
    (m.shared ? "Shared copy" : "Private copy");
  const all = items.flatMap((i) => i.groups);
  const sum = (k) => all.reduce((n, g) => n + g[k], 0);
  const kpi = (name, v, desc, c = "") =>
    '<div class="kpi"><span>' +
    name +
    '</span><strong class="' +
    c +
    '">' +
    v +
    "</strong>" +
    note(desc) +
    "</div>";
  $("kpis").innerHTML =
    kpi("Images compared", fmt(t.compared), "of " + fmt(t.total) + " source images") +
    kpi("Images with changes", fmt(t.changed), fmt(t.compared - t.changed) + " images unchanged", "orange") +
    kpi("Added pixels", "+" + fmt(sum("added")), "Across image–class pairs", "accent") +
    kpi(
      "Lost pixels",
      "−" + fmt(sum("lost")),
      fmt(t.invalid) + " unscored · " + fmt(t.excluded) + " excluded",
    );
  const alerts = [];
  if (m.incomplete)
    alerts.push(
      "Incomplete audit. " +
        fmt(t.invalid) +
        " invalid images and " +
        fmt(m.extra_labels.length) +
        " unmatched files. " +
        (!t.compared ? "No scoreable images." : "See input notes."),
    );
  for (const h of m.batch.mapping_hints)
    alerts.push(
      className(h.from) +
        " predominantly overlaps " +
        className(h.to) +
        " on " +
        h.votes +
        " of " +
        h.eligible +
        " eligible images. Check these labels and their mapping.",
    );
  if (m.batch.scale.direction)
    alerts.push(
      "YOLO foreground is systematically " +
        m.batch.scale.direction +
        ". Inspect the batch before inferring a resize.",
    );
  $("alerts").innerHTML = alerts.join("<br>");
  $("listnote").textContent =
    "Full-resolution metrics with sampled previews. " +
    fmt(items.filter((im) => !flags(im).length && notes(im).length).length) +
    " images have input notes only. A pixel difference can reflect rounding.";
  if (m.unpreviewed_signals.length)
    $("listnote").textContent +=
      " No sample for: " + m.unpreviewed_signals.map((k) => names[k]).join(", ") + ".";
  function select(i) {
    active = i;
    tile = 0;
    zoom = 1;
    document.querySelectorAll(".entry").forEach((el) => {
      el.classList.toggle("selected", Number(el.dataset.id) === i);
      el.setAttribute("aria-current", Number(el.dataset.id) === i ? "true" : "false");
    });
    const im = items[i];
    if (cases.length) {
      const name = im?.path.split("/").pop();
      cases.forEach((b) => b.setAttribute("aria-pressed",String(name === b.dataset.case)));
      $("hint").textContent = document.querySelector('.tour [aria-pressed="true"]')?.dataset.hint || "Choose another case or use the image list to explore the synthetic dataset.";
    }
    $("current").textContent = im?.path || "No matching images";
    $("current").title = im?.path || "";
    $("dims").textContent = im?.width
      ? im.width +
        " × " +
        im.height +
        " px" +
        (preview(i) ? " · " + (m.mapping.source_names[preview(i).class_id] || "") : "")
      : "";
    $("details").innerHTML = im ? detail(im) : "";
    draw();
  }
  function filtered() {
    const filter = $("filter").value,
      q = $("query").value.trim().toLowerCase();
    visible = order.filter((i) => {
      const im = items[i],
        f = flags(im);
      return (
        (im.path.toLowerCase().includes(q) ||
          im.groups.some((g) => m.mapping.source_names[g.class_id]?.toLowerCase().includes(q))) &&
        (filter === "all" ||
          (filter === "changed" && f.length) ||
          (filter === "same" && im.status === "compared" && !f.length) ||
          (filter === "notes" && !f.length && notes(im).length) ||
          (filter === "issues" && im.status === "invalid") ||
          (filter === "unscored" && ["empty", "excluded"].includes(im.status)) ||
          (filter === "low" && im.groups.some((g) => g.inter * 20 < g.union * 19)) ||
          (filter === "single" && im.groups.some((g) => g.added + g.lost === 1)) ||
          (filter === "invisible" && f.length && im.groups.every((g) => g.inter === g.union)) ||
          notes(im).includes(filter) ||
          f.includes(filter))
      );
    });
    if (filter === "hole_coverage") {
      const impact = (i) => items[i].groups.reduce((n, g) => n + g.added_in_void, 0);
      visible.sort((a, b) => impact(b) - impact(a));
    }
    page = 0;
    list();
  }
  function list() {
    const first = page * 40,
      indexes = visible.slice(first, first + 40);
    $("range").textContent = visible.length + " / " + items.length;
    $("list").innerHTML =
      indexes
        .map((i) => {
          const im = items[i],
            s = flags(im),
            g = im.groups.reduce((x, y) => (!x || x.inter * y.union > y.inter * x.union ? y : x), null);
          const n = im.path.split("/").pop();
          const main = s.includes("hole_coverage")
            ? "hole_coverage"
            : s.find((k) => k !== "coverage") || s[0];
          return (
            '<button class="entry" data-id="' +
            i +
            '" title="' +
            esc(im.path) +
            '"><span class="rowTop"><span class="file"><i class="dot ' +
            (s.length ? "diff" : g ? "ok" : "") +
            '"></i><span>' +
            esc(n) +
            "</span></span><b>" +
            (g ? ratio(g.inter, g.union) : "—") +
            "</b></span>" +
            '<span class="rowBot">' +
            (s.length
              ? tag(names[main] || text(main), "warn")
              : g
                ? tag(notes(im).length ? "Notes only" : "Same masks", "ok")
                : tag(text(im.status))) +
            note(
              g
                ? (s.length > 1 ? "+" + (s.length - 1) + " more" : "") +
                    (preview(i) ? "" : " • Metrics only")
                : text(im.reason),
            ) +
            "</span></button>"
          );
        })
        .join("") || '<div class="empty">No matching images</div>';
    $("list").scrollTop = 0;
    $("list")
      .querySelectorAll("button")
      .forEach((b) => (b.onclick = () => select(Number(b.dataset.id))));
    $("prev").disabled = page === 0;
    $("next").disabled = first + 40 >= visible.length;
    $("page").textContent = page + 1 + " / " + Math.max(1, Math.ceil(visible.length / 40));
    $("pages").style.display = visible.length > 40 ? "flex" : "none";
    select(indexes[0]);
  }
  $("prev").onclick = () => {
    page--;
    list();
  };
  $("next").onclick = () => {
    page++;
    list();
  };
  $("query").oninput = filtered;
  $("filter").onchange = filtered;
  cases.forEach((b) => {
    b.onclick = () => {
      $("query").value="";
      $("filter").value="all";
      mode="diff";
      $("outline").checked=!b.dataset.pixel;
      filtered();
      const index=items.findIndex((im) => im.path.endsWith("/"+b.dataset.case));
      if(index>=0)select(index);
      if(window.innerWidth<721)$("stage").scrollIntoView({block:"center"});
    };
  });
  function detail(im) {
    const issue = {
      bbox_or_two_points: "Four coordinates can describe a detection box or two points. Export instance polygons with at least three vertices.",
      empty_raster: "This path covers no pixel centers. Inspect the source contour or export precision.",
      unconfirmed_negative: "No source objects and no label file. Verify this negative example before treating it as empty.",
      missing_label: "No matching label file. Check the directory layout before assuming a missing object.",
    }[(im.reason || "").split("@")[0]];
    let result = im.reason ? '<div class="fine">' + text(im.reason) + (issue ? " · " + issue : "") + "</div>" : "";
    if (im.crowds?.length) result += "<p>Excluded crowd instances: " + fmt(im.crowds.length) + "</p>";
    if (im.extent_delta?.some((x) => x)) {
      const [w, h, x, y] = im.extent_delta;
      result +=
        '<div class="fine">All classes · bounding box ΔW ' +
        w +
        ", ΔH " +
        h +
        " px · center shift (" +
        x / 2 +
        ", " +
        y / 2 +
        ") px</div>";
    }
    const primary = preview(active)?.class_id;
    for (const g of [...im.groups].sort(
      (x, y) => Number(y.class_id === primary) - Number(x.class_id === primary),
    )) {
      const a = g.left,
        b = g.right;
      const stat = (k, v, h = "") => "<div>" + k + "<b>" + v + "</b><small>" + h + "</small></div>";
      const row = (label, k) => [label, fmt(a[k]), fmt(b[k])];
      result +=
        '<div class="group"><h3>' +
        className(g.class_id) +
        g.signals.map((s) => tag(names[s] || text(s), "warn")).join("") +
        g.notes.map((s) => tag("Note · " + (names[s] || text(s)))).join("") +
        "</h3>" +
        '<div class="stats">' +
        stat("Mask IoU", ratio(g.inter, g.union), fmt(g.inter) + " / " + fmt(g.union)) +
        stat("Foreground", "+" + fmt(g.added) + " / −" + fmt(g.lost), "Added / lost pixels") +
        stat("Instances", a.instances + " → " + b.instances, "Area L1 · " + fmt(g.area_l1)) +
        stat("Holes", a.holes + " → " + b.holes, fmt(g.added_in_void) + " new px in holes") +
        "</div>";
      if (g.signals.includes("multipart_hint"))
        result += '<p class="note">Count change fits one row per source part. Verify the exporter.</p>';
      if (g.signals.includes("boundary"))
        result +=
          '<p class="note">Internal boundary difference. ' + fmt(g.edge_changes) + " changed edges.</p>";
      if (g.signals.includes("holes") && !g.added_in_void)
        result +=
          '<p class="note">Hole structure changed without new class coverage in the original holes. Check openings or overlaps.</p>';
      if (g.source_void_px)
        result +=
          '<p class="note">Source hole footprint · ' +
          fmt(g.source_void_px) +
          " px, " +
          fmt(g.added_in_void) +
          " newly covered, " +
          fmt(g.void_remaining_px) +
          " still uncovered.</p>";
      result +=
        "<details><summary>Measurements &amp; source records</summary>" +
        table(
          ["Metric", "COCO", "YOLO"],
          [
            row("Foreground px", "area"),
            row("Overlap px", "overlap_px"),
            row("Hole px", "hole_area"),
            row("Holes ≥ " + m.settings.hole_threshold_px + " px", "large_holes"),
            row("Smaller holes", "small_holes"),
            row("Small hole px", "small_hole_area"),
            ["Sorted areas", a.areas.join(", "), b.areas.join(", ")],
          ],
        ) +
        "<p>Internal edges changed · " +
        fmt(g.edge_changes) +
        " &nbsp; Excluded ambiguous edges · " +
        fmt(g.excluded_edges) +
        "</p>" +
        "<p>Changed multiplicity · " +
        fmt(g.overlap_changed_px) +
        " px</p>";
      if (a.refs) {
        const record = (v, label) => [
          label,
          fmt(v.area),
          fmt(v.holes) + " / " + fmt(v.hole_area),
          [...(v.path_notes || []), ...(v.warnings || []), ...(v.clipped ? ["clipped"] : [])]
            .map(text)
            .join(", ") || "—",
        ];
        result += table(
          ["Record", "Area", "Holes / px", "Notes"],
          [
            ...a.refs.map((v) =>
              record(v, "COCO #" + esc(v.id) + " · " + v.parts + " × " + esc(v.encoding)),
            ),
            ...b.refs.map((v) => record(v, "YOLO line " + v.line)),
          ],
        );
      }
      result += "</details></div>";
    }
    return result;
  }
  function draw() {
    document.querySelector(".legend .common").textContent =
      mode === "diff" ? "Common" : mode === "original" ? "COCO foreground" : "YOLO foreground";
    document.querySelectorAll(".legend .added, .legend .lost").forEach((el) => {
      el.style.display = mode === "diff" ? "" : "none";
    });
    const layer = preview(active),
      v = $("view"),
      p = layer?.tiles[tile];
    $("tile").hidden = !layer || layer.tiles.length < 2;
    $("tile").textContent = layer ? "Tile " + (tile + 1) + " / " + layer.tiles.length + " →" : "";
    $("hud").hidden = !p;
    document.querySelectorAll("#switch button,.zoom button").forEach((b) => {
      b.disabled = !p;
      if (b.dataset.mode) b.setAttribute("aria-pressed", String(mode === b.dataset.mode));
    });
    if (!p) {
      v.textContent = items[active] ? "Metrics only · No embedded preview" : "No image selected";
      return;
    }
    const [x, y, r, end] = p.box,
      w = r - x,
      h = end - y,
      k = zoom * Math.min((v.clientWidth - 30) / w, (v.clientHeight - 42) / h);
    const img = (src) =>
      '<image width="' + w + '" height="' + h + '" href="data:image/png;base64,' + src + '"/>';
    function edge(e, clr, dashed) {
      return e.path !== undefined
        ? '<path d="' +
            e.path +
            '" fill="none" stroke="' +
            clr +
            '" stroke-width="1.5" vector-effect="non-scaling-stroke" ' +
            (dashed ? 'stroke-dasharray="4 3"' : "") +
            "/>"
        : img(e.bitmap);
    }
    let svg =
      '<svg role="img" aria-label="Mask preview" width="' +
      w * k +
      '" height="' +
      h * k +
      '" viewBox="0 0 ' +
      w +
      " " +
      h +
      '" xmlns="http://www.w3.org/2000/svg">' +
      img(p[mode]);
    if ($("outline").checked) {
      if (mode !== "export") svg += edge(p.before, "#7fffe2", false);
      if (mode !== "original") svg += edge(p.after, "#ffdabf", mode === "diff");
    }
    v.innerHTML = svg + "</svg>";
    v.scrollLeft = (v.scrollWidth - v.clientWidth) / 2;
    v.scrollTop = (v.scrollHeight - v.clientHeight) / 2;
    $("hud").textContent =
      k.toFixed(2) +
      "× · " +
      w +
      "×" +
      h +
      " @ " +
      x +
      "," +
      y +
      (layer.omitted_px ? " · " + layer.omitted_px + " px outside tiles" : "");
    $("fit").textContent = zoom === 1 ? "Fit" : "Reset";
  }
  $("switch")
    .querySelectorAll("button")
    .forEach(
      (b) =>
        (b.onclick = () => {
          mode = b.dataset.mode;
          draw();
        }),
    );
  $("plus").onclick = () => {
    zoom = Math.min(zoom * 2, 32);
    draw();
  };
  $("minus").onclick = () => {
    zoom = Math.max(1, zoom / 2);
    draw();
  };
  $("fit").onclick = () => {
    zoom = 1;
    draw();
  };
  $("tile").onclick = () => {
    tile = (tile + 1) % preview(active).tiles.length;
    zoom = 1;
    draw();
  };
  $("outline").onchange = draw;
  window.addEventListener("resize", draw);
  const scale = m.batch.scale;
  const median =
    scale.median_pairs.map(([b, a]) => Math.sqrt(b / a)).reduce((a, b) => a + b, 0) /
    scale.median_pairs.length;
  $("batchbody").innerHTML =
    "<p>Median equivalent linear scale · <b>" +
    (scale.eligible ? median.toFixed(4) : "—") +
    "</b> across " +
    scale.eligible +
    " eligible images. " +
    scale.larger +
    " above 1.05 and " +
    scale.smaller +
    " below 0.95. This statistic cannot determine export resolution.</p>" +
    "<p>Class overlap on unambiguous pixels. Excluded cross-class overlaps · " +
    fmt(m.batch.excluded_overlap_px) +
    " px.</p>" +
    table(
      ["Source", "Export", "Pixels", "Images"],
      m.batch.intersections.map((v) => [
        className(v.source),
        className(v.target),
        fmt(v.pixels),
        fmt(v.images),
      ]),
    );
  $("method").innerHTML =
    "<p>Pixel centers · Even-odd · Half-open edges. Holes use 4-connected background. Areas are measured at full resolution. Cyan solid outlines show COCO, pale dashed outlines show YOLO. The preview shows the highest-ranked class in each selected image.</p>" +
    "<p>Queue values are the lowest class IoU in each image. No automatic instance pairing. Geometry flags describe observations under this rule. Verify small differences, class maps and exporter settings before editing labels.</p>" +
    "<p>Input notes alone never count as changes. The 0.95 filter is for navigation. Even a single changed pixel is retained. Only images with changed instance masks are counted as changed.</p>" +
    "<p>Mapping check · at least 3 eligible images, 100 overlap pixels per source class, 80% support and 80% votes. Scale check · at least 10 images, 80% in one direction. Thresholds are exploratory.</p>" +
    "<p>Excluded · " +
    fmt(t.excluded) +
    " &nbsp; Empty · " +
    fmt(t.empty) +
    " &nbsp; Invalid · " +
    fmt(t.invalid) +
    "</p>" +
    "<p>Unmatched labels · " +
    (m.extra_labels.map(esc).join(", ") || "None") +
    "</p><p>Ignored · " +
    (m.ignored.map(esc).join(", ") || "None") +
    "</p>";
  list();
})();
