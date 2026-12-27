const TEXT = {
  en: {
    title: "What is the contact angle of this drop?",
    lead: "The contact angle shows how well a liquid wets a surface: the smaller, the better. dropangle measures it on both sides of a drop in a side-view photo, says how uncertain it is, and warns where it may be wrong. Everything runs in this browser tab.",
    source: "Source on GitHub", photos: "Photos",
    s1: "Clean photo", s1sub: "Water, 8 µL",
    s2: "Uneven substrate", s2sub: "Water, 12 µL, with a warning",
    s3: "Volume not given", s3sub: "Water, with a warning",
    own: "Your own photo", ownSub: "Choose or drop a PNG, JPEG, BMP or TIFF. It never leaves your device.",
    readings: {
      clean: "No warnings here. The green line lies on the substrate, and the fit follows the drop on both sides. The volume was given, so dropangle knows the size of the drop too.",
      edge: "The substrate is not straight: it bends upwards on the right. Its two sides give different lines, so dropangle warns. Look closely at both ends of the drop before you use these angles.",
      gravity: "No volume was given, so dropangle had to estimate from the shape how much gravity flattens this drop. It warns that the estimate is loose. This drop has 8 µL: choose the drop volume on the form, enter 8 and press Measure, and the warning goes away.",
    },
    fine: (mean, liquid) => `The mean angle is ${mean}°, computed for ${liquid}. dropangle found no reason to doubt it, but it does not see every problem: check that the green line lies on the substrate.`,
    doubtful: (mean, liquid) => `The mean angle is ${mean}°, computed for ${liquid}. There are reasons to doubt it. Read them below the picture before you use the angle.`,
    many: (n, all, liquid) => `${n} of ${all} drops measured, computed for ${liquid}. Check for each one that the green line lies on the substrate.`,
    manyDoubtful: (n, all, liquid) => `${n} of ${all} drops measured, computed for ${liquid}. There are warnings. Read them below the picture before you use the angles.`,
    failed: "This photo could not be measured.", waiting: "Your photo is open. Check the settings, then press Measure.",
    outline: "outline", fit: "fit", baseline: "substrate line", drawn: "show the drawing",
    view: "Part of the photo", viewDrop: "Drop", viewLeft: "Left end", viewRight: "Right end", viewWhole: "Whole photo",
    drop: "Drop", left: "Left", right: "Right", mean: "Mean", base: "Base width", height: "Height", volume: "Volume",
    warning: "Warning", note: "Note", side: (flag, side) => `${flag}, ${side} side`, notMeasured: (source) => `${source} was not measured`,
    liquid: "Liquid", other: "another liquid", entered: "the liquid you entered",
    density: "Density, kg/m³", tension: "Surface tension, mN/m",
    liquids: { water: "water", diiodomethane: "diiodomethane", formamide: "formamide", "ethylene-glycol": "ethylene glycol", glycerol: "glycerol", "1-bromonaphthalene": "1-bromonaphthalene", hexadecane: "hexadecane" },
    given: { "--volume-ul": (liquid, v) => `${liquid} and a volume of ${v} µL`, "--scale": (liquid, v) => `${liquid} and a scale of ${v} pixels per mm`, "--needle-mm": (liquid, v) => `${liquid} and a needle ${v} mm wide` },
    size: "What you know about its size", sizeNone: "nothing", sizeVolume: "drop volume in µL:", sizeScale: "scale in pixels per mm:", sizeNeedle: "needle width in mm:",
    sizeWhy: "This tells dropangle how much gravity flattens the drop. Without it, dropangle estimates that from the shape and gives no sizes.",
    several: "Several drops: measure each one",
    run: "Measure", changed: "Press Measure to use the new settings.",
    loading: "Loading Python into this tab, about 34 MB. This happens once…", running: "Measuring…",
    unreadable: "Your browser could not read that. Choose a photo, not a folder.",
    engineFailed: "Python could not be loaded. Check the connection to cdn.jsdelivr.net, then press Measure again.",
    reasons: {
      several: "It shows several drops. Tick “Several drops” and measure again.",
      edge: "dropangle found no straight edge of the substrate. The edge has to be visible beside the drop, darker than the background. On your computer you can also draw the line yourself, with dropangle pick.",
      cut: "The drop touches the border of the photo. The whole drop has to be in it, with some substrate on both sides.",
      touching: "Two drops touch, so the substrate between them is hidden. Leave room between the drops.",
      light: "The contrast is too low, or the drop is light on a dark background. Light the drop from behind, so that it is dark in front of a bright background.",
      nothing: "dropangle found no drop. It needs a dark drop on a substrate, seen from the side, in front of a bright background.",
      needle: "No needle is visible above the drop. Give the volume or the scale instead.",
      overlay: "This is a result picture that dropangle saved. Open the original photo.",
      file: "dropangle cannot read this file. It reads PNG, JPEG, BMP and TIFF. Photos from an iPhone are often HEIC: export them as JPEG first.",
      small: "The photo, or the drop in it, is too small. Go closer or use a higher resolution.",
      shape: "No drop shape fits. If you gave a volume, a scale or a needle width, check the number. Otherwise look for glare or a reflection at the foot of the drop.",
      other: "dropangle gives this reason:",
      crashed: "Something went wrong in Python, perhaps because the photo is too large for the browser's memory. Make it smaller and try again.",
    },
    localTitle: "Do the same on your computer",
    localText: "Install dropangle with pip, as the README on GitHub shows, and type this in the folder that holds the photo. It prints the same numbers. Rarely, one differs by 1 in the last digit.",
    saveCsv: "Save the table (CSV)",
    limitsTitle: "When not to trust it",
    limits: "The ± says how far the angle moves when the fit and the substrate line move a little. It is not the whole error: on photographs, the difference to other methods is often larger. A camera that looks down on the substrate, a wrong liquid, a translucent drop, or glare at its foot can give a wrong angle, not always with a warning. The README on GitHub says by how much.",
    credit: "The three example photos are water drops on an aluminium alloy, from the benchmark of this project,",
  },
  zh: {
    title: "接触角测量",
    lead: "接触角反映液体对固体表面的润湿程度，角度越小，润湿性越好。本工具根据液滴侧视图像计算左右两侧接触角，并给出不确定度和警告。计算在浏览器本地完成。",
    source: "GitHub 仓库", photos: "图像",
    s1: "清晰图像", s1sub: "水，8 µL",
    s2: "基底不平", s2sub: "水，12 µL，有警告",
    s3: "未提供体积", s3sub: "水，有警告",
    own: "自己的图像", ownSub: "选择或拖入 PNG、JPEG、BMP、TIFF 文件，不上传",
    readings: {
      clean: "无警告。基线与基底重合，拟合曲线与两侧轮廓一致。已提供体积，因此同时得到液滴尺寸。",
      edge: "基底右侧向上弯曲，左右两侧得到的基线不一致，因此产生警告。使用结果前应检查液滴两端。",
      gravity: "未提供体积，重力影响只能由液滴形状估计，精度较低，因此产生警告。该液滴体积为 8 µL：在“尺寸信息”中选择“体积”，填写 8，点击“测量”后警告消失。",
    },
    fine: (mean, liquid) => `平均接触角 ${mean}°（${liquid}）。未发现异常，但程序无法识别所有问题，请确认基线与基底重合。`,
    doubtful: (mean, liquid) => `平均接触角 ${mean}°（${liquid}）。结果存在疑问，使用前请查看图下方的警告。`,
    many: (n, all, liquid) => `共 ${all} 个液滴，测得 ${n} 个（${liquid}）。请逐一确认基线与基底重合。`,
    manyDoubtful: (n, all, liquid) => `共 ${all} 个液滴，测得 ${n} 个（${liquid}）。存在警告，使用前请查看图下方的内容。`,
    failed: "该图像无法测量。", waiting: "图像已打开。请检查参数，然后点击“测量”。",
    outline: "轮廓", fit: "拟合曲线", baseline: "基线", drawn: "显示标注",
    view: "显示范围", viewDrop: "液滴", viewLeft: "左接触点", viewRight: "右接触点", viewWhole: "整幅图像",
    drop: "液滴", left: "左侧", right: "右侧", mean: "平均", base: "底宽", height: "高度", volume: "体积",
    warning: "警告", note: "说明", side: (flag, side) => `${flag}（${side === "left" ? "左侧" : "右侧"}）`, notMeasured: (source) => `${source} 未测出`,
    liquid: "液体", other: "其他液体", entered: "自定义液体",
    density: "密度 / (kg/m³)", tension: "表面张力 / (mN/m)",
    liquids: { water: "水", diiodomethane: "二碘甲烷", formamide: "甲酰胺", "ethylene-glycol": "乙二醇", glycerol: "甘油", "1-bromonaphthalene": "1-溴萘", hexadecane: "十六烷" },
    given: { "--volume-ul": (liquid, v) => `${liquid}，体积 ${v} µL`, "--scale": (liquid, v) => `${liquid}，比例尺 ${v} 像素/mm`, "--needle-mm": (liquid, v) => `${liquid}，针头外径 ${v} mm` },
    size: "尺寸信息（选填）", sizeNone: "无", sizeVolume: "体积 / µL", sizeScale: "比例尺 / (像素/mm)", sizeNeedle: "针头外径 / mm",
    sizeWhy: "用于计算重力对液滴形状的影响。未提供时由形状估计，且不输出尺寸。",
    several: "图像中有多个液滴，逐个测量",
    run: "测量", changed: "参数已修改，点击“测量”重新计算。",
    loading: "正在加载 Python 运行环境（约 34 MB，仅首次需要）…", running: "正在测量…",
    unreadable: "无法读取。请选择图像文件，不支持文件夹。",
    engineFailed: "Python 运行环境加载失败，可能无法访问 cdn.jsdelivr.net。请更换网络后点击“测量”，或按 GitHub 仓库的说明在本地安装使用。",
    reasons: {
      several: "图像中有多个液滴。请勾选“图像中有多个液滴，逐个测量”后重新测量。",
      edge: "未检测到平直的基底边缘。液滴旁应能看到基底边缘，且基底应暗于背景。本地运行时，可用 dropangle pick 手动指定基线。",
      cut: "液滴与图像边界接触。图像中应包含完整液滴，两侧留有部分基底。",
      touching: "两个液滴相连，中间的基底被遮挡。液滴之间应留有间隔。",
      light: "对比度过低，或液滴亮于背景。应采用背光照明，使液滴呈暗色、背景呈亮色。",
      nothing: "未检测到液滴。应从侧面拍摄基底上的液滴，液滴为暗色，背景为亮色。",
      needle: "液滴上方未检测到针头。请改用体积或比例尺。",
      overlay: "该文件是 dropangle 输出的标注图，请使用原始图像。",
      file: "无法读取该文件。支持 PNG、JPEG、BMP 和 TIFF 格式。iPhone 拍摄的图像多为 HEIC 格式，需先转换为 JPEG。",
      small: "图像或液滴尺寸过小。请缩短拍摄距离或提高分辨率。",
      shape: "液滴形状拟合失败。如已填写体积、比例尺或针头外径，请核对数值；否则请检查液滴底部是否有反光或倒影。",
      other: "程序给出的原因：",
      crashed: "计算出错，可能因图像过大导致浏览器内存不足。请缩小图像后重试。",
    },
    localTitle: "在本地运行",
    localText: "按 GitHub 仓库的说明安装 dropangle，在图像所在目录运行以下命令。结果与本页一致，个别数值的末位可能相差 1。",
    saveCsv: "下载结果（CSV）",
    limitsTitle: "局限性",
    limits: "不确定度（±）表示拟合范围和基线小幅变动时角度的变化量，不包含全部误差；在实拍图像上，与其他方法的差异常大于该值。相机俯视、液体选择错误、液滴半透明或底部有强光时，可能得到错误角度，且不一定产生警告，误差大小见 GitHub 仓库的 README。",
    credit: "三张示例图像为铝合金表面的水滴，取自本项目的基准数据，许可证：",
    flags: {
      uncertain: "该侧不确定度超过 4°",
      asymmetric: "左右两侧角度相差超过 10°",
      one_side_failed: "仅测得一侧，平均值即该侧角度",
      gravity_uncertain: "未提供体积或比例尺，仅由形状无法准确确定重力影响，由此产生的角度不确定度超过 2°；请提供体积或比例尺",
      gravity_bias: "仅限 circle 方法：液滴受重力作用变扁，圆拟合结果偏低；请改用 auto",
      large_foot: "轮廓底部的平缓段超过液滴高度的 24 %；紧邻基底处的角度可能相差较大",
      poor_fit: "拟合曲线与轮廓的偏差超过 1.5 px，或两者存在无法用噪声解释的系统性偏离；液滴俯视轮廓可能不是圆形，或所填液体、尺寸有误",
      few_points: "用于拟合的点少于 15 个",
      angle_out_of_range: "角度小于 5° 或大于 175°",
      near_border: "液滴一端距图像边界不足图像宽度的 5 %",
      edge_below_baseline: "液滴下方、基线以下存在一条边缘，基线位置可能有误。多数情况下是相机俯视基底，基线落在基底远端边缘上，角度偏低；液滴有深色倒影时，基线也可能过低，角度偏高。请调平相机或手动指定基线",
      baseline_residual: "基底边缘不平直，边缘点与基线的偏差超过 2 px",
      baseline_sides_disagree: "左右两侧基底得到的基线不一致，在液滴中心处相差超过 10 px",
      baseline_one_side: "仅在一侧检测到基底边缘，另一侧角度的误差可能超过其不确定度",
      baseline_off_edge: "指定的基线与图像中的基底边缘相距过远",
      roi_cuts_substrate: "所选区域截去了用于拟合基线的基底；液滴旁应保留 80 px",
      roi_moves_baseline: "整幅图像的基线在此处不适用，基线仅由所选区域确定",
      larger_drop_cut: "存在被图像边界或所选区域截断的较大物体；结果对应较小的完整液滴",
      near_neighbour: "--all-drops：与相邻液滴距离过近，该液滴旁的基底不足",
      size_impossible: "计算所得液滴高度超过该液体（未指定时按水计算）的理论上限；比例尺、体积或针头外径有误。输入偏差较小时，可能产生 poor_fit 警告，也可能没有警告",
      scales_disagree: "--all-drops 与 --volume-ul 同时使用：各液滴体积不可能均为该值，尺寸和角度存在偏差",
      gravity_unknown: "未提供体积、比例尺或针头外径，重力影响由形状估计",
      foot_not_found: "轮廓与基底直接相接，底部无平缓段",
      soft_substrate_edge: "基底边缘模糊，其高度的确定性较低",
      baseline_from_gap_tips: "液滴中部宽于底部，基线取自其下方左右两道暗缝的尖端",
      baseline_from_mirror_plane: "基线取液滴与其倒影的中间位置",
      baseline_given: "基线由用户指定",
    },
  },
};

