# WorldMax

[English](README.md) · **简体中文** · [快速开始](#快速开始) · [命令行生成与续跑](#命令行生成与续跑) · [Web 工作台](#web-工作台) · [使用指南](docs/zh-CN/README.md)

WorldMax 把一句创意或一份剧本变成多镜头短片。编程智能体在同一个 Three.js 世界里安排角色、动作和机位，浏览器渲染白模视频（Proxy）来确定运动和构图。视频模型结合白模与外观参考图生成各镜头，WorldMax 再将它们拼成完整影片。

论文：[WorldMax: Agentic Long Video Generation from a Code World](https://arxiv.org/abs/2612.25832)（arXiv:2612.25832）。

**《向日葵》**　温室里的园艺机器人给向日葵浇水，花朵缓缓抬头。左侧是白模，右侧是成片。

![《向日葵》三个镜头的白模与成片同步对比](docs/demo/comparison.webp)

[观看成片](docs/demo/final.mp4) · [查看白模](docs/demo/proxy.mp4) · [离线对比](docs/demo/index.html)（克隆后在浏览器打开 `docs/demo/index.html`，可同步拖动两段视频）

### 更多示例成片

| 《重活一世》 · 60.5 秒 | 《二元一次方程组·代入消元法》 · 50.4 秒 |
|---|---|
| [![《重活一世》](docs/demo/relive-final.webp)](docs/demo/relive.mp4) | [![《二元一次方程组·代入消元法》](docs/demo/linear-equations-final.webp)](docs/demo/linear-equations.mp4) |

点击任意预览即可打开原视频成片。

**《重活一世》**　6 个镜头、60.5 秒的爽剧短片，由一句创意直接生成。

**《二元一次方程组·代入消元法》**　5 个镜头、50.4 秒的数学教学短片，老师在黑板上逐步推导出 `x = 2, y = 3`，跨镜头板书清晰可读——这是纯文本驱动的流水线难以保证的。

#### 输入创意 Prompt

- **《重活一世》**（`--plots 5 --shots 6 --shot-seconds 10 --genre modern_urban --style cinematic_realism`）：
  `帮我制作一个爽剧类型的短片，标题是：重活一世，我要当太子`
- **《二元一次方程组·代入消元法》**（`--plots 5 --shots 5 --shot-seconds 10 --genre modern_urban --style cinematic_realism`）：
  `一节初中数学课堂：女老师在黑板前用代入消元法讲解二元一次方程组 x + y = 5 与 2x − y = 1，逐步板书推导，最后得出 x = 2、y = 3，镜头始终正对黑板，板书清晰可读。`
  并附加 `--extra`：
  `全片是一支面向初中生的数学教学演示短片，没有剧情冲突。核心要求：黑板上用清晰的白色粉笔字写出并逐步讲解二元一次方程组 x + y = 5 与 2x − y = 1 的代入消元法。黑板在每个镜头中都占据画面大部分，机位稳定正对黑板，粉笔字端正清晰、易于辨认。板书内容必须严格为：x + y = 5；2x − y = 1；由 x + y = 5 得 x = 5 − y；代入 2x − y = 1 得 2(5 − y) − y = 1；化简得 10 − 3y = 1，3y = 9，y = 3；所以 x = 5 − 3 = 2；最终答案 x = 2，y = 3。画面需要清晰可读的黑板文字（这是教学重点），不要字幕、水印、台标或其它多余文字。镜头之间换行干净有序，新板书逐步出现，已写内容保持不动。`

#### 使用模型

| 环节 | 模型 |
|---|---|
| 剧本、分镜、编程智能体（世界编写、镜头编排、代码审查与画面审查） | DeepSeek V4.1 Flash（`deepseek-flash`） |
| 参考图与每镜首帧（`WORLDMAX_IMAGE_MODEL`） | `doubao-seedream-5.0-pro` |
| 视频片段（`WORLDMAX_VIDEO_MODEL`） | `MiniMax-H3`（通过网关 API） |

#### 关键配置

| 配置项 | 取值 |
|---|---|
| `WORLDMAX_VIDEO_BACKEND` | `api` |
| `WORLDMAX_VIDEO_REFERENCE` | `reference`（整段 proxy 视频作为运动参考） |
| `WORLDMAX_VIDEO_RESOLUTION` | `768P` |
| `WORLDMAX_CODER_BACKEND` / `WORLDMAX_CODER_AUTH` | `copilot` / `api`（网关密钥） |
| `WORLDMAX_CODER_REPAIRS`（世界与每个镜头的复审/修复轮次） | `2` |
| `WORLDMAX_IMAGE_WORKERS` | `4` |
| `WORLDMAX_SHOT_SECONDS` | `10`（每镜 242 帧，960×544，24 fps） |
| `WORLDMAX_SEED` | `42` |

## 快速开始

默认通过[网关](docs/gateway.md)生成视频，无需本地 GPU 或模型权重。准备好 Bash、[uv](https://docs.astral.sh/uv/)、Python 3.10+、FFmpeg 6+（含 ffprobe）和一个[编程智能体 CLI](docs/gateway.md#coding-agents)（默认 Codex，也支持 Claude Code 和 Copilot）。

在仓库根目录安装依赖并创建本地配置。

```bash
uv sync --locked --no-dev
source .venv/bin/activate
python -m playwright install chromium
cp -n .env.example .env
chmod 600 .env
```

按[配置示例](docs/gateway.md#configuration-examples)在 `.env` 中填写网关地址、密钥和文本、图像、视频模型 ID。命令行和工作台共用这份配置。编程智能体有两种认证方式。

- **网关 API（默认）**　填写 `WORLDMAX_CODER_MODEL`，选择支持工具调用和图像输入的模型。
- **本机登录**　以 Codex 为例，运行 `codex login` 登录 ChatGPT，再设置 `WORLDMAX_CODER_AUTH=subscription`。订阅仅用于编程。

运行 `./worldmax doctor` 检查本机环境和配置。通过后可选择命令行或 Web 工作台。

> 编程智能体会自动执行工具，配置的服务可能收到提示词和素材。请在独立环境中使用可信输入，工作台仅供本机访问。详见[安全说明](.github/SECURITY.md)。

## 命令行生成与续跑

生成三个镜头，每镜约 5 秒。正式生成可能产生费用，追加 `--dry-run` 可只检查参数和环境。

```bash
./worldmax generate "温室里的机器人给一株向日葵浇水" --plots 3 --shots 3 --shot-seconds 5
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

工作台需要 Node.js（推荐 22）和 npm。运行 `./worldmax web`，首次启动会自动安装前端依赖并构建。打开[本地工作台](http://127.0.0.1:4174)，可从创意、剧本或 JSON 开始，编辑分镜和资产，查看每镜的白模、参考图与成片。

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
| Chromium 启动失败 | 在当前虚拟环境运行 `python -m playwright install chromium`，或设置 `WORLDMAX_CHROMIUM` 指向浏览器。 |
| 自检通过但请求失败 | 自检只检查本机。核对[网关接口和模型权限](docs/gateway.md)。 |
| 无法确认视频请求是否已受理 | 重试前先[核对网关任务](docs/gateway.md#recovery)，避免重复计费。 |

[本地 GPU 视频生成](docs/local-video.md#本地推理) · [贡献指南](.github/CONTRIBUTING.md) · [Apache-2.0 许可](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md)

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
