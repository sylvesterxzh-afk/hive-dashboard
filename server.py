"""Hive Dashboard: a live dashboard for a local model server, for the computer and for a phone beside it.

Serves http://127.0.0.1:9940 (this computer). Once a second it collects the model server's state, speed and
settings (llama.cpp's llama-server or Basalt), GPU, CPU and RAM load, and whether the programs named in
config.json are running. Everything about this one computer is in config.json; see README.md.

It reads numbers only and never prompts or replies: from llama-server a few numeric fields of /slots and the
timing lines of its log, from Basalt the numeric fields of /slots and /metrics and a few fixed state names
(idle, reading, thinking...). With "goals" set, it also reads the titles of the OpenCode sessions followed there.

Phone access (off by default, switched in the page on this computer and kept in phone.json): the server also
listens on this computer's Wi-Fi address, so any device on the same Wi-Fi can open the dashboard. Only this
computer can switch it.

Exits by itself after 10 minutes with no page open, unless phone access is on or it was started with --follow
(by a program that stops it through /quit).
"""
import base64
import ctypes
import ipaddress
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psutil

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = {
    "port": 9940,
    "model_url": "http://127.0.0.1:8080",      # llama-server or Basalt
    "logs": None,             # folder with llama-server's logs (server-*.log), for the figures of finished requests
    "compact_at": [],         # context sizes at which the agent compacts, one for each context size in use
    "hide_in_name": [],       # beginnings to leave out of model names
    "llama_specs": {},        # what llama-server does not report: kv, drafter, spec; also name and quant to replace them
    "cpu_max_w": None,        # full scale of the CPU's power gauge
    "programs": [             # shown at the top; the page goes to its resting view when the model and every "agent" are off
        {"label": "OC", "name": "OpenCode", "process": ["opencode.exe", "opencode-desktop.exe"], "agent": True},
        {"model": True},
        {"label": "Docker", "docker": True},
    ],
    "goals": None,            # folder of a goal helper (state.json, settings.json)
    "basalt_models": None,    # file that names the pack behind each Basalt model alias
    "ram_watch": False,       # write logs\\ram-watch.log every five minutes
}


def read_config():
    path = os.environ.get("HIVE_CONFIG") or os.path.join(HERE, "config.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            own = json.load(f)
    except FileNotFoundError:
        return
    except ValueError as e:
        sys.exit(f"{path} is not valid JSON: {e}")
    unknown = sorted(set(own) - set(CONFIG))
    if unknown:
        sys.exit(f"{path}: unknown setting {', '.join(unknown)}")
    CONFIG.update(own)
    for k in ("logs", "goals", "basalt_models"):              # paths may be given from this folder
        if CONFIG[k]:
            CONFIG[k] = os.path.normpath(os.path.join(HERE, CONFIG[k]))


read_config()
HOST, PORT = "127.0.0.1", CONFIG["port"]
PHONE_FILE = os.path.join(HERE, "phone.json")
LOGS, GOAL_DIR, LLAMA, COMPACT_AT = CONFIG["logs"], CONFIG["goals"], CONFIG["model_url"].rstrip("/"), CONFIG["compact_at"]
# the OpenCode service's address and password, for the titles of followed sessions (never sent to the page)
OC_SERVICE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"),
                          "opencode", "service.json")
DOCKER = shutil.which("docker") or r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
IDLE_EXIT_S = 600
FOLLOW = "--follow" in sys.argv    # started by another program: run until it says /quit
HISTORY_S = 900                    # 15 minutes of 1-second samples
NO_WINDOW = 0x08000000             # CREATE_NO_WINDOW

lock = threading.Lock()
fresh = threading.Condition(lock)       # told once a second, when there is something new to send
ticks = beats = 0                      # a tick is a whole second, a beat a fifth of one: only what the gauges and curves need
beat, quiet = {}, False
gpu_now = deque(maxlen=5)
history = deque(maxlen=HISTORY_S)
state = {"model": {}, "gpu": None, "sys": {}, "services": {}}
clients = 0
last_seen = time.time()
gpu_proc = None


# ---------- child processes die with this server, even if it is killed ----------
def _make_kill_on_close_job():
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    job = k32.CreateJobObjectW(None, None)
    info = Extended()
    info.Basic.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    return lambda proc: k32.AssignProcessToJobObject(job, int(proc._handle))


try:
    adopt_child = _make_kill_on_close_job()
except Exception:
    adopt_child = lambda proc: None


# ---------- CPU power: the package's energy counter, which Windows reads from the processor (no driver, no admin) ----------
CPU_MAX_W = {"275HX": 160}      # the maker's maximum turbo power, full scale for the page's gauge


class CpuPower:
    PATH = "\\Energy Meter(RAPL_Package0_PKG)\\Power"      # milliwatts
    SPEED = "\\Processor Information(_Total)\\% Processor Performance"      # of the base clock, above 100 in turbo

    class Value(ctypes.Structure):
        _fields_ = [("status", ctypes.c_ulong), ("value", ctypes.c_double)]

    def __init__(self):
        self.query, self.counter, self.peak = ctypes.c_void_p(), ctypes.c_void_p(), 45.0
        try:
            self.pdh = ctypes.WinDLL("pdh")
            self.speed = ctypes.c_void_p()
            ok = self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)) == 0 and \
                self.pdh.PdhAddEnglishCounterW(self.query, self.PATH, None, ctypes.byref(self.counter)) == 0
            if ok:
                if self.pdh.PdhAddEnglishCounterW(self.query, self.SPEED, None, ctypes.byref(self.speed)) != 0:
                    self.speed = None
                self.pdh.PdhCollectQueryData(self.query)
        except (OSError, AttributeError):
            ok = False
        self.ok = ok

    def read(self):
        """Watts since the last call, or None when this computer has no such counter."""
        if not self.ok or self.pdh.PdhCollectQueryData(self.query) != 0:
            return None
        v = self.Value()
        if self.pdh.PdhGetFormattedCounterValue(self.counter, 0x200, None, ctypes.byref(v)) != 0 or v.status > 1 or v.value <= 0:
            return None
        self.peak = max(self.peak, v.value / 1000)
        return v.value / 1000

    def ghz(self):
        """The cores' mean clock over the last second; call it after read()."""
        v = self.Value()
        if not self.ok or not self.speed or self.pdh.PdhGetFormattedCounterValue(self.speed, 0x200 | 0x8000, None, ctypes.byref(v)) != 0 or v.status > 1:
            return None
        base = psutil.cpu_freq()
        return v.value / 100 * base.max / 1000 if base and base.max and v.value > 0 else None

    def full(self, name):
        return CONFIG["cpu_max_w"] or next((w for k, w in CPU_MAX_W.items() if k in (name or "")), self.peak)


