// from the repository's root: node dev/shots.mjs out sc/lang/WxH/scheme ... : screenshots in an own headless browser with an own temporary profile
import { spawn } from "node:child_process"; import { mkdtempSync, writeFileSync, rmSync, mkdirSync } from "node:fs"; import { tmpdir } from "node:os"; import { join } from "node:path";
const [,, out, ...list] = process.argv; mkdirSync(out, { recursive: true });
const py = process.env.PORT ? spawn(process.env.PYTHON || "python", ["-X", "utf8", "demo.py", process.env.PORT], { stdio: "ignore" }) : null;
const base = process.env.BASE || `http://127.0.0.1:${process.env.PORT || 19941}`, dir = mkdtempSync(join(tmpdir(), "hive-")), p = spawn(process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe", ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${dir}`, "--no-first-run", "--hide-scrollbars", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const ws = await new Promise((r, j) => { let b = ""; p.stderr.on("data", (d) => { b += d; const m = b.match(/ws:\/\/\S+/); if (m) r(m[0]); }); setTimeout(() => j(new Error(b)), 15000); });
const tab = (await (await fetch(`http://127.0.0.1:${new URL(ws).port}/json`)).json()).find((t) => t.type === "page"), s = new WebSocket(tab.webSocketDebuggerUrl);
await new Promise((r) => (s.onopen = r));
let id = 0; const wait = new Map(); s.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id) { wait.get(d.id)(d.result || d.error); wait.delete(d.id); } else if (d.method === "Runtime.exceptionThrown") console.log("EXCEPTION", d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text); };
const call = (method, params = {}) => new Promise((r) => { wait.set(++id, r); s.send(JSON.stringify({ id, method, params })); }), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
try {
  await call("Page.enable"); await call("Runtime.enable"); if (py) await sleep(900);
  for (const x of list) {
    const [sc, lang, size, scheme = "dark", js = ""] = x.split("/"), [W, H] = size.split("x").map(Number), dpr = W < 700 || H < 450 ? 2 : 1;
    if (!process.env.BASE) await fetch(`${base}/set?s=${sc}&lang=${lang}`);
    await call("Emulation.setDeviceMetricsOverride", { width: W, height: H, deviceScaleFactor: dpr, mobile: W < 1000 });
    await call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: scheme }] });
    await call("Page.navigate", { url: base + "/" }); await sleep(400); await call("Runtime.evaluate", { expression: `localStorage.setItem("dash-lang","${lang}");location.reload()` }); await sleep(2900);
    if (js) { await call("Runtime.evaluate", { expression: decodeURIComponent(js), awaitPromise: true }); await sleep(300); }
    console.log((await call("Runtime.evaluate", { expression: "document.body.className + \" \" + JSON.stringify(window.LOG || \"\")", returnByValue: true })).result.value);
    const f = join(out, `${sc}-${lang}-${size}-${scheme}.png`); writeFileSync(f, Buffer.from((await call("Page.captureScreenshot", { format: "png" })).data, "base64")); console.log(f);
  }
} finally { p.kill(); if (py) py.kill(); await sleep(500); try { rmSync(dir, { recursive: true, force: true }); } catch {} }
process.exit(0);
