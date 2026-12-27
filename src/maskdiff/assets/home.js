"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const token = document.querySelector('meta[name="maskdiff-token"]').content;
  const limit = 256 * 1024 * 1024;
  let draft = null,
    sources,
    labels = [];
  const relative = (file) => file.webkitRelativePath.split("/").slice(1).join("/");
  const ignored = (file) => /^(labels\.cache|classes\.txt)$/i.test(file.name);
  const fields = () => Array.from($("rows").querySelectorAll("input"));
  function status(message = "", error = false) {
    $("notice").textContent = message;
    $("notice").classList.toggle("error", error);
    if (error) $("notice").scrollIntoView({ block: "nearest" });
  }
  function refresh() {
    const ready = draft && $("confirm").checked;
    $("saveMap").disabled = $("run").disabled = !ready;
  }
  function clear() {
    draft = null;
    $("confirm").disabled = true;
    $("confirm").checked = false;
    $("rows").replaceChildren();
    $("mapHead").style.display = "none";
    $("placeholder").hidden = false;
    refresh();
    status();
  }
  async function read(file) {
    if (!file) return "";
    if (file.size > 64 * 1024 * 1024) throw Error("Each input file must fit in 64 MiB.");
    return new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
  }
  async function request(action, body) {
    if (body.size > limit) throw Error("The upload exceeds 256 MiB. Try a smaller batch.");
    const res = await fetch("/api/" + action, {
      method: "POST",
      body,
      headers: { "Content-Type": "application/json", "X-MaskDiff": token },
    });
    if (!res.ok) throw Error((await res.json()).error || "Unable to complete this operation.");
    return res;
  }
  function locked(work) {
    return async (ev) => {
      ev.preventDefault();
      $("source").disabled = $("settings").disabled = true;
      try {
        await work();
      } catch (err) {
        status(err.message, true);
      } finally {
        $("source").disabled = $("settings").disabled = false;
        refresh();
      }
    };
  }
  function display() {
    $("rows").replaceChildren();
    for (const [id, name] of Object.entries(draft.source_names)) {
      const row = document.createElement("label"),
        src = document.createElement("span"),
        dst = document.createElement("span"),
        input = document.createElement("input");
      row.className = "maprow";
      src.textContent = id + " · " + name;
      input.type = "number";
      input.min = "0";
      input.max = "999999999";
      input.required = true;
      input.dataset.id = id;
      input.value = draft.map[id] ?? "";
      input.oninput = () => {
        dst.textContent = draft.target_names[input.value] ?? "—";
        $("confirm").checked = false;
        refresh();
      };
      input.oninput();
      row.append(src, input, dst);
      $("rows").append(row);
    }
    $("placeholder").hidden = true;
    $("mapHead").style.display = "grid";
    $("confirm").disabled = false;
  }
  function confirmed() {
    if (!draft || !$("confirm").checked) throw Error("Review and confirm the mapping first.");
    const map = {},
      used = new Set(),
      known = Object.keys(draft.target_names).length;
    for (const el of fields()) {
      const v = el.valueAsNumber;
      if (
        !Number.isInteger(v) ||
        v < 0 ||
        v > 999999999 ||
        used.has(v) ||
        (known && !Object.hasOwn(draft.target_names, v))
      )
        throw Error("Use a distinct, valid YOLO index for each class.");
      used.add(v);
      map[el.dataset.id] = v;
    }
    return { ...draft, map, confirmed: true };
  }
  $("source").onchange = clear;
  $("confirm").onchange = refresh;
  $("review").onclick = locked(async () => {
    clear();
    labels = Array.from($("labels").files).filter((f) => /\.txt$|^labels\.cache$/i.test(f.name));
    if (!$("coco").files.length || !labels.length)
      throw Error("Choose a COCO JSON file and a folder containing .txt labels.");
    if (labels.length > 50000 || labels.reduce((n, f) => n + (ignored(f) ? 0 : f.size), 0) > limit)
      throw Error("Split your labels into smaller batches.");
    status("Reading the class list…");
    sources = { coco: await read($("coco").files[0]), yaml: await read($("yaml").files[0]) };
    const proposal = {...sources, paths:labels.map(relative), saved:await read($("saved").files[0])};
    const {match, ...proposed} = await (await request("suggest", new Blob([JSON.stringify(proposal)]))).json();
    draft = proposed;
    display();
    const mismatch=match.matched!==match.total || match.extra>0;
    status(
      match.matched+" of "+match.total+" image paths matched. "+
        (match.expected ? "Expected "+match.expected+". " : "")+
        (match.problem === "path_conflict" ? "Resolve duplicate or reserved label names. " :
          match.expected ? "Check the labels root and capitalization. " : "")+
        (match.extra ? match.extra+" extra labels. " : "")+
        (Object.keys(draft.target_names).length
          ? "Check the class names and indices."
          : "No target names supplied. Verify the order manually."),
      mismatch,
    );
    if(!mismatch) $("settings").scrollIntoView({ block: "nearest" });
  });
  $("saveMap").onclick = () => {
    try {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(
        new Blob([JSON.stringify(confirmed(), null, 2) + "\n"], { type: "application/json" }),
      );
      link.download = "mapping.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 3000);
    } catch (err) {
      status(err.message, true);
    }
  };
  $("audit").onsubmit = locked(async () => {
    const obj = {
      ...sources,
      mapping: confirmed(),
      total: labels.length,
      limit: $("limit").valueAsNumber,
      threshold: $("threshold").valueAsNumber,
      shared: $("share").checked,
    };
    const chunks = [JSON.stringify(obj).slice(0, -1) + ',"files":['];
    for (let i = 0; i < labels.length; i += 64) {
      const files = labels.slice(i, i + 64);
      const batch = await Promise.all(
        files.map(async (f) => {
          return JSON.stringify([relative(f), ignored(f) ? "" : await read(f)]);
        }),
      );
      chunks.push(new Blob([i ? "," : "", batch.join(",")]));
      status("Read " + (i + files.length) + " of " + labels.length + " files…");
    }
    chunks.push("]}");
    status("Comparing masks locally and building the offline report…");
    const response = await request("compare", new Blob(chunks));
    const report = await response.blob();
    status("Report complete. Save the HTML from the report to keep a copy.");
    location.assign(URL.createObjectURL(report));
  });
  clear();
})();