# ---------- GPU: one long-running nvidia-smi that prints a line every second ----------
def gpu_reader():
    global gpu_proc
    fields = ("utilization.gpu,utilization.memory,memory.used,memory.total,temperature.gpu,power.draw,clocks.sm,"
              "enforced.power.limit,clocks.mem,fan.speed,pcie.link.gen.current,pcie.link.width.current,name")
    while True:
        try:
            gpu_proc = subprocess.Popen(
                ["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits", "-lms", "200"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=NO_WINDOW)
        except FileNotFoundError:
            return
        adopt_child(gpu_proc)
        for line in gpu_proc.stdout:
            p = [x.strip() for x in line.split(",")]
            if len(p) < 13:
                continue
            n = [_num(x) for x in p[:12]]
            gpu_now.append(n)

            def mean(i):                                      # the figures show the last second's mean
                v = [x[i] for x in list(gpu_now) if x[i] is not None]
                return sum(v) / len(v) if v else None
            with lock:
                state["gpu"] = {"util": mean(0), "mem_util": mean(1), "vram_used": n[2], "vram_total": n[3],
                                "temp": n[4], "power": mean(5), "clock": mean(6), "power_limit": n[7],
                                "mem_clock": n[8], "fan": n[9], "pcie_gen": n[10], "pcie_width": n[11],
                                "name": hardware_name(",".join(p[12:]))}
        time.sleep(5)


def _num(x):
    try:
        return float(x)
    except ValueError:
        return None


def hardware_name(s):
    """'NVIDIA GeForce RTX 5090 Laptop GPU' -> 'RTX 5090 Laptop'; 'Intel(R) Core(TM) Ultra 9 275HX' -> 'Ultra 9 275HX'."""
    s = re.sub(r"\((R|TM|C)\)|\bNVIDIA\b|\bGeForce\b|\bGPU\b|\bIntel\b|\bAMD\b|\bCore\b(?=(\(TM\))? Ultra)|\bProcessor\b|"
               r"\bCPU\b|@.*$|\d+-Core", " ", s or "", flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:32] if s.isprintable() else ""


def cpu_name():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return hardware_name(winreg.QueryValueEx(k, "ProcessorNameString")[0])
    except OSError:
        return ""


# ---------- llama-server log: timing lines only ----------
RX_PP = re.compile(r"task (\d+) \| prompt eval time =\s*([\d.]+) ms /\s*(\d+) tokens")
RX_TG = re.compile(r"task (\d+) \|\s+eval time =\s*([\d.]+) ms /\s*(\d+) tokens")
RX_ACC = re.compile(r"task (\d+) \| draft acceptance = ([\d.]+)")
RX_STOP = re.compile(r"id\s+(\d+) \| task (\d+) \| stop processing: n_tokens = (\d+)")


class LogTail:
    def __init__(self):
        self.path, self.pos, self.buf = None, 0, ""
        self.cur = {}          # task id -> its timing so far (with several slots, tasks overlap)
        self.slot_ctx = {}     # slot id -> context size when its last task stopped
        self.last = None
        self.totals = {"requests": 0, "gen_tokens": 0, "prefill_tokens": 0, "gen_seconds": 0.0}
        self.next_check = 0

    def newest(self):
        if not LOGS:
            return None
        try:
            logs = [os.path.join(LOGS, f) for f in os.listdir(LOGS)
                    if f.startswith("server-") and f.endswith(".log") and not f.endswith(".out.log")]
            return max(logs, key=os.path.getmtime) if logs else None
        except OSError:
            return None

    def poll(self):
        if time.time() >= self.next_check:
            self.next_check = time.time() + 5
            p = self.newest()
            if p and p != self.path:          # model server restarted: start over on the new log
                self.__init__()
                self.path = p
                self.next_check = time.time() + 5
        if not self.path:
            return
        try:
            with open(self.path, "r", encoding="utf-8", errors="replace") as f:
                f.seek(self.pos)
                data = f.read()
                self.pos = f.tell()
        except OSError:
            return
        lines = (self.buf + data).split("\n")
        self.buf = lines.pop()
        for line in lines:
            self.parse(line)

    def parse(self, line):
        if (m := RX_PP.search(line)):
            ms, tok = float(m.group(2)), int(m.group(3))
            self.cur[int(m.group(1))] = {"prefill_tokens": tok, "prefill_tps": tok / ms * 1000 if ms else None}
            while len(self.cur) > 16:          # tasks whose stop line never came (server killed)
                self.cur.pop(next(iter(self.cur)))
        elif (m := RX_TG.search(line)) and (c := self.cur.get(int(m.group(1)))) is not None:
            ms, tok = float(m.group(2)), int(m.group(3))
            c.update(gen_tokens=tok, gen_tps=tok / ms * 1000 if ms else None, gen_seconds=ms / 1000)
        elif (m := RX_ACC.search(line)) and (c := self.cur.get(int(m.group(1)))) is not None:
            c["accept"] = float(m.group(2))
        elif (m := RX_STOP.search(line)):
            self.slot_ctx[int(m.group(1))] = int(m.group(3))
            c = self.cur.pop(int(m.group(2)), None)
            if c is None:
                return
            c["context"] = int(m.group(3))
            c["finished"] = time.time()
            self.last = c
            t = self.totals
            t["requests"] += 1
            t["gen_tokens"] += c.get("gen_tokens", 0)
            t["prefill_tokens"] += c.get("prefill_tokens", 0)
            t["gen_seconds"] += c.get("gen_seconds", 0.0)


def slot_rows(slots):
    """What the page gets of each server slot."""
    return [{"id": x["id"], "phase": x["phase"], "ctx": x["ctx"], "n_ctx": x["n_ctx"], "tps": round(x["tps"], 1),
             "decoded": x["decoded"], "prompt_total": x["prompt_total"], "prompt_done": x["prompt_done"]} for x in slots]


class Sessions:
    """One row per session that works with the model, also when there are more of them than server slots.

    The server has no session names or ids in its numbers, only requests: the ones in a slot and the ones waiting for
    one. A session's next request starts with nearly all of its last context, so a new request belongs to the session
    whose context was closest in size. Between two requests the agent runs tools; OpenCode's count of running sessions
    (from the goal helper) says how many are doing that. "no" is a row's identity and only ever grows: a new session joins at
    the end, and the page numbers the rows by their place, so they always read 1, 2, 3.
    """
    KEEP_S, GRACE_S, MOST = 1800, 12, 12

    def __init__(self):
        self.rows, self.count = [], 0

    def update(self, m, running):
        now = time.time()
        if not m.get("online"):
            self.rows = []
            return []
        reqs = [{"phase": x["phase"], "ctx": x["ctx"], "pt": x.get("pt") or x["ctx"], "tps": round(x["tps"], 1),
                 "total": x["prompt_total"], "done": x["prompt_done"], "start": x.get("start"), "wait": None}
                for x in m.get("_slots") or [] if x["phase"] != "idle"]
        reqs += [{"phase": "queue", "ctx": q["pt"], "pt": q["pt"], "tps": 0, "total": 0, "done": 0,
                  "start": now - q["wait"], "wait": q["wait"]} for q in m.get("_queue") or []]
        free, todo = list(self.rows), []
        for r in reqs:                                  # a request seen a second ago keeps its row
            same = [x for x in free if x["req"] and (
                (r["start"] and x["start"] and abs(r["start"] - x["start"]) < 1.5 and (not x["pt"] or not r["pt"] or x["pt"] == r["pt"]))
                or (r["pt"] and r["pt"] == x["pt"]) or (r["start"] is None and r["pt"] and x["ctx"] and 0 <= r["ctx"] - x["ctx"] < 2000))]
            if same:
                r["row"] = same[0]
                free.remove(same[0])
            else:
                todo.append(r)
        for r in sorted(todo, key=lambda r: -(r["pt"] or 0)):   # a new one: the session whose context fits best
            near = [x for x in free if x["ctx"] and r["pt"] and abs(r["pt"] - x["ctx"]) <= max(8000, 0.25 * x["ctx"])]
            row = min(near, key=lambda x: abs(r["pt"] - x["ctx"])) if near else None
            if row:
                free.remove(row)
            else:
                self.count += 1
                row = {"no": self.count, "ctx": None, "asked": 0, "born": now}
                self.rows.append(row)
            row["asked"] += 1
            r["row"] = row
        for r in reqs:
            r["row"].update(phase=r["phase"], ctx=r["ctx"] or r["row"]["ctx"], pt=r["pt"], start=r["start"], tps=r["tps"],
                            total=r["total"], done=r["done"], wait=r["wait"], seen=now, req=True)
        # the rest: busy with tools as long as OpenCode counts them as running, else idle
        free.sort(key=lambda x: (x["asked"] > 1, x["seen"]), reverse=True)
        tools, idle = max(0, running - len(reqs)) if running is not None else 0, max(0, len(m.get("_slots") or []) - len(reqs))
        for i, x in enumerate(free):
            at_work = i < tools or (now - x["seen"] < self.GRACE_S and x["asked"] > 1)
            x.update(phase="tools" if at_work else "idle", req=False, tps=0, total=0, done=0, wait=None)
            if not at_work and (i >= idle or now - x["seen"] > self.KEEP_S):
                self.rows.remove(x)
        self.rows.sort(key=lambda x: x["no"])
        return [{k: x[k] for k in ("no", "phase", "ctx", "tps", "total", "done")} |
                {"wait": round(x["wait"]) if x["wait"] is not None else None} for x in self.rows[:self.MOST] if len(self.rows) == 1 or now - x["born"] > 2.5]      # one-off requests come and go unseen


# ---------- llama-server live state: numeric /slots fields only ----------
class Llama:
    """One entry per server slot (--parallel); speed is the sum of the slots generating."""

    def __init__(self):
        self.prev = {}     # slot id -> (task, n_decoded, time)
        self.seen = {}     # slot id -> context size the last time it was busy

    def poll(self, logged_ctx):
        try:
            with urllib.request.urlopen(LLAMA + "/slots", timeout=0.8) as r:
                raw = json.load(r)
        except Exception:
            self.prev, self.seen = {}, {}
            return {"online": False}
        now = time.time()
        slots = []
        for s in raw:
            sid = int(s.get("id") or 0)
            busy = bool(s.get("is_processing"))
            task = s.get("id_task")
            nt = (s.get("next_token") or [{}])[0]
            dec = int(nt.get("n_decoded") or 0)
            prompt = int(s.get("n_prompt_tokens") or 0)
            done = int(s.get("n_prompt_tokens_processed") or 0)
            cached = int(s.get("n_prompt_tokens_cache") or 0)
            tps, p = 0.0, self.prev.get(sid)
            if busy and p and p[0] == task and dec > p[1]:
                tps = (dec - p[1]) / (now - p[2])
            if busy:
                self.prev[sid] = (task, dec, now)
                self.seen[sid] = prompt + dec
            else:
                self.prev.pop(sid, None)
            slots.append({"id": sid, "phase": ("generating" if dec > 0 else "prompt") if busy else "idle",
                          "tps": tps, "n_ctx": int(s.get("n_ctx") or 0),
                          "ctx": prompt + dec if busy else self.seen.get(sid, logged_ctx.get(sid)),
                          "prompt_total": max(prompt - cached, 0), "prompt_done": done, "decoded": dec, "pt": prompt})
        gen = [x for x in slots if x["phase"] == "generating"]
        pre = [x for x in slots if x["phase"] == "prompt"]
        lead = max(pre, key=lambda x: x["prompt_total"] - x["prompt_done"]) if pre else {}
        ctxs = [x["ctx"] for x in slots if x["ctx"] is not None]
        return {"online": True, "busy": bool(gen or pre),
                "phase": "generating" if gen else "prompt" if pre else "idle",
                "tps": sum(x["tps"] for x in gen), "generating": len(gen), "prefilling": len(pre),
                "decoded": sum(x["decoded"] for x in gen),
                "prompt_total": lead.get("prompt_total", 0), "prompt_done": lead.get("prompt_done", 0),
                "n_ctx": slots[0]["n_ctx"] if slots else 0, "ctx": max(ctxs) if ctxs else None,
                "slots": slot_rows(slots), "_slots": slots}


# ---------- Basalt live state: numeric fields of /slots and /metrics only ----------
def _get(path, timeout=0.8):
    with urllib.request.urlopen(LLAMA + path, timeout=timeout) as r:
        return json.load(r)


def _n(x, kind=float):
    """A number from the server, or None (never passes a string through)."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return kind(x)


SLOT_PHASE = {"prefill": "prompt", "decoding": "generating", "idle": "idle"}
LIVE_PHASE = {"thinking": "thinking", "answering": "answering", "tool call": "tool", "tool_call": "tool"}


def short_name(text):
    """A model's own name: "Some-Model-Instruct-Q4_K_M.gguf" -> "Some-Model-Instruct"."""
    text = re.sub(r"\.(basalt|gguf)$", "", os.path.basename(str(text).replace("\\", "/")), flags=re.I)
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text)                        # "(uploader)"
    text = re.sub(r"-\d{5}-of-\d{5}$", "", text)                       # the first part of a split file
    text = re.sub(r"[-_. ](NVFP4|(UD-)?I?Q\d\w*|BF16|F16|F32)$", "", text, flags=re.I)
    for start in CONFIG["hide_in_name"]:
        rest = re.sub("^" + "[-_ ]".join(map(re.escape, re.split("[-_ ]", start))) + "[-_ ]*", "", text, flags=re.I)
        text = rest or text
    if text.isupper() and len(text) > 4:
        text = text.capitalize()
    return text[:40] or None


