window.runCheck = async (scs, langs, sizes, font) => {
  const said = (e) => [...e.childNodes].map((n) => n.nodeType === 3 ? n.data : /^num/.test(n.className) ? n.getAttribute("aria-label") : said(n)).join("").slice(0, 30);
  const f = document.getElementById("f"), out = [], wait = (ms) => new Promise((r) => setTimeout(r, ms));
  for (const sc of scs) for (const lg of langs) {
    localStorage.setItem("dash-lang", lg); await fetch("/set?s=" + sc);
    f.src = "about:blank"; await wait(30); f.src = "/?" + Math.random(); await new Promise((r) => f.onload = r);
    const d = f.contentDocument, w = f.contentWindow;
    if (font) { const st = d.createElement("style"); st.textContent = `body{font-family:${font}!important}`; d.head.append(st); }
    for (let i = 0; i < 60 && !d.querySelector("#kvCpu dd"); i++) await wait(50);
    for (const [W, H] of sizes) {
      f.style.width = W + "px"; f.style.height = H + "px"; await wait(90); await new Promise((r) => w.requestAnimationFrame(() => w.requestAnimationFrame(r)));
      const bad = [], b = d.body;
      const sh = d.querySelector(".sheet"); if (b.classList.contains("long")) bad.push("long"); if (sh.scrollHeight > sh.clientHeight + 3) bad.push("sheet+" + (sh.scrollHeight - sh.clientHeight)); if (b.scrollHeight > H + 1) bad.push("tall+" + (b.scrollHeight - H)); if (b.scrollWidth > W + 1) bad.push("wide+" + (b.scrollWidth - W));
      const vis = (e) => e.offsetParent !== null && !(e.id === "mapCap" && sc === "llama") && !(e.tagName === "B" && e.closest(".goals")) || e.closest("svg");
      for (const e of d.querySelectorAll(".kv dd,.kv dt,.s p,.say,.map p,.cap,.big,.hero,.conn,.name h1,.card h2 span,.goals b,.goals span,.svc,.by")) if (vis(e) && e.scrollWidth > e.clientWidth + 1) bad.push((e.id || e.closest("[id]").id + " " + (e.previousElementSibling ? said(e.previousElementSibling) : e.className)) + " «" + said(e) + "» " + e.scrollWidth + ">" + e.clientWidth);
      for (const e of d.querySelectorAll(".kv>div")) if (vis(e) && false) bad.push("touch " + e.textContent);
      for (const c of d.querySelectorAll(".card")) if (c.offsetParent) { const cr = c.getBoundingClientRect(); for (const k of c.children) if (!k.classList.contains("ring") && k.getBoundingClientRect().bottom > cr.bottom - 4) bad.push("out " + (k.id || k.className)); }
      const st = d.getElementById("chart").getBoundingClientRect().height; if (st < 60 && !b.classList.contains("rest")) bad.push("strip " + Math.round(st));
      const md = d.querySelector(".mid"), nt = d.querySelector(".net"); if (md.offsetParent) { const a = nt.getBoundingClientRect(), pr = [...nt.querySelectorAll("p")].map((p) => p.getBoundingClientRect()), cv = nt.querySelector("canvas").getBoundingClientRect(); if (nt.scrollHeight > nt.clientHeight + 1 || pr[1].bottom > a.bottom + 1 || pr[0].bottom > pr[1].top + 1 || a.height < 34) bad.push("net " + Math.round(a.height)); const dl = d.getElementById("dial").getBoundingClientRect(), tm = d.querySelector(".time").getBoundingClientRect(); if (tm.width > dl.width * 0.68) bad.push("time " + Math.round(100 * tm.width / dl.width) + "%"); for (const e of nt.querySelectorAll("b")) { const r = d.createRange(); r.selectNodeContents(e); if (r.getBoundingClientRect().right > cv.left - 2) bad.push("net text on chart"); } } if (md.offsetParent && md.scrollHeight > md.clientHeight + 2) bad.push("mid+" + (md.scrollHeight - md.clientHeight)); for (const e of d.querySelectorAll("#clock,#kvMid>div,#kvMid dt,#date,.net b")) if (md.offsetParent && (e.scrollWidth > e.clientWidth + 1)) bad.push("mid wide " + e.textContent);
      const mp = d.getElementById("map").getBoundingClientRect();
      if (bad.length) out.push(`${sc}/${lg} ${W}x${H}: ${bad.join(" | ")}`);
      else if (sc === "one" && lg === "zh") out.push(`ok ${W}x${H} strip ${Math.round(st)} map ${Math.round(mp.width)}x${Math.round(mp.height)} f${b.className.split("f").length-1}`);
    }
  }
  return out;
};
window.SIZES = [[360,640],[360,740],[375,667],[390,664],[390,844],[412,785],[412,915],[768,1024],[820,1180],[667,375],[740,320],[800,300],[844,340],[844,390],[915,412],[932,430],[1024,768],[1280,720],[1366,768],[1920,1080]];
