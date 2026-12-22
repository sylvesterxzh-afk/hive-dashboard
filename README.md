<p align="center"><img src="icon.png" width="84" alt=""></p>
<h1 align="center">Hive Dashboard</h1>
<p align="center"><a href="https://vertexstudio.au"><b>Vertex Studio</b> Presents</a></p>
<p align="center">A live dashboard for the language model running on your own PC, made for the phone lying next to it.</p>
<p align="center">English · <a href="README.zh-CN.md">中文</a></p>

![Hive Dashboard on a phone in landscape](docs/phone-en.png)

Hive shows what a local model server is doing: speed, sessions, context, and what that costs the graphics card and the processor. It works with **llama.cpp** (`llama-server`) and **Basalt**. When the model is off, it becomes a monitor for the computer itself.

All pictures here show made-up demo data.

## What you see

**The frame of each card is a gauge.** On the GPU and CPU cards the left side is load and the right side is power. On the model card it is how close each session is to the point where the agent compacts its context. The last fifth is a row of red blocks that light one at a time and flash from 95 %.

<img src="docs/red-zone.png" width="480" alt="The red blocks of the GPU card's gauge">

**The hexagons are the model's experts** (Basalt with a mixture-of-experts model). Each cell is a group of experts. Brighter cells are used more, and hollow ones are not in VRAM.

**Every session has its own cell**, numbered like its part of the frame: writing, reading the prompt, waiting, or running tools.

![Six sessions at once](docs/phone-sessions-en.png)

**With the model off**, a hexagonal dial shows the seconds and the load of each CPU core, beside network, disk and the busiest program.

![The resting view](docs/phone-rest-en.png)

Portrait and desktop, dark and light:

<p>
  <img src="docs/portrait-en.png" width="240" alt="Portrait, model running">
  <img src="docs/portrait-rest-en.png" width="240" alt="Portrait, at rest">
</p>

![Desktop](docs/desktop-en.png)
![Desktop, light](docs/desktop-light-en.png)

Everything fits on one screen from 360×640 to 1920×1080. The page is in English and Chinese.

## Requirements

- Windows 10 or 11
- Python 3.10 or newer
- An NVIDIA card with its driver (`nvidia-smi`) for the GPU figures

## Start

```
git clone https://github.com/sylvesterxzh-afk/hive-dashboard.git
cd hive-dashboard
Hive-Dashboard.bat
```

The first start sets up a Python environment in `.venv`; after that it opens http://127.0.0.1:9940 right away.

To look around without a model or a graphics card, run `python demo.py` and open http://127.0.0.1:19941.

### On the phone

Click **Phone** at the top right of the page on the PC, switch phone access on, and scan the code. The phone has to be on the same Wi-Fi. Windows may ask whether Python may accept connections; allow it for private networks only.

There is **no password**: while phone access is on, every device on that network can open the page. It is off by default, and only the PC can switch it.

## Settings

Hive looks for llama-server on port 8080. For anything else, copy `config.example.json` to `config.json` and keep only the lines you need.

| Setting | Meaning |
|---|---|
| `port` | Port of the dashboard, 9940 by default. `Hive-Dashboard.bat` opens 9940. |
| `model_url` | Address of llama-server or Basalt |
| `logs` | Folder with llama-server's log files, named `server-*.log`. Adds the figures of finished requests, such as prompt speed and draft acceptance. |
| `compact_at` | Context sizes, in tokens, at which your agent compacts. The model card's gauge fills up to the next one. |
| `hide_in_name` | Beginnings to leave out of long model names |
| `llama_specs` | What llama-server does not report about itself: `kv`, `drafter`, `spec` |
| `cpu_max_w` | Full scale of the CPU power gauge, in watts |
| `programs` | The programs at the top, found by `process` name, Windows `service`, or `docker`. The resting view appears when the model and every program marked `agent` are off. |
| `goals` | Folder of a helper that keeps OpenCode sessions going until a goal is met (`state.json`, `settings.json`) |
| `basalt_models` | JSON file that names the pack behind each Basalt model alias |
| `ram_watch` | Writes the programs that use the most memory to `ram-watch.log` every five minutes |

If Hive does not start, run `.venv\Scripts\python server.py` in a terminal to see why.

## Privacy

Hive reads numbers, not conversations. It takes a few numeric fields from the server's status pages and the timing lines from its log, and passes on no prompts or replies. The one exception is optional: with `goals` set, the page shows the titles of the sessions followed there. Nothing is sent to the internet.

## Development

`server.py` collects the numbers and `index.html` is the whole page; there is no build step.

```
python -m unittest discover tests
node dev/check.mjs 19951 en,zh one two       # does everything fit, in 20 screen sizes
node dev/shots.mjs out one/en/915x412        # pictures (set PORT)
```

The two scripts in `dev` need Node 22 and Chrome. `PYTHON` and `CHROME` set other paths.

## License

[MIT](LICENSE) © 2026 [Vertex Studio](https://vertexstudio.au). The [Geist](https://github.com/vercel/geist-font) typeface is under the [SIL Open Font License](geist-OFL.txt).