def quant_of(path):
    m = re.search(r"[-_. ]((?:UD-)?I?Q\d\w*|BF16|F16|F32)(?:-\d{5}-of-\d{5})?\.gguf$", path or "", flags=re.I)
    return m.group(1).upper() if m else None


class Names:
    """The name shown for the loaded model, from the pack file behind its alias."""

    def __init__(self):
        self.stamp, self.packs = None, {}

    def of(self, alias):
        try:
            stamp = os.path.getmtime(CONFIG["basalt_models"] or "")
            if stamp != self.stamp:
                with open(CONFIG["basalt_models"], encoding="utf-8-sig") as f:
                    self.packs = {m["alias"]: m["model"] for m in json.load(f)["models"]}
                self.stamp = stamp
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return short_name(self.packs.get(alias) or alias) if alias else None


def expert_map(m):
    """Basalt's expert map for the page: where each cell's experts live (0 VRAM, 1 other card, 2 RAM, 3 SSD) and how
    busy the cell is now, 0-99, between the quieter cells (30th percentile) and the busy end (97th)."""
    if not isinstance(m, dict) or m.get("kind") != "experts" or not isinstance(m.get("tier"), list):
        return None
    tier = [t if t in (0, 1, 2, 3) else 2 for t in m["tier"][:2000]]
    rate = [_n(v) or 0 for v in (m.get("routed") or [])[:2000]]
    out = {"tier": "".join(map(str, tier)), "total": _n(m.get("total"), int), "heat": None}
    if len(rate) == len(tier) and any(rate):
        r = sorted(rate)
        low = r[int(len(r) * 0.3)]
        wide = max(r[min(len(r) - 1, int(len(r) * 0.97))] - low, 1)
        out["heat"] = [round(99 * min(max((v - low) / wide, 0), 1)) for v in rate]
    return out