const $ = (id) => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const SIZES = ["--volume-ul", "--scale", "--needle-mm"];

let samples = []; // { key, name, url, bytes, options, result }, the result as measured when the site was built
let lang = "en";
let sample = null; // key of the chosen example, null when `own` is chosen
let own = null; // { name, url, bytes } once the visitor has opened a photo
let shown = null; // { sample, photo, options, result, url, size }: what the page shows; result is null while a new photo is measured
let view = "drop";
let status = null; // { key of TEXT, detail }

const t = (key, ...args) => (args.length ? TEXT[lang][key](...args) : TEXT[lang][key]);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  node.append(...children);
  return node;
}

// ---- settings <-> arguments of `dropangle measure`

function options() {
  const liquid = $("liquid").value;
  const out = [];
  if ($("size-kind").value) out.push($("size-kind").value, $("size").value);
  if (liquid === "other") out.push("--density-surface-tension", $("density").value, $("tension").value);
  else if (liquid !== "water") out.push("--liquid", liquid);
  if ($("several").checked) out.push("--all-drops");
  return out;
}

function setSize(kind, value) {
  $("size-kind").value = kind;
  $("size").value = value;
  syncForm();
}

function syncForm() {
  const kind = $("size-kind").value;
  $("size").hidden = !kind;
  $("size").required = Boolean(kind);
  $("size").setAttribute("aria-label", $("size-kind").selectedOptions[0].textContent);
  const other = $("liquid").value === "other";
  $("other").hidden = !other;
  for (const id of ["density", "tension"]) $(id).required = other;
  $("size").disabled = !kind; // a field that is hidden must not block the form
  for (const id of ["density", "tension"]) $(id).disabled = !other;
}

