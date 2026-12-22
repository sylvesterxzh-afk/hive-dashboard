<p align="center"><img src="icon.png" width="84" alt=""></p>
<h1 align="center">Hive 仪表盘</h1>
<p align="center"><a href="https://vertexstudio.au"><b>Vertex Studio</b> Presents</a></p>
<p align="center">给自己电脑上的大模型做的实时仪表盘，适合放在旁边的手机上看。</p>
<p align="center"><a href="README.md">English</a> · 中文</p>

![手机横屏上的 Hive 仪表盘](docs/phone-zh.png)

Hive 显示本地模型服务正在做什么：速度、会话、上下文，以及显卡和 CPU 的负担。支持 **llama.cpp**（`llama-server`）和 **Basalt**。模型没开时，它就是这台电脑的监视器。

这里的图都是演示数据。

## 画面怎么看

**卡片的边框就是仪表。** 显卡和 CPU 的边框，左边是占用率，右边是功耗。模型卡片的边框是每个会话离自动压缩还有多远。最后五分之一是红区，一格一格亮起，到 95% 开始闪。

<img src="docs/red-zone.png" width="480" alt="显卡边框的红区">

**六边形是模型的专家**（用 Basalt 跑混合专家模型时才有）。每格是一组专家，越亮用得越多，空心的不在显存里。

**每个会话一格**，编号和边框上的位置对应：生成中、读提示、排队、跑工具。

![六个会话同时运行](docs/phone-sessions-zh.png)

**模型没开时**，中间的六边形表盘显示秒数和每个 CPU 核心的占用，旁边是网络、硬盘和最忙的程序。

![日常页](docs/phone-rest-zh.png)

竖屏和电脑，深色和浅色：

<p>
  <img src="docs/portrait-zh.png" width="240" alt="竖屏，模型运行中">
  <img src="docs/portrait-rest-zh.png" width="240" alt="竖屏，日常页">
</p>

![电脑](docs/desktop-zh.png)
![电脑，浅色](docs/desktop-light-zh.png)

从 360×640 到 1920×1080 都是一屏看完。页面有中文和英文。

## 需要什么

- Windows 10 或 11
- Python 3.10 或更新
- 显卡数据需要 NVIDIA 显卡和驱动（`nvidia-smi`）

## 启动

```
git clone https://github.com/sylvesterxzh-afk/hive-dashboard.git
cd hive-dashboard
Hive-Dashboard.bat
```

第一次启动会在 `.venv` 里装好 Python 环境，以后直接打开 http://127.0.0.1:9940 。

没有模型或显卡也能先看看：运行 `python demo.py`，打开 http://127.0.0.1:19941 。

### 在手机上看

在电脑的页面右上角点「手机」，开启手机访问，然后扫码。手机要连同一个 WiFi。Windows 可能会问是否允许 Python 接受连接，只允许专用网络就行。

**没有密码**：手机访问开着时，同一个网络里的任何设备都能打开页面。它默认是关的，只有电脑能开关。

## 设置

Hive 默认连 8080 端口的 llama-server。要改别的，把 `config.example.json` 复制成 `config.json`，只留需要的几行。

| 设置 | 含义 |
|---|---|
| `port` | 仪表盘的端口，默认 9940。`Hive-Dashboard.bat` 打开的是 9940 |
| `model_url` | llama-server 或 Basalt 的地址 |
| `logs` | llama-server 的日志文件夹，文件名是 `server-*.log`。有了它才有上次请求的数据，比如预填速度和推测解码接受率 |
| `compact_at` | 编程助手在多少 token 时自动压缩上下文。模型卡片的边框按下一条压缩线来填 |
| `hide_in_name` | 模型名太长时，要省掉的开头 |
| `llama_specs` | llama-server 自己不报告的参数：`kv`、`drafter`、`spec` |
| `cpu_max_w` | CPU 功耗仪表的满格，单位瓦 |
| `programs` | 顶部显示的程序，按进程名 `process`、Windows 服务 `service` 或 `docker` 查找。模型和所有标了 `agent` 的程序都没开时，切到日常页 |
| `goals` | 目标续跑助手的文件夹（`state.json`、`settings.json`），它让 OpenCode 会话一直跑到完成目标 |
| `basalt_models` | 一个 JSON 文件，写着每个 Basalt 模型别名对应的模型包 |
| `ram_watch` | 每五分钟把占内存最多的程序写进 `ram-watch.log` |

打不开时，在终端运行 `.venv\Scripts\python server.py` 看原因。

## 隐私

Hive 只读数字，不读对话。它从模型服务的状态页取几个数字字段，从日志里取计时行，不会转发任何提示词和回复。唯一的例外是可选的：设置了 `goals` 时，页面会显示那些会话的标题。不会向互联网发送任何内容。

## 开发

`server.py` 收集数据，`index.html` 是整个页面，不需要构建。

```
python -m unittest discover tests
node dev/check.mjs 19951 en,zh one two       # 检查 20 种屏幕尺寸都放得下
node dev/shots.mjs out one/zh/915x412        # 截图（要设 PORT）
```

`dev` 里的两个脚本需要 Node 22 和 Chrome。路径不同时用 `PYTHON` 和 `CHROME` 指定。

## 许可证

[MIT](LICENSE) © 2026 [Vertex Studio](https://vertexstudio.au)。[Geist](https://github.com/vercel/geist-font) 字体使用 [SIL 开放字体许可证](geist-OFL.txt)。