class Basalt:
    """One entry per Basalt slot."""

    def __init__(self):
        self.seen = {}           # slot id -> context size the last time it was busy
        self.last_prefill = None  # the last prompt read of 512+ new tokens (a cached follow-up has no real rate)
        self.settings = (None, None)
        self.names = Names()

    def poll(self):
        try:
            raw = _get("/slots")
            met = _get("/metrics", 1.5)
        except Exception:
            self.seen = {}
            return {"online": False}
        slots = []
        for s in raw if isinstance(raw, list) else []:
            sid = _n(s.get("id"), int) or 0
            busy = s.get("is_processing") is True
            phase = SLOT_PHASE.get(s.get("state"), "generating" if busy else "idle")
            if busy and phase == "idle":
                phase = "prompt"
            ctx = _n(s.get("ctx_used"), int)
            if busy and ctx is not None:
                self.seen[sid] = ctx
            pt, done, reused = (_n(s.get(k), int) or 0 for k in ("prompt_tokens", "prefill_done", "reused"))
            off, acc = _n(s.get("drafts_offered"), int), _n(s.get("drafts_accepted"), int)
            slots.append({"id": sid, "phase": phase, "tps": (_n(s.get("tok_s")) or 0.0) if phase == "generating" else 0.0,
                          "n_ctx": _n(s.get("n_ctx"), int) or 0, "ctx": ctx if ctx else self.seen.get(sid),
                          "prompt_total": max(pt - reused, 0), "prompt_done": max(done - reused, 0),
                          "decoded": _n(s.get("generated"), int) or 0, "pt": pt, "start": _n(s.get("started")),
                          "accept": acc / off if off and acc is not None else None})
        gen = [x for x in slots if x["phase"] == "generating"]
        pre = [x for x in slots if x["phase"] == "prompt"]
        lead = max(pre, key=lambda x: x["prompt_total"] - x["prompt_done"]) if pre else {}
        ctxs = [x["ctx"] for x in slots if x["ctx"] is not None]

        eng = met.get("engine") or {}
        live = met.get("live") or {}
        tot = met.get("totals") or {}
        g0 = ((met.get("hardware") or {}).get("gpus") or [{}])[0] or {}
        vp = g0.get("vram_parts") or {}
        conv = met.get("conversation") or {}

        # the newest finished request: numbers only (its id and endpoint path are left out)
        last = None
        reqs = [r for r in met.get("requests") or [] if isinstance(r, dict) and _n(r.get("time"))]
        if reqs:
            r = max(reqs, key=lambda r: r["time"])
            new = max((_n(r.get("prompt_tokens"), int) or 0) - (_n(r.get("reused"), int) or 0), 0)
            pms = _n(r.get("prompt_ms")) or 0
            off, acc = _n(r.get("drafts_offered"), int), _n(r.get("drafts_accepted"), int)
            last = {"finished": r["time"], "gen_tokens": _n(r.get("output_tokens"), int), "gen_tps": _n(r.get("decode_tok_s")),
                    "prefill_tokens": new, "prefill_tps": new / pms * 1000 if pms and new >= 512 else None,
                    "accept": acc / off if off and acc is not None else None, "per_step": _n(r.get("draft_len")),
                    "ttft": _n(r.get("ttft_s")), "hit": _n(r.get("hit_rate")), "pcie": _n(r.get("pcie_share")),
                    "context": (_n(r.get("prompt_tokens"), int) or 0) + (_n(r.get("output_tokens"), int) or 0),
                    "reused": _n(r.get("reused"), int), "duration": _n(r.get("duration_s"))}
            if last["prefill_tps"]:
                self.last_prefill = (last["prefill_tps"], new)
        lp = self.last_prefill
        totals = {"requests": _n(tot.get("requests"), int) or 0, "gen_tokens": _n(tot.get("written"), int) or 0,
                  "prefill_tokens": max((_n(tot.get("prompt"), int) or 0) - (_n(tot.get("reused"), int) or 0), 0),
                  "gen_seconds": (_n(tot.get("decode_ms")) or 0) / 1000, "reused": _n(tot.get("reused"), int)}
        gib = lambda b: b / 2**30 if _n(b) is not None else None
        engine = {
            "experts_vram": _n(eng.get("expert_slots"), int), "experts_total": _n(eng.get("expert_total"), int),
            "vram_experts": gib(vp.get("experts")), "vram_kv": gib(vp.get("kv")), "vram_other": gib(vp.get("other")),
            "ram_experts": (_n(eng.get("ram_experts_mib")) or 0) / 1024 or None,
            "queue": _n((live.get("slots") or {}).get("queue_depth"), int),
            "live_phase": LIVE_PHASE.get(live.get("phase")) if isinstance(live.get("phase"), str) else None,
            "pcie_rx": _n(g0.get("pcie_rx_mb")), "pcie_tx": _n(g0.get("pcie_tx_mb")),
            "preempt": _n(eng.get("preemptions"), int), "evictions": _n(conv.get("evictions"), int),
            "best_tps": _n(((met.get("best") or {}).get("decode") or {}).get("tok_s")),
            "stall_ms": _n((met.get("gaps") or {}).get("gap_max_ms")),
            "parked": _n(conv.get("parked"), int), "parked_gb": gib(conv.get("bytes")),
            "last_prefill": lp[0] if lp else None, "last_prefill_tokens": lp[1] if lp else None,
        }
        # the requests waiting for a slot: how long, and how many tokens each brings
        waiting = [{"pt": _n(q.get("prompt_tokens"), int), "wait": _n(q.get("waited_s")) or 0.0}
                   for q in live.get("queue") or [] if isinstance(q, dict)]
        settings = self.read_settings()
        kv = eng.get("kv") if isinstance(eng.get("kv"), str) and len(eng.get("kv")) <= 8 else None
        quant = eng.get("quant") if isinstance(eng.get("quant"), str) and len(eng.get("quant")) <= 8 else None
        ver = eng.get("version") if isinstance(eng.get("version"), str) and len(eng.get("version")) <= 12 else None
        specs = {"backend": "Basalt", "version": ver or settings.get("version"), "quant": (quant or settings.get("quant") or "").upper() or None,
                 "kv": kv or settings.get("kv"), "ctx": _n(eng.get("context"), int) or settings.get("context"),
                 "sessions": _n(eng.get("batch_slots"), int) or settings.get("sessions"),
                 "drafter": settings.get("drafter"), "spec": _n(eng.get("spec"), int) or settings.get("spec"),
                 "ple": settings.get("ple_io"),
                 "cache_ram": settings.get("conv_ram_mib"), "cache_disk": settings.get("conv_disk_mib"),
                 "reserve": settings.get("vram_reserve_mib"), "vision": settings.get("vision")}
        specs["name"], specs["loading"] = self.loaded(met)
        return {"online": True, "busy": bool(gen or pre),
                "phase": "generating" if gen else "prompt" if pre else "idle",
                "tps": sum(x["tps"] for x in gen), "generating": len(gen), "prefilling": len(pre),
                "decoded": sum(x["decoded"] for x in gen),
                "prompt_total": lead.get("prompt_total", 0), "prompt_done": lead.get("prompt_done", 0),
                "n_ctx": slots[0]["n_ctx"] if slots else 0, "ctx": max(ctxs) if ctxs else None,
                "slots": slot_rows(slots), "_slots": slots, "_queue": waiting, "map": expert_map(met.get("experts_map")),
                "last": last, "totals": totals, "engine": engine, "specs": specs}

    def loaded(self, met):
        """(name, still loading) of the model in use; Basalt swaps them when a request asks for another one."""
        rows = [(m.get("id"), (m.get("status") or {}).get("value")) for m in met.get("models") or [] if isinstance(m, dict)]
        for want in ("loading", "loaded"):
            for alias, value in rows:
                if value == want:
                    return self.names.of(alias), want == "loading"
        return self.last_name(), False

    def last_name(self):
        """The model the last start put first: shown while nothing is loaded."""
        name = self.read_settings().get("model")
        return short_name(name) if name else None

    def read_settings(self):
        """The settings a start script left beside Basalt's log, basalt-*.json (drafter and n-gram table placement)."""
        if not LOGS:
            return {}
        try:
            files = [os.path.join(LOGS, f) for f in os.listdir(LOGS) if f.startswith("basalt-") and f.endswith(".json")]
            newest = max(files, key=os.path.getmtime) if files else None
        except OSError:
            newest = None
        if newest and newest != self.settings[0]:
            try:
                with open(newest, encoding="utf-8-sig") as f:
                    d = json.load(f)
                keep = ("version", "quant", "kv", "context", "sessions", "drafter", "spec", "ple_io",
                        "conv_ram_mib", "conv_disk_mib", "vram_reserve_mib", "vision")
                self.settings = (newest, {k: d[k] for k in keep if isinstance(d.get(k), (int, str)) and len(str(d[k])) <= 16})
                if isinstance(d.get("model"), str):
                    self.settings[1]["model"] = d["model"][:80]
            except (OSError, ValueError):
                self.settings = (newest, {})
        return self.settings[1] or {}


