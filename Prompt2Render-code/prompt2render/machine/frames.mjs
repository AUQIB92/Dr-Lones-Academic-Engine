// node frames.mjs page.html outdir [--w 1080 --h 1920] --times 1,9,20 (stills) | --dur 54 --fps 30 (sequence f_0000.jpg)
// Poses the page with window.__at(t) and screenshots it; any page error or missing __at exits non-zero.
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
const [page, out] = process.argv.slice(2);
const arg = (n, d) => { const i = process.argv.indexOf("--" + n); return i > 0 ? process.argv[i + 1] : d; };
mkdirSync(out, { recursive: true });
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const prof = mkdtempSync(join(tmpdir(), "p2rf-"));
const port = 9300 + Math.floor(Math.random() * 500);
const proc = spawn(chrome, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, "--hide-scrollbars", "--force-device-scale-factor=1", "about:blank"], { stdio: "ignore" });
let tabs;
for (let i = 0; i < 60; i++) { try { tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (tabs.find((t) => t.type === "page")) break; } catch {} await new Promise((r) => setTimeout(r, 250)); }
const ws = new WebSocket(tabs.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0; const wait = new Map();
const pageErrors = [];
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.method === "Runtime.exceptionThrown") pageErrors.push(JSON.stringify(d.params.exceptionDetails).slice(0, 600)); if (wait.has(d.id)) { wait.get(d.id)(d); wait.delete(d.id); } };
const send = (method, params = {}) => new Promise((r) => { const i = ++id; wait.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
await send("Emulation.setDeviceMetricsOverride", { width: +arg("w", 1080), height: +arg("h", 1920), deviceScaleFactor: 1, mobile: false });
await send("Page.enable");
await send("Runtime.enable");
await send("Page.navigate", { url: "file://" + resolve(page) });
await new Promise((r) => setTimeout(r, 1500));
if (pageErrors.length) { console.error("page error: " + pageErrors[0]); proc.kill(); process.exit(2); }
const ev = async (e) => { const r = await send("Runtime.evaluate", { expression: e, awaitPromise: true, returnByValue: true }); if (r.result?.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 600)); return r.result?.result?.value; };
const shot = async (t, file) => {
  await ev(`window.__at(${t}); new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))`);
  const r = await send("Page.captureScreenshot", { format: "jpeg", quality: 94 });
  writeFileSync(file, Buffer.from(r.result.data, "base64"));
};
if (arg("times")) {
  const texts = {};
  for (const t of arg("times").split(",")) { await shot(+t, join(out, `t_${t}.jpg`)); texts[t] = await ev(`(document.querySelector("#readout")||{}).textContent||""`); }
  writeFileSync(join(out, "readouts.json"), JSON.stringify(texts));
}
else { const fps = +arg("fps", 30), n = Math.round(+arg("dur") * fps); for (let i = 0; i < n; i++) { await shot(i / fps, join(out, "f_" + String(i).padStart(4, "0") + ".jpg")); if (i % 150 === 0) console.log("frame", i, "/", n); } }
ws.close(); proc.kill();
console.log("done");
