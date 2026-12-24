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
      gravity: "No volume was given, so dropangle had to estimate from the shape how much gravity flattens this drop. It warns that the estimate is loose. This drop has 4 µL: choose the drop volume on the form, enter 4 and press Measure, and the warning goes away.",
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
    limits: "The ± says how far the angle moves when the fit and the substrate line move a little. It is not the whole error: on photographs, the difference to other methods is often larger. A camera that looks down on the substrate, a wrong liquid, a translucent drop, or glare at its foot can give a wrong angle without a warning. The README on GitHub says by how much.",
    credit: "The three example photos are water drops on an aluminium alloy, from the benchmark of this project,",
  },
  zh: {
    title: "这滴液体的接触角是多少？",
    lead: "接触角反映液体润湿固体表面的程度，角度越小，润湿越好。dropangle 从侧面照片测量液滴两侧的接触角，给出不确定度，并在结果可能有错时发出警告。计算全部在这个浏览器标签页里完成。",
    source: "GitHub 源代码", photos: "照片",
    s1: "清晰的照片", s1sub: "水，8 µL",
    s2: "基底不平", s2sub: "水，12 µL，有警告",
    s3: "没有给出体积", s3sub: "水，有警告",
    own: "用自己的照片", ownSub: "选择或拖入 PNG、JPEG、BMP、TIFF，照片不会离开你的设备",
    readings: {
      clean: "这里没有警告：绿线落在基底上，拟合曲线在两侧都贴合液滴轮廓。这里给出了体积，所以 dropangle 还能算出液滴的尺寸。",
      edge: "基底不是一条直线，它在右侧向上翘，左右两侧定出的基线对不上，所以 dropangle 发出警告。使用这两个角度之前，先仔细看液滴的两端。",
      gravity: "这里没有给出体积，dropangle 只能从形状估计重力把液滴压扁了多少，并警告这个估计不够准。这滴水其实是 4 µL：在“已知的尺寸信息”里选“液滴体积”，填 4，再点“测量”，警告就会消失。",
    },
    fine: (mean, liquid) => `平均接触角 ${mean}°，按${liquid}计算。dropangle 没有发现可疑之处，但它不可能发现每一个问题：请确认绿线落在基底上。`,
    doubtful: (mean, liquid) => `平均接触角 ${mean}°，按${liquid}计算。这个结果有可疑之处，使用前请先看图下方的警告。`,
    many: (n, all, liquid) => `${all} 个液滴测出了 ${n} 个，按${liquid}计算。请逐个确认绿线落在基底上。`,
    manyDoubtful: (n, all, liquid) => `${all} 个液滴测出了 ${n} 个，按${liquid}计算。有警告，使用这些角度前请先看图下方的警告。`,
    failed: "这张照片测不出来。", waiting: "照片已打开。请检查设置，然后点“测量”。",
    outline: "轮廓", fit: "拟合", baseline: "基线", drawn: "显示标注",
    view: "显示范围", viewDrop: "液滴", viewLeft: "左端", viewRight: "右端", viewWhole: "整张照片",
    drop: "液滴", left: "左", right: "右", mean: "平均", base: "底宽", height: "高度", volume: "体积",
    warning: "警告", note: "说明", side: (flag, side) => `${flag}（${side === "left" ? "左侧" : "右侧"}）`, notMeasured: (source) => `${source} 没有测出来`,
    liquid: "液体", other: "其他液体", entered: "你填写的液体",
    density: "密度（kg/m³）", tension: "表面张力（mN/m）",
    liquids: { water: "水", diiodomethane: "二碘甲烷", formamide: "甲酰胺", "ethylene-glycol": "乙二醇", glycerol: "甘油", "1-bromonaphthalene": "1-溴萘", hexadecane: "十六烷" },
    given: { "--volume-ul": (liquid, v) => `${liquid}、体积 ${v} µL `, "--scale": (liquid, v) => `${liquid}、比例尺 ${v} 像素/mm `, "--needle-mm": (liquid, v) => `${liquid}、针头外径 ${v} mm ` },
    size: "已知的尺寸信息", sizeNone: "都不知道", sizeVolume: "液滴体积（µL）：", sizeScale: "比例尺（像素/mm）：", sizeNeedle: "针头外径（mm）：",
    sizeWhy: "有了它，dropangle 才知道重力把液滴压扁了多少。不填时只能从形状估计，也不给出尺寸。",
    several: "照片里有多个液滴，逐个测量",
    run: "测量", changed: "点“测量”，按新的设置重新计算。",
    loading: "正在把 Python 载入本页，约 34 MB，只需一次……", running: "测量中……",
    unreadable: "浏览器读不了它。请选择一张照片，不要选文件夹。",
    engineFailed: "Python 载入失败，可能是当前网络访问不了 cdn.jsdelivr.net。请换个网络再点“测量”，或者按 GitHub 上 README 的说明装到自己的电脑上使用。",
    reasons: {
      several: "照片里有多个液滴。勾选“照片里有多个液滴，逐个测量”，再测一次。",
      edge: "没有找到平直的基底边缘。液滴旁边要能看到基底的边缘，而且基底要比背景暗。在自己的电脑上，还可以用 dropangle pick 手动画出基线。",
      cut: "液滴碰到了照片边缘。照片里要有完整的液滴，两侧还要露出一段基底。",
      touching: "两个液滴连在一起，中间的基底被挡住了。液滴之间要留出空隙。",
      light: "对比度太低，或者是暗背景上的亮液滴。请从液滴背后打光，让液滴在亮背景前呈暗色。",
      nothing: "没有找到液滴。需要从侧面拍摄基底上的液滴，液滴较暗，背景较亮。",
      needle: "液滴上方看不到针头。请改填体积或比例尺。",
      overlay: "这是 dropangle 保存的结果图。请打开原始照片。",
      file: "dropangle 读不了这个文件。支持 PNG、JPEG、BMP 和 TIFF。iPhone 拍的照片常是 HEIC 格式，请先导出为 JPEG。",
      small: "照片或其中的液滴太小。请靠近一些拍，或者提高分辨率。",
      shape: "没有液滴形状能拟合上。如果填了体积、比例尺或针头外径，请核对数值；否则看看液滴根部有没有反光或倒影。",
      other: "dropangle 给出的原因：",
      crashed: "Python 运行出错，可能是照片太大，浏览器内存不够。请把照片缩小后再试。",
    },
    localTitle: "在自己的电脑上做同样的测量",
    localText: "按 GitHub 上 README 的说明用 pip 安装 dropangle，然后在照片所在的文件夹里输入下面的命令。得到的数字相同，偶尔有一个在最后一位差 1。",
    saveCsv: "保存表格（CSV）",
    limitsTitle: "什么时候不能相信它",
    limits: "± 表示拟合范围和基线稍有变动时角度会变多少，并不是全部误差：在真实照片上，与其他方法的差异往往比它大。相机俯拍基底、选错液体、液滴半透明，或者液滴根部有反光时，角度可能出错却没有警告。具体会差多少，见 GitHub 上的 README。",
    credit: "三张示例照片是铝合金上的水滴，来自本项目的基准数据，许可证为",
    flags: {
      uncertain: "这一侧的不确定度超过 4°",
      asymmetric: "左右两侧相差超过 10°",
      one_side_failed: "只测出了一侧，平均值就是这一侧的角度",
      gravity_uncertain: "没有给出体积或比例尺，仅凭形状定不准重力的影响，由此带来的角度不确定度超过 2°；请给出体积或比例尺",
      gravity_bias: "仅 circle 方法：重力压扁了这个液滴，圆拟合的结果偏低；请改用 auto",
      large_foot: "轮廓根部的平缓段超过液滴高度的 24 %；紧贴基底处的角度可能相差很大",
      poor_fit: "拟合曲线偏离轮廓超过 1.5 px",
      few_points: "拟合用到的点少于 15 个",
      angle_out_of_range: "角度小于 5° 或大于 175°",
      near_border: "液滴的一端距照片边缘不到照片宽度的 5 %",
      baseline_residual: "基底边缘不直，边缘点偏离基线超过 2 px",
      baseline_sides_disagree: "液滴左右两侧的基底各定出一条线，两条线在液滴中心处相差超过 10 px",
      baseline_one_side: "只在一侧找到了基底边缘；另一侧角度的误差可能超过它的不确定度",
      baseline_off_edge: "你给的基线离照片里的基底边缘太远",
      roi_cuts_substrate: "你选的区域去掉了用来定基线的基底；液滴旁边请留出 80 px",
      roi_moves_baseline: "基线只由你选的区域定出，因为整张照片的基线在这里不适用",
      larger_drop_cut: "有一个更大的物体被照片边缘或你选的区域切断；这里的角度属于较小的完整液滴",
      near_neighbour: "--all-drops：相邻液滴太近，这个液滴旁边露出的基底太少",
      size_impossible: "算出的液滴高度超过了这种液体（没有指定时按水）的液滴所能达到的最大高度；比例尺、体积或针头外径有误。这些数值只错一点时不会有警告",
      scales_disagree: "--all-drops 加 --volume-ul：这些液滴不可能都是这个体积，尺寸和角度都有偏差",
      gravity_unknown: "没有给出体积、比例尺或针头外径，重力的影响由形状估计",
      foot_not_found: "轮廓直接接到基底，根部没有平缓段",
      soft_substrate_edge: "基底边缘模糊，它的高度不太确定",
      baseline_from_gap_tips: "液滴中部比底部宽（侧面悬出），基线穿过它下方左右两道暗缝的尖端",
      baseline_from_mirror_plane: "基线取在液滴和倒影的正中间",
      baseline_given: "基线由你给出",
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
