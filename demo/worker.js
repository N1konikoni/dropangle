// Runs dropangle in Python inside the browser. The photo is written to this worker's memory and goes nowhere else.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const UNUSED = ["networkx", "imageio", "pywavelets"]; // scikit-image lists them, but dropangle's measuring never imports them: 12 MB

async function get(url) {
  const answer = await fetch(url);
  if (!answer.ok) throw new Error(`${url}: HTTP ${answer.status}`);
  return answer;
}

async function start() {
  const [{ loadPyodide }, lock, zip] = await Promise.all([import(`${PYODIDE}pyodide.mjs`),
    get(`${PYODIDE}pyodide-lock.json`).then((r) => r.json()), get("dropangle.zip").then((r) => r.arrayBuffer())]);
  const skimage = lock.packages["scikit-image"];
  skimage.depends = skimage.depends.filter((name) => !UNUSED.includes(name));
  const python = await loadPyodide({ lockFileContents: lock, packageBaseUrl: PYODIDE });
  await python.loadPackage("scikit-image");
  python.unpackArchive(zip, "zip");
  python.FS.mkdirTree("/photos");
  return { python, run: python.pyimport("app").run_json };
}

const engine = start();
engine.then(() => postMessage({ ready: true }), (e) => postMessage({ failed: String(e) }));

onmessage = async ({ data: { id, name, bytes, options } }) => {
  const { python, run } = await engine;
  const path = `/photos/${name.replaceAll("/", "_")}`;
  try {
    python.FS.writeFile(path, new Uint8Array(bytes));
    const result = JSON.parse(run(path, JSON.stringify(options)));
    python.FS.unlink(path);
    postMessage({ id, result });
  } catch (e) { // such as a photo too large for the browser's memory: the page starts a new worker
    postMessage({ id, crashed: String(e.message ?? e).trim().split("\n").at(-1) });
  }
};
