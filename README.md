<p align="center"><img src="icon.png" width="84" alt=""></p>
<h1 align="center">Hive Dashboard</h1>
<p align="center"><a href="https://vertexstudio.au"><b>Vertex Studio</b> Presents</a></p>
<p align="center">Real-time monitoring for locally hosted language models on Windows</p>
<p align="center">English · <a href="README.zh-CN.md">中文</a></p>

![Hive Dashboard, phone layout](docs/phone-en.png)

## Overview

Hive Dashboard displays the live state of a local model server together with GPU, CPU, memory and network metrics. It supports **llama.cpp** (`llama-server`) and **Basalt**. When no model is running, it switches to a system monitoring view.

## Features

- Generation speed, prompt processing and request statistics
- Status, context usage and remaining context of each concurrent session
- GPU and CPU load and power, with gauges refreshed five times per second
- Speed and load history over 1, 5 or 15 minutes
- Activity map of mixture-of-experts models (Basalt only)
- Optional access from phones and tablets on the local network
- Responsive layout from 360×640 to 1920×1080, light and dark themes, English and Chinese

## Interface

| Element | Description |
|---|---|
| Model card border | Context usage of each session, relative to the next compaction threshold |
| GPU and CPU card borders | Load on the left, power on the right |
| Red segments | The range above 80 %. Segments light individually and flash from 95 %. |
| Hexagonal map | Groups of experts. Brightness indicates activity; hollow cells are not in VRAM. |
| Hexagonal dial | Seconds, and the load of each CPU core |

**Concurrent sessions**

![Concurrent sessions](docs/phone-sessions-en.png)

**System monitoring view**

![System monitoring view](docs/phone-rest-en.png)

**Portrait layout**

<p>
  <img src="docs/portrait-en.png" width="240" alt="Portrait layout, model running">
  <img src="docs/portrait-rest-en.png" width="240" alt="Portrait layout, system monitoring">
</p>

**Desktop layout**

![Desktop layout, dark theme](docs/desktop-en.png)
![Desktop layout, light theme](docs/desktop-light-en.png)

**Gauge detail**

<img src="docs/red-zone.png" width="480" alt="Red segments of the GPU gauge">

Screenshots show demonstration data.

## Requirements

- Windows 10 or 11
- Python 3.10 or later
- NVIDIA GPU and driver, for GPU metrics

## Installation

```
git clone https://github.com/sylvesterxzh-afk/hive-dashboard.git
cd hive-dashboard
Hive-Dashboard.bat
```

The first launch creates a virtual environment and installs the dependencies. The dashboard is served at http://127.0.0.1:9940.

To preview the interface without a model or GPU, run `python demo.py` and open http://127.0.0.1:19941.

## Phone access

1. Select **Phone** in the top right corner of the dashboard on the host computer and enable access.
2. Connect the phone to the same network and scan the QR code.

Phone access is disabled by default and can only be changed on the host computer.

> [!WARNING]
> Phone access has no authentication. While it is enabled, any device on the same network can view the dashboard.

## Configuration

By default, Hive Dashboard connects to `llama-server` on port 8080. To change the defaults, copy `config.example.json` to `config.json`. All settings are optional.

| Setting | Description | Default |
|---|---|---|
| `port` | Dashboard port. If changed, update the address in `Hive-Dashboard.bat`. | `9940` |
| `model_url` | Address of the model server | `http://127.0.0.1:8080` |
| `logs` | Directory of `llama-server` logs (`server-*.log`), required for statistics of completed requests | – |
| `compact_at` | Context sizes, in tokens, at which the agent compacts its context | – |
| `hide_in_name` | Prefixes to omit from model names | – |
| `llama_specs` | Parameters not reported by `llama-server`: `kv`, `drafter`, `spec` | – |
| `cpu_max_w` | Full scale of the CPU power gauge, in watts | Automatic |
| `programs` | Programs shown in the header, identified by `process`, `service` or `docker`. The system monitoring view appears when the model and all programs marked `agent` are stopped. | OpenCode, model, Docker |
| `goals` | Directory of an OpenCode goal helper (`state.json`, `settings.json`) | – |
| `basalt_models` | JSON file that maps Basalt model aliases to model files | – |
| `ram_watch` | Log the processes with the highest memory usage every five minutes | `false` |

To diagnose startup problems, run `.venv\Scripts\python server.py` in a terminal.

## Privacy

Hive Dashboard processes numeric metrics only. It does not display, store or transmit prompts or responses, and does not send data to the internet. If `goals` is configured, the titles of the corresponding sessions are displayed.

## Development

`server.py` collects the metrics; `index.html` contains the complete interface. No build step is required.

```
python -m unittest discover tests
node dev/check.mjs 19951 en,zh one two
```

The second command verifies the layout in 20 screen sizes and requires Node.js 22 and Chrome.

## License

Released under the [MIT License](LICENSE). © 2026 [Vertex Studio](https://vertexstudio.au)

The [Geist](https://github.com/vercel/geist-font) typeface is licensed under the [SIL Open Font License 1.1](geist-OFL.txt).