# ---------- which model server answers ----------
class Model:
    RECHECK_S = 30          # ask /props again this often, in case the first answer came mid-start

    def __init__(self):
        self.kind = None        # "basalt" or "llama", found from /props when the server comes up
        self.build = self.file = None
        self.recheck = 0
        self.llama, self.basalt = Llama(), Basalt()

    @staticmethod
    def detect():
        """("basalt"|"llama"|None, llama build, model file). Basalt's /props always carries a "basalt" object, but while it
        starts it can answer without build_info; llama.cpp's build_info is "b<number>-<commit>". Anything else
        is not decided yet."""
        props = _get("/props", 1.5)
        props = props if isinstance(props, dict) else {}
        info = props.get("build_info") if isinstance(props.get("build_info"), str) else ""
        if isinstance(props.get("basalt"), dict) or info.lower().startswith("basalt"):
            return "basalt", None, None
        m = re.match(r"b\d+", info)
        path = props.get("model_path")
        return ("llama", m.group(0), os.path.basename(path.replace("\\", "/")) if isinstance(path, str) else None) if m else (None, None, None)

    def poll(self, tail):
        now = time.time()
        if self.kind is None or now >= self.recheck:
            try:
                if self.kind is None:           # while nothing listens, Windows takes 1.5 s to say so
                    at = urllib.parse.urlsplit(LLAMA)
                    socket.create_connection((at.hostname, at.port or 80), 0.15 if at.hostname in ("127.0.0.1", "localhost") else 1).close()
                kind, build, file = self.detect()
            except Exception:
                kind = build = file = None
            if kind:
                self.kind, self.build, self.file = kind, build, file
            elif self.kind is None:
                return {"online": False, "name": self.basalt.last_name()}
            self.recheck = now + self.RECHECK_S     # a known kind is kept through a slow or odd answer
        m = self.basalt.poll() if self.kind == "basalt" else self.llama.poll(tail.slot_ctx)
        if not m.get("online"):
            self.kind = None    # it may come back as the other server
            m["name"] = self.basalt.last_name()
            return m
        if self.kind == "llama":
            n = len(m.get("slots") or [])
            m["specs"] = {"backend": "llama.cpp", "version": self.build, "quant": quant_of(self.file), "ctx": m.get("n_ctx"),
                          "sessions": n or None, "name": self.file and short_name(self.file), "loading": False, **CONFIG["llama_specs"]}
            m["engine"] = {"accept": tail.last.get("accept") if tail.last else None}
            if m.get("ctx") is None and tail.last:
                m["ctx"] = tail.last["context"]
            m.update(last=tail.last, totals=tail.totals)
        m["backend"] = self.kind
        return m


# ---------- processes and services ----------
class Services:
    def __init__(self):
        self.next = 0
        self.next_docker = 0
        self.engine = False
        self.llama_proc = None
        self.value = {}

    def llama_process(self):
        """The model server's process: llama-server, or Basalt's engine (basalt.exe --serve)."""
        p = self.llama_proc
        if p and p.is_running():
            return p
        self.llama_proc = None
        for q in psutil.process_iter(["name"]):
            n = (q.info["name"] or "").lower()
            if n == "basalt.exe":
                try:
                    if "--serve" not in q.cmdline():
                        continue
                except (psutil.Error, OSError):
                    continue
            elif n != "llama-server.exe":
                continue
            self.llama_proc = q
            q.cpu_percent(None)
            return q
        return None

    def poll(self):
        if time.time() < self.next:
            return self.value
        self.next = time.time() + 3
        names, args = set(), {}
        for q in psutil.process_iter(["name"]):
            n = (q.info["name"] or "").lower()
            names.add(n)
            if any(p.get("argument") and n in p.get("process", ()) for p in CONFIG["programs"]):
                try:
                    args.setdefault(n, []).extend(q.cmdline())
                except (psutil.Error, OSError):
                    pass

        def on(p):
            if p.get("docker"):
                return self.docker(names)
            if p.get("service"):
                try:
                    return psutil.win_service_get(p["service"]).status() == "running"
                except Exception:
                    return False
            if p.get("argument"):                          # one of several programs that share a name, by its command line
                return any(p["argument"] in a for n in p.get("process", ()) for a in args.get(n, ()))
            return any(n.lower() in names for n in p.get("process", ()))

        shown = [{"model": True} if p.get("model") else {"label": p.get("label"), "name": p.get("name"), "on": on(p)} for p in CONFIG["programs"]]
        self.value = {"list": shown, "agent": any(x.get("on") for p, x in zip(CONFIG["programs"], shown) if p.get("agent"))}
        return self.value

    def docker(self, names):
        app = "docker desktop.exe" in names
        if not app:
            self.engine = False
        elif time.time() >= self.next_docker:      # the engine counts as up when `docker ps` answers
            self.next_docker = time.time() + 10
            try:
                out = subprocess.run([DOCKER, "ps", "-q"], capture_output=True, text=True, timeout=5,
                                     creationflags=NO_WINDOW)
                self.engine = out.returncode == 0
            except Exception:
                self.engine = False
        return self.engine


# ---------- goals (numbers written by a helper that keeps OpenCode sessions going until their goal is met) ----------
class Titles(threading.Thread):
    """Names of the sessions whose goal is followed, asked from the OpenCode service in the background
    (GET /api/session/<id>, its title field only), so a slow service never holds up the dashboard."""
    REFRESH_S = 30            # sessions get renamed: ask again this often

    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.wanted = []
        self.names = {}       # session id -> (title or None, when asked)
        self.wake = threading.Event()

    def want(self, sids):
        with self.lock:
            self.wanted = list(sids)
            for sid in [s for s in self.names if s not in self.wanted]:
                del self.names[sid]
        self.wake.set()

    def get(self, sid):
        with self.lock:
            return (self.names.get(sid) or (None, 0))[0]

    @staticmethod
    def _ask(reg, sid):
        url = reg["url"].rstrip("/") + "/api/session/" + urllib.parse.quote(sid)
        auth = base64.b64encode(f"opencode:{reg.get('password', '')}".encode()).decode()
        req = urllib.request.Request(url, headers={"Authorization": "Basic " + auth})
        with urllib.request.urlopen(req, timeout=3) as r:
            title = ((json.load(r) or {}).get("data") or {}).get("title")
        return " ".join(title.split())[:120] or None if isinstance(title, str) else None

    def run(self):
        while True:
            self.wake.wait(5)
            self.wake.clear()
            with self.lock:
                due = [s for s in self.wanted if time.time() - (self.names.get(s) or (None, 0))[1] > self.REFRESH_S]
            if not due:
                continue
            try:
                with open(OC_SERVICE, encoding="utf-8") as f:
                    reg = json.load(f)
            except (OSError, ValueError):
                reg = None
            for sid in due:
                try:
                    title = self._ask(reg, sid) if reg and reg.get("url") else None
                except Exception:
                    title = self.get(sid)          # keep the last name while the service is away
                with self.lock:
                    if sid in self.wanted:
                        self.names[sid] = (title, time.time())


