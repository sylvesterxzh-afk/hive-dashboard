// from the repository's root: node dev/shots.mjs out sc/lang/WxH/scheme ... : screenshots in an own headless browser with an own temporary profile
import { spawn } from "node:child_process"; import { mkdtempSync, writeFileSync, rmSync, mkdirSync } from "node:fs"; import { tmpdir } from "node:os"; import { join } from "node:path";
// node check.mjs port langs scenario... : every size of check.js in an own headless browser against an own test server
const [,, port0, langs, ...scs] = process.argv; const py = spawn(process.env.PYTHON || "python", ["-X", "utf8", "demo.py", port0], { stdio: "ignore" });
const base = `http://127.0.0.1:${port0}`, dir = mkdtempSync(join(tmpdir(), "hive-")), p = spawn(process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe", ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${dir}`, "--no-first-run", "--hide-scrollbars", "--window-size=2000,1200", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const ws = await new Promise((r, j) => { let b = ""; p.stderr.on("data", (d) => { b += d; const m = b.match(/ws:\/\/\S+/); if (m) r(m[0]); }); setTimeout(() => j(new Error(b)), 15000); });
const tab = (await (await fetch(`http://127.0.0.1:${new URL(ws).port}/json`)).json()).find((t) => t.type === "page"), s = new WebSocket(tab.webSocketDebuggerUrl);
await new Promise((r) => (s.onopen = r));
let id = 0; const wait = new Map(); s.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id) { wait.get(d.id)(d.result || d.error); wait.delete(d.id); } else if (d.method === "Runtime.exceptionThrown") console.log("EXCEPTION", d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text); };
const call = (method, params = {}) => new Promise((r) => { wait.set(++id, r); s.send(JSON.stringify({ id, method, params })); }), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
try {
  await call("Page.enable"); await call("Runtime.enable"); for (let i = 0; i < 60; i++) { try { await fetch(base + "/check"); break; } catch { await sleep(150); } } await call("Page.navigate", { url: base + "/check" }); await sleep(900);
  const r = await call("Runtime.evaluate", { expression: `runCheck(${JSON.stringify(scs)}, ${JSON.stringify(langs.split(","))}, SIZES)`, awaitPromise: true, returnByValue: true });
  const all = r.result?.value || [JSON.stringify(r)], bad = all.filter((x) => !x.startsWith("ok"));
  console.log(`${scs} ${langs}: ${bad.length ? "\n  " + bad.join("\n  ") : "all " + scs.length * langs.split(",").length * 20 + " fit"}`);
  if (process.env.OK) console.log(all.filter((x) => x.startsWith("ok")).join("\n"));
} finally { p.kill(); py.kill(); await sleep(500); try { rmSync(dir, { recursive: true, force: true }); } catch {} }
process.exit(0);