function basis(options) {
  const after = (flag) => options[options.indexOf(flag) + 1];
  const liquid = options.includes("--density-surface-tension") ? t("entered") : t("liquids")[options.includes("--liquid") ? after("--liquid") : "water"];
  const size = SIZES.find((flag) => options.includes(flag));
  return size ? t("given")[size](liquid, after(size)) : liquid;
}

function command(name, options) {
  let file = name.startsWith("-") ? `./${name}` : name;
  if (/["$`\\!]/.test(file)) file = `'${file.replaceAll("'", "'\\''")}'`;
  else if (!/^[\w@%+=:,./-]+$/.test(file)) file = `"${file}"`;
  return ["dropangle measure", file, ...options].join(" ");
}

// ---- Python in a worker

let worker = null;
let engine = "off"; // off, loading, ready
let request = 0; // counts what the visitor asks for: whatever comes back for an earlier number is dropped
let pending = null; // the job the worker has been given

function busy(on) {
  const run = $("run");
  if (on && !run.disabled) run.hadFocus = document.activeElement === run;
  run.disabled = on;
  if (!on && run.hadFocus && document.activeElement === document.body) run.focus({ preventScroll: true });
  document.querySelector(".result").setAttribute("aria-busy", on);
}

function startEngine() {
  if (worker) return;
  engine = "loading";
  worker = new Worker("worker.js", { type: "module" });
  worker.onmessage = ({ data }) => {
    if (data.failed) return engineFailed(data.failed);
    if (data.ready) {
      engine = "ready";
      if (status?.key === "loading") setStatus(pending ? "running" : null);
    } else if (data.crashed) {
      stopEngine();
      if (pending && data.id === pending.id) finish(pending, { drops: [], failures: [{ source: pending.photo.name, message: data.crashed, reason: "crashed" }], printed: "", csv: "", size: null, preview: null });
      else if (pending) measure(); // the photo chosen meanwhile was waiting for the same worker
    } else if (pending && data.id === pending.id) finish(pending, data.result);
  };
  worker.onerror = (e) => engineFailed(e.message ?? "");
}

function stopEngine() {
  worker.terminate();
  worker = null;
  engine = "off";
}

function engineFailed(why) {
  stopEngine();
  pending = null;
  busy(false);
  setStatus("engineFailed", why);
}

function measure() {
  const photo = sample ? samples.find((s) => s.key === sample) : own;
  pending = { id: ++request, sample: null, photo, options: options() };
  busy(true);
  startEngine();
  setStatus(engine === "ready" ? "running" : "loading");
  worker.postMessage({ id: pending.id, name: photo.name, bytes: photo.bytes, options: pending.options });
}

async function finish(job, result) {
  pending = null;
  if (!await show({ ...job, result })) return;
  setStatus(String(options()) === String(job.options) ? null : "changed");
  busy(false);
  reveal();
}

function setStatus(key, detail = "") {
  status = key ? { key, detail } : null;
  showStatus();
}

function showStatus() {
  const text = status ? `${t(status.key)} ${status.detail}`.trim() : "";
  const opening = shown && !shown.result; // a photo without a result yet: the line beside it says how far it is
  $("status").textContent = opening ? "" : text;
  $("status").classList.toggle("error", ["engineFailed", "unreadable"].includes(status?.key));
  if (opening) $("reading").textContent = text || t("waiting");
}

// ---- choosing a photo

function stop() {
  pending = null;
  busy(false);
  setStatus(null);
  return ++request;
}

function chooseSample(key) {
  stop();
  sample = key;
  const s = samples.find((x) => x.key === key);
  $("liquid").value = "water";
  $("several").checked = false;
  setSize(s.options[0] ?? "", s.options[1] ?? "");
  marks();
  return show({ sample: key, photo: s, options: s.options, result: s.result });
}

async function chooseFile(file) {
  if (!file) return;
  const now = stop();
  busy(true);
  const bytes = await file.arrayBuffer().catch(() => null); // a folder, or a file that is gone
  if (now !== request) return;
  if (!bytes) {
    busy(false);
    return setStatus("unreadable");
  }
  if (sample) setSize("", ""); // that of the example; between photos of one's own it stays, and the result names it
  sample = null;
  if (own) URL.revokeObjectURL(own.url);
  own = { name: file.name, url: URL.createObjectURL(file), bytes };
  marks();
  if (!await show({ sample: null, photo: own, options: [], result: null })) return;
  reveal();
  if ($("settings").reportValidity()) return measure();
  busy(false);
}

function marks() {
  for (const b of document.querySelectorAll("[data-sample]")) b.setAttribute("aria-pressed", b.dataset.sample === sample);
  $("drop").classList.toggle("chosen", !sample);
  $("own-sub").textContent = own ? own.name : t("ownSub");
  $("file-name").textContent = (sample ? samples.find((s) => s.key === sample) : own).name;
}

// ---- results

/** Shows a photo and its result, unless another one was asked for meanwhile. Returns whether it did. */
async function show(next) {
  const now = request;
  const url = next.result?.preview ?? next.photo.url;
  const image = new Image();
  image.src = url;
  const seen = await image.decode().then(() => true, () => false);
  if (now !== request) return false;
  const size = next.result?.size ?? [image.naturalWidth, image.naturalHeight];
  shown = { ...next, url, size: seen ? size : null };
  view = "drop";
  render();
  return true;
}

function reveal() {
  const answer = $("failure").hidden ? [$("reading"), $("figure")] : [$("figure"), $("failure")];
  for (const node of answer) node.scrollIntoView({ block: "nearest" });
}

function render() {
  if (!shown) return;
  const { result } = shown;
  const drops = result?.drops ?? [];
  const failures = result?.failures ?? [];
  const some = drops.length > 0;
  const many = drops.length + failures.length > 1;
  const doubtful = failures.length > 0 || drops.some((d) => d.warnings.length);
  const on = basis(shown.options);
  if (!result) showStatus();
  else if (!some) $("reading").textContent = t("failed");
  else if (shown.sample) $("reading").textContent = t("readings")[shown.sample];
  else if (many) $("reading").textContent = t(doubtful ? "manyDoubtful" : "many", drops.length, drops.length + failures.length, on);
  else $("reading").textContent = t(doubtful ? "doubtful" : "fine", drops[0].mean, on);
  $("failure").hidden = !result || some;
  $("what-to-do").textContent = some ? "" : [...new Set(failures.map((f) => t("reasons")[f.reason]))].join(" ");
  $("message").textContent = some ? "" : failures.map((f) => f.message).join(" ");

  document.querySelector(".local").hidden = !some;
  $("numbers").hidden = !some;
  if (some) {
    const angle = (side) => (side ? [`${side.angle}°`, el("small", { textContent: ` ± ${side.uncertainty}°` })] : ["–"]);
    const length = (value, unit) => [value, el("small", { textContent: ` ${unit}` })];
    const columns = [
      ...(many ? [["drop", (d) => [number(d)]]] : []),
      ["left", (d) => angle(d.left)], ["right", (d) => angle(d.right)], ["mean", (d) => [`${d.mean}°`]],
      ...(drops[0].sizes ? [["base", (d) => length(d.sizes.base, "mm")], ["height", (d) => length(d.sizes.height, "mm")], ["volume", (d) => length(d.sizes.volume, "µL")]] : []),
    ];
    const cell = (key, content) => {
      const td = el("td", {}, ...content);
      td.dataset.label = t(key); // a phone shows it in place of the head
      return td;
    };
    $("numbers").replaceChildren(
      el("thead", {}, el("tr", {}, ...columns.map(([key]) => el("th", { textContent: t(key) })))),
      el("tbody", {}, ...drops.map((d) => el("tr", {}, ...columns.map(([key, content]) => cell(key, content(d)))))));
    $("command").textContent = `$ ${command(shown.photo.name, shown.options)}\n${result.printed}`;
  }

  const items = [];
  for (const d of drops) {
    for (const [kind, flags] of [["warning", d.warnings], ["note", d.notes]]) {
      for (const flag of flags) {
        const [side, name] = flag.includes(":") ? flag.split(":") : [null, flag];
        items.push([kind, `${many ? `${number(d)} ` : ""}${side ? t("side", name, side) : name}`, t("flags")[name]]);
      }
    }
  }
  if (some) for (const f of failures) items.push(["warning", t("notMeasured", number(f)), `${t("reasons")[f.reason]} ${f.reason === "other" ? f.message : ""}`]);
  items.sort((a, b) => (a[0] === "note") - (b[0] === "note"));
  $("flags").replaceChildren(...items.map(([kind, title, text]) => el("li", { className: kind },
    el("i", { textContent: t(kind) }), el("b", { textContent: title }), `${lang === "zh" ? "：" : ": "}${text}`)));
  draw();
}

const number = (d) => `#${d.source.split("#").at(-1)}`;

// ---- the photo, and what was measured drawn on it, both in pixels of the photo file

function part(drops, [width, height]) {
  if (view === "whole" || !drops.length) return [-0.5, -0.5, width - 0.5, height - 0.5];
  const [xs, ys] = [0, 1].map((i) => drops.flatMap((d) => d.crop.map((corner) => corner[i])));
  const crop = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  if (view === "drop") return crop;
  const [w, h] = [(crop[2] - crop[0]) * 0.28, (crop[3] - crop[1]) * 0.28];
  const [x, y] = drops[0][view].contact;
  return [x - w / 2, y - h / 2, x + w / 2, y + h / 2];
}

function draw() {
  const { size, result } = shown;
  const drops = result?.drops ?? [];
  $("figure").hidden = !size;
  if (!size) return;
  if (drops.length !== 1 && view !== "whole") view = "drop";
  const [x0, y0, x1, y1] = part(drops, size);
  const [w, h] = [x1 - x0, y1 - y0];
  $("photo").style.setProperty("--ratio", w / h);
  $("picture").src = shown.url;
  Object.assign($("picture").style, {
    left: `${(100 * (-0.5 - x0)) / w}%`, top: `${(100 * (-0.5 - y0)) / h}%`,
    width: `${(100 * size[0]) / w}%`, height: `${(100 * size[1]) / h}%`,
  });
  $("drawing").setAttribute("viewBox", `${x0} ${y0} ${w} ${h}`);
  $("drawing").setAttribute("aria-label", $("reading").textContent);
  const visible = $("drawn").checked ? drops : [];
  $("drawing").replaceChildren(...visible.flatMap(drawing));
  const tag = ([x, y], short, ...content) => el("span", { at: [(x - x0) / w, (y - y0) / h], short }, ...content);
  const sides = ["left", "right"].filter((side) => view === side || !["left", "right"].includes(view));
  $("tags").replaceChildren(...visible.flatMap((d) => (drops.length > 1 ? [tag(middle(d.baseline), number(d), `${number(d)} ${d.mean}°`)]
    : sides.filter((side) => d[side]).map((side) => tag(d[side].contact, "", `${d[side].angle}°`, el("small", { textContent: ` ± ${d[side].uncertainty}°` }))))));
  placeTags();
  $("views").hidden = !drops.length;
  for (const b of document.querySelectorAll("[data-view]")) {
    b.setAttribute("aria-pressed", b.dataset.view === view);
    b.hidden = ["left", "right"].includes(b.dataset.view) && !(drops.length === 1 && drops[0][b.dataset.view]);
  }
  document.querySelector(".legend").hidden = !drops.length;
}

const middle = ([a, b]) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];

/** Puts each label below its point, inside the photo and clear of its neighbours; above the point where there is no room below. */
function placeTags() {
  const gap = 4;
  const [width, height] = [$("photo").clientWidth, $("photo").clientHeight];
  const tags = [...$("tags").children].sort((a, b) => a.at[0] - b.at[0]);
  const needed = () => tags.reduce((sum, tag) => sum + tag.offsetWidth + gap, gap);
  if (tags.length > 2 && needed() > width) for (const tag of tags) tag.textContent = tag.short; // the table has the angles
  const left = [];
  let free = gap;
  tags.forEach((tag, i) => {
    left[i] = Math.max(free, tag.at[0] * width - tag.offsetWidth / 2);
    free = left[i] + tag.offsetWidth + gap;
  });
  free = width - gap;
  for (let i = tags.length - 1; i >= 0; i--) {
    left[i] = Math.min(left[i], free - tags[i].offsetWidth);
    free = left[i] - gap;
  }
  tags.forEach((tag, i) => {
    const y = tag.at[1] * height;
    const below = y + 13;
    tag.style.left = `${left[i]}px`;
    tag.style.top = `${below + tag.offsetHeight + gap <= height ? below : Math.max(gap, y - 13 - tag.offsetHeight)}px`;
  });
}

function drawing(d) {
  const path = (name, ...parts) => {
    const node = document.createElementNS(SVG, "path");
    node.setAttribute("class", name);
    node.setAttribute("d", parts.join(""));
    return node;
  };
  const line = (points) => `M${points.map((p) => p.join(" ")).join("L")}`;
  const [a, b] = d.baseline;
  const far = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const along = [(b[0] - a[0]) / far, (b[1] - a[1]) / far];
  const length = 0.18 * (d.crop[1][0] - d.crop[0][0]);
  const nodes = [path("outline", line(d.outline)), path("halo", line(d.baseline)), path("baseline", line(d.baseline))];
  for (const side of ["left", "right"].filter((s) => d[s])) {
    const { contact: c, tangent, curve, fitted } = d[side];
    const at = (direction, k) => [c[0] + k * direction[0], c[1] + k * direction[1]];
    const touching = line([at(tangent, -0.25 * length), at(tangent, length)]);
    const r = 0.4 * length;
    const inward = side === "left" ? 1 : -1;
    nodes.push(path("curve", line(curve)), ...(fitted.length ? [path("fitted", line(fitted))] : []),
      path("halo", touching), path("tangent", touching),
      path("arc", `M${at(along, inward * r).join(" ")}A${r} ${r} 0 0 ${side === "left" ? 0 : 1} ${at(tangent, r).join(" ")}`),
      path("point", `M${c.join(" ")}l0 0`), path("point", `M${c.join(" ")}l0 0`));
  }
  return nodes;
}

// ---- language and wiring

function setLang(next) {
  lang = next;
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  document.title = `dropangle: ${t("title")}`;
  for (const node of document.querySelectorAll("[data-t]")) node.textContent = t(node.dataset.t);
  for (const node of document.querySelectorAll("[data-label-key]")) node.setAttribute("aria-label", t(node.dataset.labelKey));
  for (const option of $("liquid").options) option.textContent = option.value === "other" ? t("other") : t("liquids")[option.value];
  $("lang").textContent = lang === "zh" ? "English" : "中文";
  syncForm();
  if (sample || own) marks();
  showStatus();
  render();
}

function remembered() {
  const asked = new URLSearchParams(location.search).get("lang");
  if (Object.hasOwn(TEXT, asked)) return asked;
  try {
    const kept = localStorage.getItem("lang");
    if (Object.hasOwn(TEXT, kept)) return kept;
  } catch { /* storage is blocked */ }
  return navigator.language.startsWith("zh") ? "zh" : "en";
}

$("lang").onclick = () => {
  setLang(lang === "zh" ? "en" : "zh");
  try { localStorage.setItem("lang", lang); } catch { /* storage is blocked */ }
};
for (const b of document.querySelectorAll("[data-sample]")) b.onclick = async () => { if (await chooseSample(b.dataset.sample)) reveal(); };
for (const b of document.querySelectorAll("[data-view]")) b.onclick = () => { view = b.dataset.view; draw(); };
$("drawn").onchange = draw;
$("file").onclick = startEngine; // Python loads while the visitor looks for the photo
$("file").onchange = (e) => { chooseFile(e.target.files[0]); e.target.value = ""; };
for (const type of ["dragenter", "dragover", "dragleave", "drop"]) {
  addEventListener(type, (e) => {
    if (!e.dataTransfer.types.includes("Files")) return;
    e.preventDefault();
    $("drop").classList.toggle("over", type === "dragenter" || type === "dragover");
    if (type === "dragenter") startEngine();
    if (type === "drop") chooseFile(e.dataTransfer.files[0]);
  });
}
$("settings").onsubmit = (e) => { e.preventDefault(); measure(); };
$("settings").addEventListener("input", () => {
  syncForm();
  startEngine();
  if (!pending) setStatus("changed");
});
$("save-csv").onclick = () => {
  const url = URL.createObjectURL(new Blob([shown.result.csv], { type: "text/csv" }));
  el("a", { href: url, download: `${shown.photo.name.replace(/\.[^.]*$/, "")}_angles.csv` }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
new ResizeObserver(placeTags).observe($("photo"));

const data = await (await fetch("data.json")).json();
samples = await Promise.all(data.samples.map(async (s) => {
  const photo = await (await fetch(`photos/${s.name}`)).blob();
  return { ...s, bytes: await photo.arrayBuffer(), url: URL.createObjectURL(photo) };
}));
TEXT.en.flags = data.flags;
$("version").textContent = data.version;
$("liquid").append(...[...data.liquids, "other"].map((name) => el("option", { value: name })));
for (const s of samples) document.querySelector(`[data-sample=${s.key}] img`).src = s.url;
setLang(remembered());
await chooseSample(samples[0].key);
document.body.dataset.ready = "";
