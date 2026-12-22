"""Hive Dashboard with made-up numbers: no model, graphics card or packages needed.

    python demo.py [port]          then open http://127.0.0.1:19941/
    /set?s=<scenario>&lang=en|zh   one, two, three, six, nine, prompt, idle, loading, llama, nomap, noload, offline, down, churn
"""
import json
import math
import os
import random
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SC = {"s": "one", "lang": "en"}
GOALS = {"en": ("Fill in the parser tests", "Tidy the release notes"), "zh": ("给解析器补齐测试", "整理发布说明")}
N = 576
rnd = random.Random(4)
base = [rnd.gammavariate(0.9, 30) for _ in range(N)]


def heat():
    v = [b * rnd.uniform(0.5, 1.6) for b in base]
    r = sorted(v); lo = r[int(N * .3)]; wide = max(r[int(N * .97)] - lo, 1)
    return [round(99 * min(max((x - lo) / wide, 0), 1)) for x in v]


def sample(t):
    s = SC["s"]
    if s in ("idle", "offline", "down", "llama-idle"):
        tps = 0
    else:
        tps = 0 if int(t) % 97 < 9 else 290 + 45 * math.sin(t / 23) + 25 * math.sin(t / 7) + rnd.uniform(-14, 14)
        if s == "two": tps *= 1.35
    busy = tps > 0
    return {"t": int(t * 1000), "tps": round(tps, 1), "gpu": rnd.uniform(93, 98) if busy else rnd.uniform(0, 6), "vram": 21.5,
            "cpu": rnd.uniform(9, 17) if busy else rnd.uniform(2, 6), "ram": 40.7, "ctx": 58000, "down": round(max(0.02, .5 + .5 * math.sin(t / 5) + rnd.uniform(-.2, .3)), 3), "up": round(max(.01, .2 + .2 * math.sin(t / 9) + rnd.uniform(-.1, .1)), 3)}


def programs(agent, docker):
    return {"agent": agent, "list": [{"label": "OC", "name": "OpenCode", "on": agent}, {"model": True}, {"label": "SQL", "name": "MySQL", "on": agent},
                                     {"label": "Docker", "name": "Docker", "on": docker}]}


