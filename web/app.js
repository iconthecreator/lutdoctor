const REPO = "https://github.com/iconthecreator/lutdoctor";
const BIGGEST_FILE = 80 * 1024 * 1024;
const VERDICT = {
  ok: "No problems found",
  warnings: "It loads, but look at this",
  broken: "Broken",
};
const LEVEL = { error: "Fault", warning: "Check", info: "Note" };

const drop = document.querySelector("#drop");
const picker = document.querySelector("#picker");
const engineStatus = document.querySelector("#engine");
const results = document.querySelector("#results");
const cards = new Map();
let nextId = 1;

const worker = new Worker(new URL("worker.js", import.meta.url), { type: "module" });

function engineFailed() {
  engineStatus.textContent =
    "The checker could not start. Check your internet connection and reload the page.";
  for (const card of cards.values()) setVerdict(card, "broken", "Could not check this file");
  cards.clear();
}
worker.onerror = engineFailed;
worker.onmessage = ({ data }) => {
  if (data.type === "ready") engineStatus.textContent = "Ready.";
  else if (data.type === "failed") engineFailed();
  else {
    const card = cards.get(data.id);
    cards.delete(data.id);
    if (!card) return;
    const name = card.querySelector("h2").textContent;
    if (data.type === "report") showReport(card, data.report, name);
    else showCrash(card, data.message);
  }
};

// Always textContent, never innerHTML: names and lines come from strangers' files.
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function link(text, href) {
  const node = element("a", "", text);
  node.href = href;
  node.target = "_blank";
  node.rel = "noopener";
  return node;
}

function summary(text, description) {
  const box = element("div", "summary");
  box.append(element("p", "verdict", text));
  if (description) box.append(element("p", "description", description));
  return box;
}

function setVerdict(card, status, text, description) {
  card.dataset.status = status;
  // One update, so a screen reader announces the verdict and preview together.
  card.querySelector(".summary").replaceWith(summary(text, description));
}

function addCard(name) {
  const card = element("article", "card");
  // Keep the feedback links from talking over the result.
  card.setAttribute("aria-live", "off");
  const head = element("header");
  head.setAttribute("aria-live", "polite");
  head.setAttribute("aria-atomic", "true");
  head.append(element("h2", "", name), summary("Checking…"));
  card.append(head);
  card.dataset.status = "busy";
  results.prepend(card);
  return card;
}

function check(name, bytes) {
  const card = addCard(name);
  const extension = name.slice(name.lastIndexOf(".")).toLowerCase();
  const id = nextId++;
  cards.set(id, card);
  worker.postMessage({ id, extension, bytes }, bytes ? [bytes] : []);
  return card;
}

async function checkFiles(files) {
  let first;
  for (const file of files) {
    let card;
    if (!/\.(cube|3dl)$/i.test(file.name)) {
      card = addCard(file.name);
      setVerdict(card, "broken", "Not a .cube or .3dl file");
    } else if (file.size > BIGGEST_FILE) {
      card = addCard(file.name);
      setVerdict(card, "broken", "Too big to check in a browser");
    } else {
      try {
        card = check(file.name, await file.arrayBuffer());
      } catch {
        card = addCard(file.name);
        setVerdict(card, "broken", "Your browser could not open this file");
      }
    }
    first ??= card;
  }
  first?.scrollIntoView({ block: "nearest" });
}

function strip(colours) {
  const canvas = element("canvas");
  canvas.width = colours.length;
  canvas.height = 1;
  const context = canvas.getContext("2d");
  const image = context.createImageData(colours.length, 1);
  colours.forEach(([r, g, b], i) => image.data.set([r, g, b, 255], i * 4));
  context.putImageData(image, 0, 0);
  canvas.setAttribute("aria-hidden", "true");
  return canvas;
}

function chart(rows) {
  const figure = element("figure");
  for (const { name, before, after } of rows) {
    const row = element("div", "row");
    const strips = element("div", "strips");
    strips.append(strip(before), strip(after));
    row.append(element("span", "", name), strips);
    figure.append(row);
  }
  figure.append(element("figcaption", "",
    "Top half: before. Bottom half: after the LUT. These are ordinary video colours, " +
    "so a LUT made for log footage will look too strong here."));
  return figure;
}

function feedback(report) {
  const codes = report.issues.map((i) => i.code).join(", ") || "none";
  const details = `lutdoctor ${report.version}, ${report.kind || "unreadable file"}, ` +
    `result: ${report.status}, findings: ${codes}`;
  const wrong = new URLSearchParams({ template: "wrong-result.yml", details });
  const app = new URLSearchParams({ template: "app-report.yml", details });
  const box = element("footer");
  box.append(
    element("span", "", "Help improve this:"),
    link("This result is wrong", `${REPO}/issues/new?${wrong}`),
    link("How it loaded in my app", `${REPO}/issues/new?${app}`));
  return box;
}

function fixedCopy(name, text) {
  const button = element("button", "", "Download a fixed copy (red and blue swapped back)");
  const note = element("p", "kind",
    "A few looks swap red and blue on purpose. If this one does, keep your original. " +
    "Your original file is not changed.");
  button.addEventListener("click", () => {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const download = element("a");
    download.href = url;
    download.download = name.replace(/\.\w+$/, "") + "-fixed.cube";
    download.click();
    // Not straight away: some browsers would cancel the download.
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  });
  const box = element("div");
  box.append(button, note);
  return box;
}

function showReport(card, report, name) {
  setVerdict(card, report.status, VERDICT[report.status], report.description);
  if (report.kind) card.append(element("p", "kind", `${report.kind} LUT`));
  if (report.issues.length) {
    const list = element("ul");
    for (const issue of report.issues) {
      const item = element("li", issue.level);
      const where = issue.line ? `Line ${issue.line}: ` : "";
      item.append(element("b", "", LEVEL[issue.level]),
        element("span", "", where + issue.message));
      list.append(item);
    }
    card.append(list);
  }
  if (report.fixed) card.append(fixedCopy(name, report.fixed));
  if (report.chart.length) card.append(chart(report.chart));
  card.append(feedback(report));
}

function showCrash(card, message) {
  setVerdict(card, "broken", "The checker itself failed on this file");
  const reason = message.trim().split("\n").pop().slice(0, 200);
  card.append(feedback({
    version: "web", kind: "", status: `crashed (${reason})`, issues: [] }));
}

picker.addEventListener("change", () => {
  checkFiles([...picker.files]);
  picker.value = "";
});
document.querySelector("#example").addEventListener("click", () => {
  check("example-warm-look.cube").scrollIntoView({ block: "nearest" });
});

// Accept a drop anywhere, so a near miss does not open the file in the browser.
let depth = 0;
function endDrag() {
  depth = 0;
  drop.classList.remove("over");
}
addEventListener("dragenter", (e) => {
  e.preventDefault();
  depth++;
  drop.classList.add("over");
});
addEventListener("dragleave", () => { if (--depth <= 0) endDrag(); });
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => {
  e.preventDefault();
  endDrag();
  checkFiles([...e.dataTransfer.files]);
});
