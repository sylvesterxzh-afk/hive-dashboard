<p align="center"><img src="icon.png" width="84" alt=""></p>
<h1 align="center">Hive 仪表盘</h1>
<p align="center"><a href="https://vertexstudio.au"><b>Vertex Studio</b> Presents</a></p>
<p align="center">Windows 本地大语言模型实时监控</p>
<p align="center"><a href="README.md">English</a> · 中文</p>

![Hive 仪表盘，手机布局](docs/phone-zh.png)

## 概述

Hive 仪表盘实时显示本地模型服务的运行状态，以及显卡、CPU、内存和网络指标。支持 **llama.cpp**（`llama-server`）和 **Basalt**。模型未运行时，自动切换为系统监控视图。

## 功能

- 生成速度、提示词处理和请求统计
- 每个并发会话的状态、上下文用量和剩余空间
- 显卡和 CPU 的占用率与功耗，仪表每秒刷新 5 次
- 1、5、15 分钟的速度和占用率走势
- 混合专家模型的专家活动图（仅 Basalt）
- 可选的局域网手机、平板访问
- 适配 360×640 至 1920×1080 的屏幕，支持深色与浅色主题、中文与英文

## 界面

| 元素 | 说明 |
|---|---|
| 模型卡片边框 | 各会话的上下文用量，以下一条压缩线为满格 |
| 显卡、CPU 卡片边框 | 左侧为占用率，右侧为功耗 |
| 红色分段 | 80% 以上的区间，逐格亮起，达到 95% 时闪烁 |
| 六边形热力图 | 每格代表一组专家，亮度表示活跃程度，空心格表示不在显存中 |
| 六边形表盘 | 秒数及每个 CPU 核心的占用率 |

**并发会话**

![并发会话](docs/phone-sessions-zh.png)

**系统监控视图**

![系统监控视图](docs/phone-rest-zh.png)

**竖屏布局**

<p>
  <img src="docs/portrait-zh.png" width="240" alt="竖屏布局，模型运行中">
  <img src="docs/portrait-rest-zh.png" width="240" alt="竖屏布局，系统监控">
</p>

**桌面布局**

![桌面布局，深色主题](docs/desktop-zh.png)
![桌面布局，浅色主题](docs/desktop-light-zh.png)

**仪表细节**

<img src="docs/red-zone.png" width="480" alt="显卡仪表的红色分段">

截图均为演示数据。

## 系统要求

- Windows 10 或 11
- Python 3.10 或更高版本
- NVIDIA 显卡及驱动（用于显卡指标）

## 安装

```
git clone https://github.com/sylvesterxzh-afk/hive-dashboard.git
cd hive-dashboard
Hive-Dashboard.bat
```

首次启动会创建虚拟环境并安装依赖。仪表盘地址为 http://127.0.0.1:9940 。

如需在没有模型或显卡的情况下预览界面，运行 `python demo.py` 并打开 http://127.0.0.1:19941 。

## 手机访问

1. 在主机上打开仪表盘，点击右上角的「手机」并开启访问。
2. 将手机连接到同一网络，扫描二维码。

手机访问默认关闭，且只能在主机上更改。

> [!WARNING]
> 手机访问没有身份验证。开启期间，同一网络中的任何设备都可以查看仪表盘。

## 配置

默认连接 8080 端口的 `llama-server`。如需更改，将 `config.example.json` 复制为 `config.json`。所有设置均为可选。

| 设置 | 说明 | 默认值 |
|---|---|---|
| `port` | 仪表盘端口。更改后需同步修改 `Hive-Dashboard.bat` 中的地址 | `9940` |
| `model_url` | 模型服务地址 | `http://127.0.0.1:8080` |
| `logs` | `llama-server` 日志目录（`server-*.log`），用于统计已完成的请求 | – |
| `compact_at` | 编程助手自动压缩上下文的阈值，单位为 token | – |
| `hide_in_name` | 模型名称中需要省略的前缀 | – |
| `llama_specs` | `llama-server` 未报告的参数：`kv`、`drafter`、`spec` | – |
| `cpu_max_w` | CPU 功耗仪表的满量程，单位为瓦 | 自动 |
| `programs` | 顶部显示的程序，通过 `process`、`service` 或 `docker` 识别。模型和所有标记为 `agent` 的程序均停止时，显示系统监控视图 | OpenCode、模型、Docker |
| `goals` | OpenCode 目标助手的目录（`state.json`、`settings.json`） | – |
| `basalt_models` | Basalt 模型别名与模型文件的对应关系（JSON 文件） | – |
| `ram_watch` | 每五分钟记录内存占用最高的进程 | `false` |

如启动失败，在终端运行 `.venv\Scripts\python server.py` 查看原因。

## 隐私

Hive 仪表盘仅处理数字指标，不显示、存储或传输提示词与回复，也不向互联网发送数据。配置 `goals` 后，会显示相应会话的标题。

## 开发

`server.py` 负责采集指标，`index.html` 包含完整界面，无需构建。

```
python -m unittest discover tests
node dev/check.mjs 19951 en,zh one two
```

第二条命令检查 20 种屏幕尺寸下的布局，需要 Node.js 22 和 Chrome。

## 许可证

基于 [MIT 许可证](LICENSE)发布。© 2026 [Vertex Studio](https://vertexstudio.au)

[Geist](https://github.com/vercel/geist-font) 字体采用 [SIL 开放字体许可证 1.1](geist-OFL.txt)。