def state():
    s = SC["s"]; now = time.time()
    gpu = {"util": 96.0, "mem_util": 54.0, "vram_used": 21964.0, "vram_total": 24463.0, "temp": 57.0, "power": 131.8, "clock": 1980.0, "power_limit": 175.0,
           "mem_clock": 14001.0, "fan": None, "pcie_gen": 5.0, "pcie_width": 16.0, "name": "RTX 5090 Laptop"}
    sysv = {"cpu": 12.8, "ram_used": 40.65, "ram_total": 63.42, "llama_cores": 1.24, "llama_private": 26.4, "llama_started": now - 8040, "cpu_max": 68.7, "threads": 24,
            "cpu_name": "Core Ultra 9 275HX", "disk_r": 8.01, "disk_w": 0.24, "cpu_power": 52.3, "net_down": .12, "net_up": 1.94, "battery": 95, "plugged": True, "disk_free": 740.4, "boot": now - 101900, "procs": 385, "cpu_power_max": 160}
    svc = programs(True, False)
    specs = {"backend": "Basalt", "version": "0.9.0", "quant": "NVFP4", "kv": "int8", "ctx": 262144, "sessions": 2, "drafter": "DFlash 2", "spec": 8, "ple": "direct",
             "cache_ram": 10240, "cache_disk": 204800, "reserve": 400, "vision": True, "name": "Qwen4-35B-A3B", "loading": False}
    eng = {"experts_vram": 10240, "experts_total": 10240, "vram_experts": 16.88, "vram_kv": 0.74, "vram_other": 3.9, "ram_experts": 14.82, "queue": 0, "live_phase": "thinking",
           "pcie_rx": 73.3, "pcie_tx": 16.1, "preempt": 0, "evictions": 0, "best_tps": 465.8, "stall_ms": 1616, "parked": 2, "parked_gb": 5.96, "last_prefill": 14100, "last_prefill_tokens": 9000}
    last = {"finished": now - 40, "gen_tokens": 15773, "gen_tps": 273.5, "prefill_tokens": 300, "prefill_tps": None, "accept": .582, "per_step": 2.8, "ttft": .37, "hit": None, "pcie": 0,
            "context": 55439, "reused": 55000, "duration": 58}
    tot = {"requests": 91, "gen_tokens": 160944, "prefill_tokens": 564640, "gen_seconds": 713.5, "reused": 5709019}
    tps = round(291 + rnd.uniform(-12, 12), 1)
    slots = [{"id": 0, "phase": "idle", "ctx": None, "n_ctx": 262144, "tps": 0, "decoded": 0, "prompt_total": 0, "prompt_done": 0},
             {"id": 1, "phase": "generating", "ctx": 58900, "n_ctx": 262144, "tps": tps, "decoded": 3853, "prompt_total": 0, "prompt_done": 0}]
    m = {"online": True, "busy": True, "phase": "generating", "tps": tps, "generating": 1, "prefilling": 0, "decoded": 3853, "prompt_total": 0, "prompt_done": 0, "n_ctx": 262144, "ctx": 58900,
         "slots": slots, "map": {"tier": "0" * N, "total": 10240, "heat": heat()}, "last": last, "totals": tot, "engine": eng, "specs": specs, "backend": "basalt", "compact_at": [112722, 225444]}
    goal = {"running": 1, "limit_h": 8.0, "goals": [{"status": "active", "rounds": 3, "ran": 8040, "resumes": 1, "title": GOALS[SC["lang"]][0]}]}
    if s == "two":                                         # worst case: everything long, both sessions busy, one near compaction
        slots[0].update(phase="generating", ctx=106500, tps=229.4, decoded=22000); slots[1].update(ctx=198700, tps=198.6, decoded=12853)
        m.update(generating=2, tps=428.0, decoded=34853, ctx=198700)
        eng.update(experts_vram=9871, queue=1, pcie_rx=1873, pcie_tx=240, parked=8, parked_gb=10.2, vram_kv=2.31, vram_experts=16.1, stall_ms=11616); last.update(hit=.9871, gen_tokens=31773, duration=1458, ttft=12.37)
        tot.update(requests=4091, gen_seconds=45000, gen_tokens=16094400, prefill_tokens=15464000, reused=357090190); sysv.update(cpu=100, ram_used=58.9, cpu_max=100, llama_started=now - 273900, disk_r=1873, disk_w=240.2)
        m["map"]["tier"] = "".join("2" if rnd.random() < .04 else "0" for _ in range(N))
        goal.update(running=3, goals=[{"status": "active", "rounds": 13, "ran": 27040, "resumes": 12, "title": "一个特别特别长的会话名字用来看看会不会把右边的字挤掉或者换行"},
                                      {"status": "active", "rounds": 2, "ran": 1040, "resumes": 0, "title": "第二个"}, {"status": "paused", "rounds": 22, "ran": None, "resumes": 0, "title": None}])
        svc = programs(True, True)
    elif s == "prompt":
        slots[1].update(phase="prompt", tps=0, ctx=61000, prompt_total=48200, prompt_done=30100); m.update(phase="prompt", tps=0, generating=0, prefilling=1, prompt_total=48200, prompt_done=30100, decoded=0); goal = None
    elif s == "idle":
        slots[1].update(phase="idle", tps=0); m.update(phase="idle", busy=False, generating=0, tps=0, decoded=0); m["map"]["heat"] = None; gpu.update(util=2.0, power=18.2, temp=44.0, pcie_gen=1.0); goal["goals"][0].update(status="paused", ran=None); goal["running"] = 0
    elif s == "loading":
        specs.update(name="Qwen4-35B-A3B", loading=True); m.update(slots=[], map=None, engine={}, last=None, phase="idle", ctx=None, totals={"requests": 0, "gen_tokens": 0, "prefill_tokens": 0, "gen_seconds": 0, "reused": 0})
    elif s in ("offline", "down"):
        m = {"online": False, "name": "Qwen4-35B-A3B", "compact_at": [112722, 225444]}; goal = None; svc = programs(s == "down", False); gpu["pcie_gen"] = 1.0
        gpu.update(util=0.0, vram_used=1200.0, power=12.0, temp=41.0); sysv.update(llama_cores=None, llama_private=None, llama_started=None, ram_used=17.9, cores=[round(min(100, max(0, rnd.gammavariate(.7, 28) * (1.6 if i < 8 else .8)))) for i in range(24)], ghz=rnd.uniform(2.4, 4.9), ping=rnd.uniform(1, 14), conns=rnd.randint(88, 134), top=rnd.choice(["chrome", "MsMpEng", "ShellExperienceHost"]), top_cpu=rnd.uniform(.4, 14), net_down=rnd.uniform(.02, 2), net_up=rnd.uniform(.02, .8))
    elif s == "nomap":
        m["map"] = None
    elif s == "llama":
        specs.clear(); specs.update(backend="llama.cpp", version="b13024", quant="Q4_K_M", kv="q8_0", ctx=131072, sessions=1, drafter="MTP", spec=2, name="Qwen4-35B-A3B", loading=False)
        m.update(backend="llama", engine={"accept": .61}, map=None, n_ctx=131072, slots=[{**slots[1], "id": 0, "n_ctx": 131072}]); last.update(ttft=None, hit=None, per_step=None); tot.pop("reused"); goal = None
    if s not in ("idle", "offline", "down", "loading"):           # live jitter, so that every figure moves
        gpu.update(util=rnd.uniform(88, 99), power=rnd.uniform(118, 146), clock=rnd.uniform(1800, 2100), mem_util=rnd.uniform(45, 62), temp=56 + 2 * math.sin(now / 9))
        sysv.update(cpu=rnd.uniform(9, 24) if s != "two" else 100, cpu_power=rnd.uniform(38, 74), cpu_max=rnd.uniform(50, 100), llama_cores=rnd.uniform(.9, 1.9))
        if s != "two": sysv.update(disk_r=rnd.uniform(0, 12), disk_w=rnd.uniform(0, 2)); eng.update(pcie_rx=rnd.uniform(60, 90), pcie_tx=rnd.uniform(11, 20))
    if s == "noload": sysv["cpu_power"] = None
    sess = lambda no, phase, ctx, **k: {"no": no, "phase": phase, "ctx": ctx, "tps": 0, "total": 0, "done": 0, "wait": None, **k}
    grow = int(now * 60) % 9000
    if m.get("online"):
        m["sessions"] = {"one": [sess(1, "generating", 52000 + grow, tps=tps)],
            "two": [sess(1, "generating", 106500, tps=229.4), sess(2, "generating", 198700, tps=198.6)],
            "three": [sess(1, "generating", 52000 + grow, tps=214.2), sess(2, "generating", 151000, tps=203.9), sess(3, "queue", 88000, wait=int(now) % 40)],
            "six": [sess(1, "generating", 52000 + grow, tps=214.2), sess(2, "tools", 151000), sess(3, "queue", 88000, wait=int(now) % 40), sess(4, "prompt", 213000, total=20000, done=20000 * (now % 9) / 9), sess(5, "queue", 9000, wait=3), sess(6, "tools", None)],
            "prompt": [sess(1, "prompt", 61000, total=48200, done=30100)], "idle": [sess(2, "idle", 58900), sess(3, "idle", 31000)], "loading": [],
            "nomap": [sess(1, "generating", 52000, tps=tps)], "noload": [sess(1, "generating", 52000, tps=tps)], "llama": [sess(1, "generating", 52000, tps=tps)]}.get(s, [])
    if s == "nine":
        m["sessions"] = [sess(i + 1, ["generating", "prompt", "queue", "tools"][i % 4], 7900 + 25000 * i, tps=18.4, total=20000, done=14600, wait=28) for i in range(9)]; m.update(generating=3, tps=135.0)
    if s == "churn":                                           # sessions come and go every few seconds
        k = [1, 2, 3, 2, 4, 3, 1, 5, 7, 4][int(now / 3) % 10]; m["sessions"] = [sess(i + 1, "generating", 52000 + 9000 * i, tps=60.2) for i in range(k)]; m.update(generating=k)
        goal = None if int(now / 7) % 3 == 0 else goal
    if s in ("three", "six"):
        m.update(generating=2 if s == "three" else 1, tps=418.0 if s == "three" else 214.2); m["engine"]["queue"] = 1 if s == "three" else 2
        goal.update(running=len(m["sessions"]), goals=[{"status": "active", "rounds": 3, "ran": 8040, "resumes": 1, "title": GOALS[SC["lang"]][0]}, {"status": "active", "rounds": 12, "ran": 2040, "resumes": 0, "title": GOALS[SC["lang"]][1]}])
    m["decoded"] = int(now * 290) % 40000
    return {"model": m, "gpu": gpu, "sys": sysv, "services": svc, "goal": goal, "now": now}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        if u.path == "/set":
            q = urllib.parse.parse_qs(u.query)
            SC["s"] = q["s"][0]; SC["lang"] = q.get("lang", ["en"])[0]
            self.send_response(200); self.end_headers(); self.wfile.write(SC["s"].encode()); return
        if u.path == "/events":
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            t = time.time()
            try:
                self.wfile.write(("event: hello\ndata: " + json.dumps({"history": [sample(t - i) for i in range(880, 0, -1)], "state": state(), "local": True, "phone": True, "at": time.time()}) + "\n\n").encode())
                while True:
                    for _ in range(5):
                        time.sleep(.2); st = state(); q = {"t": round(time.time() * 1000), "gpu": max(0, min(100, st["gpu"]["util"] + rnd.uniform(-5, 5))), "gpu_w": st["gpu"]["power"] + rnd.uniform(-9, 9), "cpu": max(0, min(100, st["sys"]["cpu"] + rnd.uniform(-6, 6))), "cpu_w": (st["sys"]["cpu_power"] or 0) + rnd.uniform(-8, 8)}
                        if st["sys"].get("cores"): q.update(cores=st["sys"]["cores"], down=st["sys"]["net_down"], up=st["sys"]["net_up"])
                        self.wfile.write(("event: pulse\ndata: " + json.dumps(q) + "\n\n").encode())
                    self.wfile.write(("data: " + json.dumps({"sample": sample(time.time()), "state": state(), "phone": True, "at": time.time()}) + "\n\n").encode())
            except OSError:
                return
        else:
            b = open(os.path.join(HERE, {"/check": "dev/check.html", "/check.js": "dev/check.js", "/geist.woff2": "geist.woff2", "/icon.png": "icon.png"}.get(u.path, "index.html")), "rb").read()
            self.send_response(200); self.send_header("Content-Type", "text/javascript" if u.path.endswith(".js") else "text/html; charset=utf-8"); self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 19941
    print(f"http://127.0.0.1:{port}/")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
