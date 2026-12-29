# WorldMax

**WorldMax 把一句创意或一份剧本变成多镜头短片。** 用 AI 单独生成每个镜头时，切镜后人物的衣着、道具的位置都可能发生变化。WorldMax 让各镜头共享同一个三维场景，帮助这些细节在切镜时保持一致。

- **剧本与分镜。** 从创意生成剧本，或导入已有剧本，再在工作台调整分镜。
- **安排动作和机位。** 编程智能体用 Three.js 搭建共享场景，设置角色走位和运镜轨迹。
- **预览运动和构图。** 生成视频前，先在浏览器里查看白模动画（Proxy），确认动作和取景。
- **生成并拼接成片。** 视频模型根据白模动画和参考图生成各镜头，WorldMax 将它们拼成一个 MP4 文件。
- **局部修改和续跑。** 修改后先查看受影响的镜头，按需重建。任务中断后可以复用已完成的片段。

[English](README.md) · **简体中文** · [快速开始](#快速开始) · [命令行生成与续跑](#命令行生成与续跑) · [Web 工作台](#web-工作台) · [使用指南](docs/zh-CN/README.md) · [论文](https://arxiv.org/abs/2612.25832)

**《午夜列车》**　雪夜，一列朱红色微缩电车驶出松林，越过石拱桥，缓缓停靠在亮着暖灯的小站。左侧是白模，右侧是成片。

![《午夜列车》三个镜头的白模与成片同步对比](docs/demo/comparison.webp)

[观看成片](docs/demo/final.mp4) · [查看白模](docs/demo/proxy.mp4) · [离线对比](docs/demo/index.html)（克隆后在浏览器打开 `docs/demo/index.html`，可同步拖动两段视频）

### 更多示例成片

| 《重活一世》 · 60.5 秒 | 《二元一次方程组·代入消元法》 · 50.4 秒 |
|---|---|
| [![《重活一世》](docs/demo/relive-final.webp)](docs/demo/relive.mp4) | [![《二元一次方程组·代入消元法》](docs/demo/linear-equations-final.webp)](docs/demo/linear-equations.mp4) |

[查看示例的完整提示词、模型与参数](docs/examples/zh-CN.md)

## 快速开始

默认通过[网关](docs/gateway.md)生成视频，无需本地 GPU 或模型权重。准备好 Bash、[uv](https://docs.astral.sh/uv/)、Python 3.10+、FFmpeg 6+（含 ffprobe）和一个[编程智能体 CLI](docs/gateway.md#coding-agents)（默认 Codex，也支持 Claude Code 和 Copilot）。

如果还没有克隆仓库，请先运行：

```bash
git clone https://github.com/jankinf/WorldMax.git
cd WorldMax
```

在仓库根目录安装依赖并创建本地配置。

下面的命令使用 Bash 语法。在 Windows 上，请在 Git Bash 或 WSL 中运行。

```bash
uv sync --locked --no-dev
./worldmax setup
```

按[配置示例](docs/gateway.md#configuration-examples)在 `.env` 中填写网关地址、密钥和文本、图像、视频模型 ID。命令行和工作台共用这份配置。编程智能体有两种认证方式。

- **网关 API（默认）**　填写 `WORLDMAX_CODER_MODEL`，选择支持工具调用和图像输入的模型。
- **本机登录**　以 Codex 为例，运行 `codex login` 登录 ChatGPT，再设置 `WORLDMAX_CODER_AUTH=subscription`。订阅仅用于编程。

运行 `./worldmax doctor` 检查本机环境和配置。通过后可选择命令行或 Web 工作台。

> 编程智能体会自动执行工具，配置的服务可能收到提示词和素材。请在独立环境中使用可信输入，工作台仅供本机访问。详见[安全说明](.github/SECURITY.md)。

## 命令行生成与续跑

生成三个镜头，每镜约 5 秒。正式生成可能产生费用，追加 `--dry-run` 可只检查参数和环境。

```bash
./worldmax generate "一列朱红色微缩电车穿过覆雪高架桥，缓缓停在亮着暖灯的小站" --plots 3 --shots 3 --shot-seconds 5
```

终端会打印任务目录，成片保存在该目录的 `final/final.mp4`。更多选项见 `./worldmax generate --help`。

**任意一镜中断后都能续跑。** 将下面的 `outputs/JOB` 换成原任务目录即可。例如第二镜中断时，WorldMax 会复用已完成的第一镜，继续处理剩余工作。

```bash
./worldmax resume outputs/JOB
```

**想先试拍几镜？** 在生成命令后加 `--shots-limit N`，只制作前 N 镜。`resume` 默认沿用这个上限。

| 目标 | 命令 |
|---|---|
| 将试跑范围设为前两镜 | `./worldmax resume outputs/JOB --shots-limit 2` |
| 解除上限，补齐整片 | `./worldmax resume outputs/JOB --all-shots` |

## Web 工作台

从源码运行工作台需要 Node.js 22 和 npm。首次启动会自动构建前端，更新前端源码后重启即可。仅使用 CLI 或已含 `web/dist` 的发行包无需安装这两个工具。

运行 `./worldmax web`，打开[本地工作台](http://127.0.0.1:4174)，可从创意、剧本或 JSON 开始，编辑分镜和资产，查看每镜的白模、参考图与成片。

编辑后可先查看受影响的镜头，再确认重建。新成片通过校验前，上一版仍可播放。任务中断时参见[恢复说明](docs/gateway.md#recovery)。

![中文工作台的新建视频窗口，可选择剧本来源、画风和镜头参数](docs/images/workspace.png)

## 镜头怎样衔接

[调度器](src/worldmax/agents/video_producer/schedule.py) 对前一镜的最后一秒和后一镜的第一秒各采样五次，根据两侧可见的角色、道具和场景计算重叠分数。角色和画面占比大的物体权重更高。

```mermaid
flowchart TD
    A[切镜前后可见的物体] --> B{重叠分数}
    B -->|≤ 0.20| C[并行 · 独立生成]
    B -->|介于 0.20 和 0.60 之间| D[锚定 · 保持外观]
    B -->|≥ 0.60| E[串行 · 接续动作]
    D --> F[等待上一镜完成]
    E --> F
```

在默认的视频参考模式下，锚定和串行都会把上一镜的末帧交给视频模型，提示词分别要求保持外观或接续动作。

## 常见问题

[日志与恢复](docs/zh-CN/diagnostics.md) · [编辑与重建](docs/zh-CN/workspace.md) · [命令行参数](docs/zh-CN/cli.md)

| 现象 | 处理方式 |
|---|---|
| 修改配置后未生效 | 检查根目录的 `.env` 和同名环境变量，非空环境变量优先。 |
| Chromium 启动失败 | 运行 `./worldmax setup`，或设置 `WORLDMAX_CHROMIUM` 指向浏览器。 |
| 自检通过但请求失败 | 自检只检查本机。核对[网关接口和模型权限](docs/gateway.md)。 |
| 无法确认视频请求是否已受理 | 重试前先[核对网关任务](docs/gateway.md#recovery)，避免重复计费。 |

[服务化 H3 ref2va](docs/h3-ref2va.md#配置) · [本地 GPU 视频生成](docs/local-video.md#本地推理) · [贡献指南](.github/CONTRIBUTING.md) · [Apache-2.0 许可](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md)

## 引用

如果 WorldMax 对您的研究有帮助，欢迎引用我们的论文：

```bibtex
@misc{ding2026worldmaxagenticlongvideo,
      title={WorldMax: Agentic Long Video Generation from a Code World},
      author={Renhua Ding and Jingwen Zhang and Xiao Yang and Kun He and Zhengwei Fang and Kang Zhao},
      year={2026},
      eprint={2612.25832},
      archivePrefix={arXiv},
      primaryClass={cs.CV},
      url={https://arxiv.org/abs/2612.25832},
}
```

## 问题咨询

遇到问题欢迎扫码加入 WorldMax 官方群咨询。

![WorldMax 官方群二维码](docs/images/official-group.png)
