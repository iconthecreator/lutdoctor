// Runs the lutdoctor Python package in the browser, away from the page itself
// so the page never freezes. Files stay on the visitor's computer.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

// Every file in src/lutdoctor. tests/test_web.py checks this list is complete.
const MODULES = [
  "__init__", "__main__", "checks", "cli", "convert", "cube", "files", "model",
  "threedl",
];

async function fetchText(path) {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok) throw new Error(`Could not load ${path}`);
  return response.text();
}

async function start() {
  const [python, bridge, ...sources] = await Promise.all([
    loadPyodide(),
    fetchText("bridge.py"),
    ...MODULES.map((name) => fetchText(`../src/lutdoctor/${name}.py`)),
  ]);
  python.FS.mkdirTree("/app/lutdoctor");
  python.FS.mkdirTree("/luts");
  MODULES.forEach((name, i) =>
    python.FS.writeFile(`/app/lutdoctor/${name}.py`, sources[i]));
  python.FS.writeFile("/app/bridge.py", bridge);
  python.runPython("import sys; sys.path.insert(0, '/app')");
  return { python, bridge: python.pyimport("bridge") };
}

const ready = start();
ready.then(
  () => postMessage({ type: "ready" }),
  (error) => postMessage({ type: "failed", message: String(error) }),
);

onmessage = async ({ data: { id, extension, bytes } }) => {
  let path;
  let engine;
  try {
    engine = await ready;
    path = `/luts/${id}${extension}`;
    if (bytes) engine.python.FS.writeFile(path, new Uint8Array(bytes));
    else engine.bridge.make_example(path);
    postMessage({ type: "report", id, report: JSON.parse(engine.bridge.report(path)) });
  } catch (error) {
    postMessage({ type: "crashed", id, message: String(error) });
  } finally {
    if (engine && engine.python.FS.analyzePath(path).exists) {
      engine.python.FS.unlink(path);
    }
  }
};