class Goals:
    """How many OpenCode sessions use the model, and each followed goal's round count, time and session name.
    No session IDs or goal text reach the page."""

    def __init__(self):
        self.next = 0
        self.value = None
        self.titles = Titles()
        if GOAL_DIR:
            self.titles.start()

    @staticmethod
    def _read(name):
        try:
            with open(os.path.join(GOAL_DIR, name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def poll(self):
        if not GOAL_DIR or time.time() < self.next:
            return self.value
        self.next = time.time() + 2
        st, settings, now = self._read("state.json"), self._read("settings.json") or {}, time.time()
        if not isinstance(st, dict) or now - (st.get("checked") or 0) > 30:   # helper not running
            self.value = None
            return None
        try:
            limit_h = max(0.0, float(settings.get("max_hours") or 0))
        except (TypeError, ValueError):
            limit_h = 0.0
        goals, sids = [], []
        for r in (st.get("goals") or {}).values():
            seen = r.get("seen")
            if seen not in ("active", "paused", "complete") or now - (r.get("last_seen") or 0) > 60:
                continue                                       # not being followed right now
            status = "time" if seen == "paused" and r.get("deadline_paused") else seen
            # OpenCode counts from 0 (its count goes up after each "continue" verdict); people count from 1
            goals.append({"status": status, "rounds": (r.get("base") or 0) + (r.get("rounds") or 0) + 1,
                          "ran": round(now - r["start"]) if seen == "active" and r.get("start") else None,
                          "resumes": r.get("resumes") or 0, "since": r.get("start") or 0,
                          "title": self.titles.get(r.get("session")) if r.get("session") else None})
            if r.get("session"):
                sids.append(r["session"])
        self.titles.want(sids)
        goals.sort(key=lambda g: g.pop("since"))
        self.value = {"running": st.get("running") or 0, "limit_h": limit_h, "goals": goals}
        return self.value


class Probe(threading.Thread):
    """The router's answer time and the busiest program, once a second, only while the page has the room to show them."""
    def __init__(self):
        super().__init__(daemon=True)
        self.wanted, self.found, self.table, self.gate, self.gate_at = threading.Event(), {}, None, None, 0
        self.size = 1 << 20
        self.ip = ctypes.WinDLL("iphlpapi")
        self.ip.IcmpCreateFile.restype = ctypes.c_void_p
        self.ip.IcmpSendEcho.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_char_p, ctypes.c_ushort, ctypes.c_void_p,
                                         ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
        self.icmp = self.ip.IcmpCreateFile()
        self.start()

    def router(self):
        """The default gateway, asked again every 20 s so that a new network is noticed."""
        if time.time() - self.gate_at > 20:
            row = (ctypes.c_ulong * 14)()                     # MIB_IPFORWARDROW; the fourth field is the next hop
            ok = self.ip.GetBestRoute(int.from_bytes(bytes([1, 1, 1, 1]), "little"), 0, row) == 0
            self.gate, self.gate_at = (row[3] if ok else None), time.time()
        return self.gate

    def ping(self):
        gate = self.router()
        if not gate:
            return None
        reply, t = ctypes.create_string_buffer(256), time.perf_counter()
        n = self.ip.IcmpSendEcho(self.icmp, gate, b"hive", 4, None, reply, 256, 900)
        ms = (time.perf_counter() - t) * 1000
        return ms if n and int.from_bytes(reply.raw[4:8], "little") == 0 else None

    def busiest(self):
        """(name, share of the whole CPU, number of processes) from one snapshot of Windows' process table."""
        need = ctypes.c_ulong()
        while True:
            buf = ctypes.create_string_buffer(self.size)
            status = ctypes.WinDLL("ntdll").NtQuerySystemInformation(5, buf, self.size, ctypes.byref(need)) & 0xFFFFFFFF
            if status != 0xC0000004:                          # STATUS_INFO_LENGTH_MISMATCH
                break
            self.size = need.value + (1 << 18)
        if status:
            return {}
        raw, base, at, now, table, names = buf.raw[:need.value], ctypes.addressof(buf), 0, time.perf_counter(), {}, {}
        while True:
            step, = struct.unpack_from("<I", raw, at)
            born, user, kernel, length = struct.unpack_from("<QQQH", raw, at + 32)
            ptr, = struct.unpack_from("<Q", raw, at + 64)
            pid, = struct.unpack_from("<Q", raw, at + 80)
            if pid:                                           # 0 is the idle time
                table[pid, born] = user + kernel
                names[pid, born] = raw[ptr - base:ptr - base + length].decode("utf-16-le", "replace") if ptr else ""
            if not step:
                break
            at += step
        before, self.table = self.table, (now, table)
        out = {"procs": len(table)}
        if before and now - before[0] < 5:
            load = {}
            for key, used in table.items():
                name = re.sub(r"\.exe$", "", names[key], flags=re.I)
                load[name] = load.get(name, 0) + used - before[1].get(key, 0 if key[1] else used)
            name = max(load, key=load.get)
            out.update(top=name, top_cpu=load[name] / 1e7 / (now - before[0]) / (os.cpu_count() or 1) * 100)
        return out

    def run(self):
        while True:
            self.wanted.wait()
            self.wanted.clear()
            try:
                self.found = {"ping": self.ping(), **self.busiest()}
            except (OSError, ValueError, struct.error):
                self.found = {}


class Computer:
    """What the page shows between the two cards while nothing runs: network, connections, power, disk space, uptime, programs."""
    VIRTUAL = ("vethernet", "loopback", "nordlynx", "tap", "tun", "wintun", "wireguard")      # their traffic also passes the real card

    def __init__(self):
        self.net, self.slow, self.slow_at, self.probe = None, {}, 0, Probe()

    @classmethod
    def traffic(cls):
        real = [v for k, v in psutil.net_io_counters(pernic=True).items() if not k.lower().startswith(cls.VIRTUAL)]
        return sum(v.bytes_recv for v in real), sum(v.bytes_sent for v in real)

    def poll(self, quiet):
        now, out = time.time(), {"net_down": None, "net_up": None}
        try:
            down, up = self.traffic()
            if self.net:
                dt = max(now - self.net[0], 0.2)
                out = {"net_down": max(down - self.net[1], 0) / dt / 2**20, "net_up": max(up - self.net[2], 0) / dt / 2**20}
            self.net = (now, down, up)
        except (OSError, RuntimeError):
            self.net = None
        if now - self.slow_at > 10:
            self.slow_at, slow = now, {}
            try:
                b, disk = psutil.sensors_battery(), psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
                slow = {"battery": b and b.percent, "plugged": b and b.power_plugged, "disk_free": disk.free / 2**30,
                        "boot": psutil.boot_time()}
            except (OSError, RuntimeError, psutil.Error):
                pass
            self.slow = slow
        if not quiet:
            self.probe.found = {}
            return {**out, **self.slow}
        self.probe.wanted.set()
        try:
            out["conns"] = sum(c.status == "ESTABLISHED" and c.raddr[0] not in ("127.0.0.1", "::1") for c in psutil.net_connections("tcp"))
        except (OSError, RuntimeError, psutil.Error):
            pass
        return {**out, **self.slow, **self.probe.found}


def pulse():
    """Five times a second, while a page is open: load and power, and at rest each core and the network."""
    global beats, beat
    power, net = CpuPower(), None
    while True:
        time.sleep(0.2)
        if not clients:
            net = None
            continue
        g, now = gpu_now[-1] if gpu_now else None, time.time()
        out = {"t": round(now * 1000), "gpu": g and g[0], "gpu_w": g and g[5], "cpu_w": power.read()}
        if quiet:
            cores = psutil.cpu_percent(None, percpu=True)
            out.update(cores=[round(c) for c in cores], cpu=round(sum(cores) / max(len(cores), 1), 1))
            try:
                n = Computer.traffic()
                if net:
                    dt = max(now - net[0], 0.05)
                    out.update(down=round(max(n[0] - net[1], 0) / dt / 2**20, 4), up=round(max(n[1] - net[2], 0) / dt / 2**20, 4))
                net = (now, *n)
            except (OSError, RuntimeError):
                net = None
        else:
            out["cpu"], net = psutil.cpu_percent(None), None
        with fresh:
            beat = out
            beats += 1
            fresh.notify_all()


def collector():
    global ticks, quiet
    tail, model, services, goals, sessions = LogTail(), Model(), Services(), Goals(), Sessions()
    psutil.cpu_percent(None)
    psutil.cpu_percent(None, percpu=True)
    cname = cpu_name()
    disk_prev, cpu_power, computer = None, CpuPower(), Computer()
    while True:
        t0 = time.time()
        tail.poll()
        m = model.poll(tail)
        svc = services.poll()
        vm = psutil.virtual_memory()
        lp = services.llama_process()
        llama_cpu = llama_mem = llama_started = None
        if lp:
            try:
                llama_cpu = lp.cpu_percent(None) / 100
                mi = lp.memory_info()
                # Basalt's n-gram table is a locked file mapping: the working set counts it, private bytes don't
                llama_mem = (mi.rss if model.kind == "basalt" else mi.private) / 2**30
                llama_started = lp.create_time()
            except psutil.Error:
                pass
        m.update(compact_at=COMPACT_AT)
        quiet = not m.get("online") and not svc.get("agent")
        cores = psutil.cpu_percent(None, percpu=True)
        disk_r = disk_w = None
        try:
            io = psutil.disk_io_counters()
            if io and disk_prev:
                dt = max(t0 - disk_prev[0], 0.2)
                disk_r = max(io.read_bytes - disk_prev[1], 0) / dt / 2**20
                disk_w = max(io.write_bytes - disk_prev[2], 0) / dt / 2**20
            disk_prev = (t0, io.read_bytes, io.write_bytes) if io else None
        except (OSError, RuntimeError):
            disk_prev = None
        sysv = {"cpu": psutil.cpu_percent(None), "ram_used": vm.used / 2**30, "ram_total": vm.total / 2**30,
                "llama_cores": llama_cpu, "llama_private": llama_mem, "llama_started": llama_started,
                "cpu_power": cpu_power.read(), "cpu_power_max": cpu_power.full(cname),
                "cpu_max": max(cores) if cores else None, "threads": len(cores) or None, "cpu_name": cname,
                "cores": [round(c) for c in cores], "ghz": cpu_power.ghz(),
                "disk_r": disk_r, "disk_w": disk_w, **computer.poll(quiet)}
        goal = goals.poll()
        m["sessions"] = sessions.update(m, goal and goal["running"])
        m = {k: v for k, v in m.items() if not k.startswith("_")}
        with lock:
            g = state["gpu"]
            state.update(model=m, sys=sysv, services=svc, goal=goal, now=time.time())
            history.append({"t": round(t0 * 1000), "tps": round(m.get("tps") or 0, 1),
                            "gpu": g and g["util"], "vram": g and g["vram_used"] and round(g["vram_used"] / 1024, 2),
                            "cpu": round(sysv["cpu"], 1), "ram": round(sysv["ram_used"], 2),
                            "ctx": m.get("ctx"), "down": sysv["net_down"] and round(sysv["net_down"], 3),
                            "up": sysv["net_up"] and round(sysv["net_up"], 3)})
            ticks += 1
            fresh.notify_all()
        time.sleep(max(0.0, 1 - (time.time() - t0)))


class RamWatch(threading.Thread):
    """Writes logs\\ram-watch.log so a slow RAM drain can be traced to a program afterwards.

    Every 5 minutes (every 30 s while less than 8 GB is available) one line: the available RAM, the programs
    holding the most memory and the ones that grew most since the dashboard started, by program name and
    MB only (no window titles, no command lines). The model's page-locked RAM and other memory the graphics
    driver maps for a program show as that program's "gpu-shared" figure (Windows counter
    GPU Process Memory / Shared Usage), which private bytes and the working set do not include.
    """
    PATH = os.path.join(LOGS or HERE, "ram-watch.log")
    EVERY_S, LOW_EVERY_S, LOW_GB = 300, 30, 8.0

    def __init__(self):
        super().__init__(daemon=True)
        self.first = None          # private bytes per program name at the first line

    @staticmethod
    def gpu_shared():
        """GPU shared usage per program name in MB (memory the driver maps in system RAM for that program)."""
        ps = ("(Get-Counter '\\GPU Process Memory(*)\\Shared Usage' -ErrorAction SilentlyContinue).CounterSamples | "
              "Where-Object { $_.CookedValue -gt 100MB } | ForEach-Object { ($_.InstanceName -replace '^pid_(\\d+)_.*','$1') "
              "+ ' ' + [int64]($_.CookedValue / 1MB) }")
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                                 text=True, timeout=60, creationflags=NO_WINDOW).stdout
        except (OSError, subprocess.SubprocessError):
            return {}
        res = {}
        for line in out.splitlines():
            try:
                pid, mb = line.split()
                name = psutil.Process(int(pid)).name()
            except (ValueError, psutil.Error):
                continue
            res[name] = res.get(name, 0) + int(mb)
        return res

    def line(self, avail_gb):
        per = {}                   # name -> [processes, private bytes, working set]
        for p in psutil.process_iter(["name"]):
            try:
                mi = p.memory_info()
            except psutil.Error:
                continue
            x = per.setdefault(p.info["name"] or "?", [0, 0, 0])
            x[0] += 1
            x[1] += getattr(mi, "private", 0)
            x[2] += mi.rss
        if self.first is None:
            self.first = {n: v[1] for n, v in per.items()}
        mb = lambda b: round(b / 2**20)
        top = sorted(per.items(), key=lambda kv: -max(kv[1][1], kv[1][2]))[:10]
        grew = sorted(((v[1] - self.first.get(n, 0), n, v[0]) for n, v in per.items()), reverse=True)[:5]
        shared = self.gpu_shared()
        return (f"avail {avail_gb:.1f} GB | top (private/working set MB, processes): "
                + ", ".join(f"{n} {mb(v[1])}/{mb(v[2])} x{v[0]}" for n, v in top)
                + " | grew since start (private MB): " + ", ".join(f"{n} {mb(d):+d} x{c}" for d, n, c in grew if d > 50 * 2**20)
                + " | gpu-shared MB: " + ", ".join(f"{n} {v}" for n, v in sorted(shared.items(), key=lambda kv: -kv[1])))

    def run(self):
        last = 0.0
        while True:
            try:
                avail = psutil.virtual_memory().available / 2**30
                if time.time() - last >= (self.LOW_EVERY_S if avail < self.LOW_GB else self.EVERY_S):
                    last = time.time()
                    text = self.line(avail)
                    if os.path.exists(self.PATH) and os.path.getsize(self.PATH) > 5_000_000:
                        os.replace(self.PATH, self.PATH + ".1")
                    with open(self.PATH, "a", encoding="utf-8") as f:
                        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")
            except Exception:      # the log is a side job: never let it stop the dashboard
                pass
            time.sleep(10)


def watchdog():
    while True:
        time.sleep(15)
        phone.refresh()
        if clients == 0 and not phone.enabled and not FOLLOW and time.time() - last_seen > IDLE_EXIT_S:
            shutdown()


def shutdown():
    if gpu_proc and gpu_proc.poll() is None:
        gpu_proc.terminate()
    os._exit(0)


# ---------- HTTP ----------
class Server(ThreadingHTTPServer):
    allow_reuse_address = False    # on Windows SO_REUSEADDR would let a second copy bind the same port
    daemon_threads = True


# ---------- phone access over the local Wi-Fi ----------
SKIP_ADAPTERS = ("vethernet", "nordlynx", "loopback", "wsl", "vpn", "virtualbox", "vmware", "bluetooth")


def lan_ips():
    """Private IPv4 addresses of the real network adapters, Wi-Fi first (no VPN, WSL or VM adapters)."""
    stats = psutil.net_if_stats()
    found = []
    for name, addrs in psutil.net_if_addrs().items():
        low = name.lower()
        if any(s in low for s in SKIP_ADAPTERS) or not (stats.get(name) and stats[name].isup):
            continue
        for a in addrs:
            if a.family != socket.AF_INET:
                continue
            ip = ipaddress.ip_address(a.address)
            if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                found.append((0 if any(w in low for w in ("wi-fi", "wlan", "wireless")) else 1, a.address))
    return [ip for _, ip in sorted(found)]


class Phone:
    def __init__(self):
        self.lock = threading.Lock()
        self.servers = {}          # Wi-Fi/LAN address -> Server
        try:
            with open(PHONE_FILE, encoding="utf-8") as f:
                self.saved = dict(json.load(f))
        except (OSError, ValueError, TypeError):
            self.saved = {}
        self.enabled = bool(self.saved.get("enabled"))
        self.fixed = self.saved.get("fixed")   # the static address added to the Wi-Fi adapter beside DHCP's

    def save(self):
        with open(PHONE_FILE, "w", encoding="utf-8") as f:
            json.dump({**self.saved, "enabled": self.enabled}, f)

    def set(self, on):
        with self.lock:
            self.enabled = on
            self.save()
            self._sync()
        return self.info()

    def refresh(self):                 # follow address changes (new Wi-Fi, DHCP)
        with self.lock:
            self._sync()

    def _sync(self):
        want = set(lan_ips()) if self.enabled else set()
        for ip in [i for i in self.servers if i not in want]:
            srv = self.servers.pop(ip)
            srv.shutdown()
            srv.server_close()
        for ip in want - set(self.servers):
            try:
                srv = Server((ip, PORT), Handler)
            except OSError:
                continue
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            self.servers[ip] = srv

    def rank(self, ip):
        """The fixed address first at home; last on another network, where phones can't reach it."""
        if ip != self.fixed:
            return 1
        net = ip.rsplit(".", 1)[0]
        return 0 if any(o != ip and o.rsplit(".", 1)[0] == net for o in self.servers) else 2

    def info(self):
        ips = sorted(self.servers, key=lambda ip: (self.rank(ip), ip))
        urls = [f"http://{ip}:{PORT}/" for ip in ips]
        qr = None
        if urls:
            try:
                import segno
                qr = segno.make(urls[0], error="m").svg_inline(scale=6, border=2, dark="#000000", light="#ffffff", omitsize=True)
            except Exception:
                pass
        return {"enabled": self.enabled, "urls": urls, "qr": qr}


phone = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def is_local(self):
        return self.server.server_address[0] == HOST

    def host_ok(self):
        host = self.headers.get("Host")
        if self.is_local():
            return host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        return host == f"{self.server.server_address[0]}:{PORT}"

    def send_body(self, code, ctype, body, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in extra:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, obj):
        self.send_body(200, "application/json; charset=utf-8", json.dumps(obj).encode())

    def do_GET(self):
        global clients, last_seen
        if not self.host_ok():
            self.send_error(403)
            return
        url = urllib.parse.urlsplit(self.path)
        local = self.is_local()
        if not local and not phone.enabled:
            self.send_error(403)
            return
        last_seen = time.time()
        if url.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                self.send_body(200, "text/html; charset=utf-8", f.read())
        elif url.path == "/geist.woff2":      # the page's figures (Geist, SIL Open Font License: geist-OFL.txt)
            try:
                with open(os.path.join(HERE, "geist.woff2"), "rb") as f:
                    self.send_body(200, "font/woff2", f.read())
            except OSError:
                self.send_error(404)
        elif url.path == "/icon.png":
            with open(os.path.join(HERE, "icon.png"), "rb") as f:
                self.send_body(200, "image/png", f.read())
        elif url.path == "/phone" and local:
            self.send_json(phone.info())
        elif url.path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with lock:
                clients += 1
                first = json.dumps({"page": int(os.path.getmtime(os.path.join(HERE, "index.html"))), "history": list(history), "state": state, "local": local, "phone": phone.enabled, "at": time.time()})
                seen, heard = ticks, beats
            try:
                self.wfile.write(f"event: hello\ndata: {first}\n\n".encode())
                self.wfile.flush()
                while local or phone.enabled:     # phone streams end when phone access is switched off
                    with fresh:
                        fresh.wait_for(lambda: ticks != seen or beats != heard, 3)
                        whole, seen, heard = ticks != seen or beats == heard, ticks, beats
                        msg = json.dumps(beat) if not whole else json.dumps({"sample": history[-1] if history else None, "state": state,
                                          "phone": phone.enabled, "at": time.time()})
                    self.wfile.write(f"{'' if whole else 'event: pulse' + chr(10)}data: {msg}\n\n".encode())
                    self.wfile.flush()
            except (ConnectionError, OSError):
                pass
            finally:
                with lock:
                    clients -= 1
                last_seen = time.time()
        else:
            self.send_error(404)

    def do_POST(self):
        # /phone switches phone access, /quit stops the dashboard. This computer only;
        # the custom header blocks cross-site requests from web pages.
        if not (self.is_local() and self.host_ok() and self.headers.get("X-Dashboard") == "1"):
            self.send_error(403)
            return
        path = urllib.parse.urlsplit(self.path).path
        if path == "/quit":
            self.send_json({"ok": True})
            threading.Timer(0.3, shutdown).start()
            return
        if path != "/phone":
            self.send_error(404)
            return
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 1000)
            on = bool(json.loads(self.rfile.read(n) or b"{}").get("on"))
        except (ValueError, AttributeError):
            self.send_error(400)
            return
        self.send_json(phone.set(on))


def main():
    global phone
    if sys.platform != "win32":
        sys.exit("Hive Dashboard reads Windows' own counters and runs on Windows only. The page itself runs anywhere: python demo.py")
    try:
        server = Server((HOST, PORT), Handler)
    except OSError:
        sys.exit(0)        # already running
    phone = Phone()
    phone.refresh()
    for target in (gpu_reader, collector, pulse, watchdog):
        threading.Thread(target=target, daemon=True).start()
    if CONFIG["ram_watch"]:
        RamWatch().start()
    try:
        server.serve_forever()
    finally:
        shutdown()


if __name__ == "__main__":
    main()
