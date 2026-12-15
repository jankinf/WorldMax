# WorldMax

[English](README.md) · **简体中文** · [快速开始](#快速开始) · [网关要求](docs/gateway.md) · [常见问题](#常见问题) · [安全说明](SECURITY.md)

WorldMax 把一段故事拆成多个镜头，让它们共享同一个 Three.js 世界。编程智能体在世界里安排角色、动作和机位。浏览器渲染的白模视频（proxy）提供运动和构图，参考图提供外观，视频模型生成各镜头的成片。

**《向日葵》**　橙色园艺机器人沿温室工作台驶近，给向日葵浇水，花朵缓缓抬头。左侧是 Three.js 白模，右侧是视频模型生成的结果。

![三镜头白模与成片同步对比](docs/demo/comparison.webp)

[观看成片](docs/demo/final.mp4) · [查看 Proxy](docs/demo/proxy.mp4) · [离线对比页](docs/demo/index.html)

克隆仓库后，用支持 H.264 的浏览器直接打开 `docs/demo/index.html`，即可同步拖动两段视频或跳转到指定镜头。无需安装依赖或配置密钥。演示已静音，切镜时花朵的姿态仍有跳变。

**预览版状态**　这次三镜任务使用 Codex 本机 ChatGPT 登录编程，剧本、图像和视频走网关。进程中断后用同一任务续跑，生成文件全程未手改。另已用两张 A800 单独验证本地 Ref2VA 的一个视频窗口。

## 镜头怎样衔接

[调度器](agents/video_producer/schedule.py) 在前一镜的最后一秒和后一镜的第一秒各采样五次，按实体类别和画面占比计算可见实体的加权交并比。

```mermaid
flowchart TD
    A[相邻镜头的可见实体] --> B{重叠分数}
    B -->|≤ 0.20| C[并行 · 可独立生成]
    B -->|0.20 到 0.60 之间| D[锚定 · 保持外观]
    B -->|≥ 0.60| E[串行 · 尽量接续上一镜末帧]
    D --> F[等待上一镜完成]
    E --> F
```

视频参考模式下，锚定和串行使用相同的末帧附件，提示词对接续动作的要求不同。无法读取实体时，先等上一镜完成，再按外观参考处理。关键帧模式不附加上一镜末帧。同组镜头可由 API 并发生成，本地视频后端逐镜处理。

## 流程与 Agent

```
创意
 ├─ ① script_writer      情节链（全局角色/场景/道具表、因果链、伏笔）→ 剧本（台词与动作）
 ├─ ② storyboard         把剧本拆成镜头，每镜可选 5、10 或 15 秒
 ├─ ③ world_coder        按剧本和分镜建世界，world.json 记录点位、机位、范围和状态
 │                        → 流水线验证文件、schema、渲染和 setView，失败时交回 coder 修复
 ├─ ④ reference_assets   资产库：场景（常态 + 每种时段/状态）和道具从世界里拍，再重绘为真实质感；
 │                        角色画定妆照和特写
 ├─ ③ world_coder        逐镜头编排：在冻结的世界副本里写镜头程序 → proxy.mp4
 │                        改动世界文件会被还原并要求重做；新增模块通过 patch 合回世界
 ├─ ④ reference_assets   每镜参考帧：proxy 首帧（构图）+ 本镜用到的场景/角色/道具参考图 → reference.png
 └─ ⑤ video_producer     通过 API 或本地模型生成每段 clip → 拼接 final.mp4
```

| Agent | 目录 | 产物 |
|---|---|---|
| 写剧本 | `agents/script_writer/` | `script/plot_chain.json`、`screenplay.json`、`screenplay.txt` |
| 全局 coding agent | `agents/world_coder/` | `world/`（世界 + `world.json`），`shots/shot_NNN/proxy.mp4`；按 `skills/blockout/SKILL.md` 只做粗糙白模 |
| 分镜脚本 | `agents/storyboard/` | `storyboard/shots.json` |
| 参考图资产管理 | `agents/reference_assets/` | `assets/library.json` 及各图，`shots/shot_NNN/reference.png` |
| 视频生成 | `agents/video_producer/` | `shots/shot_NNN/video.mp4`，`final/final.mp4` |

各阶段通过运行目录里的文件交接，由 `agents/pipeline.py` 串起来。公共基础设施放在 `core/`：配置、文本/图像/视频客户端、渲染器、ffmpeg、运行目录。

## 快速开始

默认通过网关生成，需要网关 API Key、[uv](https://docs.astral.sh/uv/) 和 Python 3.10 或更新版本、ffmpeg/ffprobe（FFmpeg 6 或更新版本）和一种[编程智能体 CLI](docs/gateway.md#coding-agents)（Codex、Copilot 或 Claude Code）。本机用 Chromium 渲染 proxy，无需安装 PyTorch 或下载模型权重。使用网页工作台时还需要 Node.js 和 npm。

> **运行权限**  编程智能体会编写和审查 Three.js 世界与镜头代码，根据检查结果修改文件。选择 Copilot 时，构建与代码审查会使用 `--allow-all-tools` 自动执行工具。任务目录不提供系统级隔离。请在独立开发环境中使用可信剧本和素材，并只给网关密钥授予所需权限。工作台默认仅监听本机，请勿直接暴露到公网。

在仓库根目录创建虚拟环境并安装依赖。已有旧版 YAML 的用户请先看[迁移说明](#迁移旧配置)，跳过复制模板的步骤。

```bash
uv sync --locked --no-dev
source .venv/bin/activate
python -m playwright install chromium
cp -n .env.example .env
chmod 600 .env
```

按默认视频流程，在本地 `.env` 填好[模板](.env.example)前五项，即网关地址、密钥和文本、图像、视频模型 ID。也可以在工作台「设置」中填写。非空系统环境变量优先。正式运行会把提示词、参考图和 proxy 视频发送给相应服务。

在「设置 → 编程智能体」选择认证方式，或在 `.env` 中配置。

- **网关 API（默认）**　填写 `WORLDMAX_CODER_MODEL`，选择支持工具调用和图片输入的模型。
- **本机 CLI 登录（订阅）**　以默认的 Codex 为例，先运行一次 `codex login` 登录 ChatGPT，再设置 `WORLDMAX_CODER_AUTH=subscription`。无需填写编程密钥或模型 ID。登录失败不会自动改用编程网关。

可用 `WORLDMAX_CODER_BACKEND=copilot` 或 `WORLDMAX_CODER_BACKEND=claude` 切换后端。各后端的登录命令、检查范围和计费说明见[编程智能体配置](docs/gateway.md#coding-agents)。临时测试可运行 `./worldmax "自检" --coder-auth subscription --dry-run`。续跑时会重新读取本地配置。

可参考[两种完整配置示例](docs/gateway.md#configuration-examples)。`./worldmax doctor` 逐项检查本机环境和配置，`--dry-run` 还会显示本次任务参数。两者均不调用生成服务，也不验证远端权限。

```bash
./worldmax doctor

# 先做环境自检，不创建任务
./worldmax "一把旧钥匙打开了书店老板隐藏二十年的秘密" --plots 3 --shots 3 --shot-seconds 5 --shots-limit 1 --dry-run

# 生成前 1 个镜头。上游剧本、分镜、建世界和资产库也会运行，并可能产生费用
./worldmax "一把旧钥匙打开了书店老板隐藏二十年的秘密" --plots 3 --shots 3 --shot-seconds 5 --shots-limit 1

# 如果试跑中断，继续第一镜，保留原来的限制
./worldmax --job 'outputs/你的任务目录'

# 第一镜满意后，解除限制，复用已完成的第一镜并补齐剩余镜头
./worldmax --job 'outputs/你的任务目录' --all-shots

# 打开本机网页工作台
./worldmax web
```

启动后访问 [本地工作台](http://127.0.0.1:4174)。可以从创意、剧本或结构化 JSON 开始。

在顶栏或弹窗中可随时切换 **简体中文** 和 **English**。首次访问时，中文浏览器默认使用简体中文，其他浏览器默认使用英文。手动选择后，浏览器会记住偏好。切换时保留当前项目、视图和未保存的编辑，不会翻译提示词、模型输出或日志，也不会启动生成。

如果更新代码后没有看到语言选择框，请执行 `npm --prefix web ci && npm --prefix web run build`，然后刷新页面。

![新建项目时可以选择剧本来源、画风和镜头参数](docs/images/workspace.png)

网页端还支持以下操作。

- **剧本导入**：新建项目时粘贴纯文本剧本，WorldMax 只从中提取角色/场景/道具表、节拍和对齐后的场次，不重新创作剧情；也可以导入含 `plotChain` 与 `screenplay` 的结构化 JSON（网页里可下载模板）。导入后先做分镜，再根据分镜建世界。
- **逐项编辑**：情节链、剧本、分镜、资产图（上传替换 / 按描述重画 / 改描述）都可以在网页里修改；世界可以用自然语言让 coding agent 修改。
- **范围重建**：保存只写文件，并在 `job.json` 里标记待重建的 stage；用户在「查看并重建」里确认后，才归档并重做受影响的部分。有未重建修改时普通运行会被拒绝（CLI 可用 `--allow-stale` 显式忽略）。
- **命令行入口**：`--revise-world FILE` 只修改并验证世界；`--regenerate-asset` 处理 `assets/regenerate_request.json` 里的一张资产图，两种模式都复用流水线的锁与日志。

| 参数 | 默认 | 说明 |
|---|---|---|
| `--plots N` | 8 | 情节节点数（至少 3；≥5 时强制覆盖五个叙事阶段） |
| `--shots N` | 16 | 目标镜头数 |
| `--shot-seconds` | 10 | 镜头时长选 5、10 或 15 秒 |
| `--shots-limit N` | — | 只做前 N 个镜头并拼接，限制会保存在任务中 |
| `--all-shots` | — | 清除试跑限制并补齐整片。加 `--dry-run` 可预览参数，不修改任务 |
| `--genre` | modern_urban | sci_fi、suspense_thriller、fantasy、martial_arts_xianxia、post_apocalyptic、military_realism、military_action、romance、comedy |
| `--style` | cinematic_realism | 3d_animation、2d_anime、chinese_ink、cyberpunk、retro_film、dark_fantasy、minimalist_illustration |
| `--from STAGE` | — | script / storyboard / world / assets / shots / references / video / final。旧结果移到任务的 `archive/` |
| `--revise-world FILE` | — | 只对已有世界应用 FILE 里的自然语言修改并验证，不继续跑下游 |
| `--regenerate-asset` | — | 重画 `assets/regenerate_request.json` 指定的资产图，不继续跑下游 |
| `--allow-stale` | — | 有待重建的网页编辑时仍强制运行（默认拒绝，避免沿用旧下游） |
| `--coder-backend` | 本地配置，缺省为 `codex` | 本次命令使用 `codex`、`copilot` 或 `claude` |
| `--coder-auth` | 本地配置，缺省为 `api` | 本次命令使用网关 `api` 或本机登录 `subscription` |
| `--video-backend` | api | `api` 使用网关，`local` 使用本地 H3 checkpoint |

渲染合约为 960×544、24 fps。5、10、15 秒的镜头分别对应 121、242、363 帧。网关默认使用 `WORLDMAX_VIDEO_REFERENCE=reference`，同时提交 proxy 视频和参考图。改用 `keyframes` 时仅发送首尾帧，结果标记为 `degraded`。

## 自动执行与失败恢复

一条命令可以从创意跑到成片。任务中断后，用 `--job` 指定原任务目录继续。

- **阶段账本**：每个阶段在 `job.json` 的 `status` 与 `stages` 里记录开始时间、完成时间或错误；
  网页据此显示进度与失败原因，并给出「从这里继续」。
- **失败即停、可续跑**：某个阶段失败时流水线停下并记录是哪个阶段、什么错误，
  已完成阶段与阶段内已完成的工作（世界修复轮、单个镜头、单段视频）全部保留；
  `--job` 重跑时只做未完成的部分。
- **开跑前自检**会检查 FFmpeg、Playwright Chromium、所选编程 CLI 和网关 Key。选择本地视频后端时还会检查 checkpoint、PyTorch 和 Diffusers。
- **阶段内重试**：世界和每个镜头被验证拒绝时，会自动带问题清单再交给 coding agent 修（`WORLDMAX_CODER_REPAIRS`）；
  已验证的世界、已渲染的镜头、已生成的视频都跳过。
- **`--dry-run`**：打印解析后的参数与环境检查结果，不创建任务、不花钱。
- **`--shots-limit N`**：先只做前 N 个镜头并拼成成片，确认方向再补全（已完成的不会重做）。
- **SIGTERM / Ctrl-C**：记录为 `interrupted`，释放运行锁，下次可以直接续跑。

## 可选的本地视频后端

`local` 只把视频生成换成本地 MiniMax-H3 Ref2VA 推理，剧本和图像仍需网关。编程智能体使用单独选择的认证方式。使用带 NVIDIA GPU 的独立 Python 环境，先按 [CodeVideoModel 安装指南](https://github.com/code-video-model/CodeVideoModel/tree/404e03d67c2977b441622ce94411470bb84984a8#installation) 安装匹配的 CUDA PyTorch，再执行以下命令。

```bash
uv pip install --python "$VIRTUAL_ENV/bin/python" -r pyproject.toml -r requirements-local.txt
python -m playwright install chromium
```

使用上游的 `download_h3.py` 下载 checkpoint，默认目录是 `models/MiniMax-H3-ref2va`。模型权重适用 [MiniMax H3 Community License Agreement](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE)。将 `WORLDMAX_VIDEO_BACKEND` 设为 `local`，或运行时传入 `--video-backend local`。按 GPU 数量配置 `WORLDMAX_TEXT_DEVICE` 和 `WORLDMAX_GENERATION_DEVICE`，使用独立环境时可通过 `WORLDMAX_PYTHON` 指定解释器。

默认文本编码使用 `cuda:1`，视频生成使用 `cuda:0`。如果只看得到一张卡且显存足够，将两项都设为 `cuda:0`。先运行 `./worldmax "自检" --video-backend local --dry-run` 检查可见 CUDA 设备、H3 依赖、本地索引和权重分片。自检无法保证显存足够，也不验证文件内容。完整哈希校验请用[上游脚本](https://github.com/code-video-model/CodeVideoModel/blob/404e03d67c2977b441622ce94411470bb84984a8/download_h3.py) 加 `--verify-only --output /权重目录的绝对路径`。

### 本地视频验收（issue #2）

[验收脚本](scripts/validate_local.py) 取《向日葵》白模视频前 121 帧和示例成片首帧，调用 `core.video.generate`。种子为 42，20 步去噪中的前 5 步使用白模视频。每次输出到新的 `outputs/h3-*/sunflower.mp4`。缺少网关配置时 doctor 仍会返回非零退出码，本测试只需本地 H3 与 FFmpeg 检查通过。

含加载与释放模型共耗时 576.6 秒。每 500 毫秒采样一次，生成卡和文本卡显存峰值分别为 76.73 GiB 和 75.38 GiB。进程常驻内存在释放模型时达到峰值 136.97 GiB。单卡及 RTX 3090 尚未验证。上游哈希校验通过。输出完整解码通过，视频为 H.264、960 × 544、24 fps、121 帧（5.042 秒），音频为 48 kHz 双声道 AAC。跟踪推理进程及子进程的 connect 调用，未发现 IPv4 或 IPv6 连接。

使用上文准备的本地化权重，替换上游校验脚本路径后执行以下命令。请在独立环境中安装 [GPU 依赖锁文件](requirements-local.lock)。视频验收使用 `filelock==4.1.0`，默认项目要求 `filelock<4`，两者需要分开安装。

Linux x86-64 · 2 × NVIDIA A800-SXM4-80GB · NVIDIA 610.57.04 · Python 3.10.12 · PyTorch 2.7.1+cu126 · Diffusers 0.40.0.dev0 (90b4e34) · FFmpeg 6.0 · MiniMax-H3 `42ed227ee7df40d41602854ae760620d6eb651fe`

```bash
uv venv --python 3.10 outputs/h3-venv
export WORLDMAX_PYTHON="$PWD/outputs/h3-venv/bin/python"
uv pip install --python "$WORLDMAX_PYTHON" --index https://download.pytorch.org/whl/cu126 \
  torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1
uv pip install --python "$WORLDMAX_PYTHON" -r requirements-local.lock
export CUDA_VISIBLE_DEVICES=0,1 WORLDMAX_TEXT_DEVICE=cuda:1 WORLDMAX_GENERATION_DEVICE=cuda:0
export WORLDMAX_MODEL_ROOT="$PWD/models/MiniMax-H3-ref2va"
python3 /path/to/CodeVideoModel/download_h3.py --verify-only --output "$WORLDMAX_MODEL_ROOT"
./worldmax doctor --video-backend local
HF_HUB_OFFLINE=1 "$WORLDMAX_PYTHON" -m scripts.validate_local
```

## 配置 env

CLI 与工作台都通过 Python 的 `python-dotenv` 读取项目根目录的 `.env`。复制 [.env.example](.env.example) 后填写，勿提交本地文件。不要用 shell 执行它。含空格或 `#` 的值请用单引号包住。系统环境变量优先于文件，空值使用程序内置选项。

| 变量 | 用途 |
|---|---|
| `WORLDMAX_BASE_URL`、`WORLDMAX_API_KEY` | 公共网关 API 根地址（含版本路径）和密钥 |
| `WORLDMAX_TEXT_MODEL`、`WORLDMAX_CODER_MODEL` | 文本模型 ID 和编程网关模型 ID。使用本机登录时忽略后者 |
| `WORLDMAX_CODER_AUTH` | `api`（默认）或 `subscription`（本机 CLI 账号登录） |
| `WORLDMAX_CODER_BACKEND` | `codex`（默认）、`copilot` 或 `claude` |
| `WORLDMAX_CODER_BASE_URL`、`WORLDMAX_CODER_API_KEY` | 可选的独立编程网关。地址不同于公共网关时必须填写专用密钥 |
| `WORLDMAX_IMAGE_MODEL`、`WORLDMAX_VIDEO_MODEL` | 参考图及 API 视频模型 ID |
| `WORLDMAX_VIDEO_BACKEND` | 默认 `api`，本地推理填 `local` |
| `WORLDMAX_VIDEO_REFERENCE`、`WORLDMAX_VIDEO_RESOLUTION` | 默认 `reference`，可选 `keyframes`。分辨率留空时由服务决定 |
| `WORLDMAX_CHROMIUM` | 可选，填本机 Chrome 或 Chromium 可执行文件路径 |
| `WORLDMAX_FFMPEG`、`WORLDMAX_FFPROBE` | 可选，覆盖 PATH 中的工具 |

### 迁移旧配置

旧版用户在复制模板前运行 `uv run --locked python -m core.settings_io migrate`，将本地 `configs/worldmax.local.yaml` 转为 `.env`。迁移保留原文件，若已有 `.env` 则停止。原先的环境变量仍然有效。

网关需要支持文本 `/chat/completions`和可接收参考图的 `/images/generations`。编程使用 API 时还需要[所选 CLI 的接口](docs/gateway.md#coding-agents)。API 视频还需要 `/files` 返回上传地址、`/videos/generations` 返回任务 ID，以及 `/videos/{task_id}` 提供状态和成片地址。仅支持文本对话的网关无法完成整条流程。视频默认沿用公共网关。若 `WORLDMAX_VIDEO_BASE_URL` 指向不同的 API 根地址，必须同时设置 `WORLDMAX_VIDEO_API_KEY`。

## 常见问题

| 现象 | 处理方式 |
|---|---|
| 找不到配置或设置未生效 | 检查仓库根目录的 `.env`。已导出的同名环境变量优先，工作台会标明这些字段。 |
| Chromium 启动失败 | 在当前虚拟环境运行 `python -m playwright install chromium`，或把浏览器的绝对路径填入 `WORLDMAX_CHROMIUM`。 |
| 找不到编程 CLI | 在当前终端运行所选工具的 `copilot --version`、`codex --version` 或 `claude --version`。只需安装选中的工具。 |
| 已登录但仍提示缺少 `coder_model` | 查看 `--dry-run` 输出的 `coder_auth`。使用订阅时应为 `subscription`，请检查环境变量或上次是否只用了单次命令行参数。 |
| 视频任务受理状态不明 | 按[恢复说明](docs/gateway.md#recovery)先核对网关任务，避免重复提交。 |
| 缓存视频损坏 | 从备份恢复该镜头，或在工作台明确选择重建。重建可能产生费用。 |
| 自检通过但请求失败 | 自检不验证模型和远端权限。检查[网关协议](docs/gateway.md)、版本路径以及模型是否接受视频参考。 |
| 续跑后还是试片 | `--job` 沿用原范围，补齐整片要加 `--all-shots`。 |
| 提示任务正在运行 | 先检查工作台和原终端。避免并发重建，不要手动删除锁文件。 |

## 运行目录

```
outputs/<时间>-<标题>/
  job.json                 各阶段完成情况
  script/                  plot_chain.json, screenplay.json, screenplay.txt
  world/                   case/（世界代码）, world.json, views/, logs/, TASK.md, REPAIR.md
  storyboard/shots.json
  assets/                  characters/ locations/（含 variants/）props/（含 states/）library.json
  shots/shot_000/          TASK.md, case/, proxy.mp4, proxy_preview.png, reference.png, video.mp4, manifest.json
  final/final.mp4, final.png
  archive/                 --from 移走的旧结果
```

## 许可证

WorldMax 的原创代码采用 [Apache-2.0](LICENSE)。上游代码的许可与版权声明见 [第三方声明](THIRD_PARTY_NOTICES.md)。

## 来源

- ViMax 提供了情节链模型与校验、剧本分批扩写、题材要点和参考图选择思路。 [ViMax MIT 许可证](LICENSES/ViMax-MIT.txt)
- CodeVideoModel 提供了 H3 Ref2VA 运行时和 Playwright 渲染器的上游实现，Copilot BYOK 接入也参考了该项目。 [CodeVideoModel Apache-2.0 许可证](https://github.com/code-video-model/CodeVideoModel/blob/404e03d67c2977b441622ce94411470bb84984a8/LICENSE)
- 随仓库分发的 Three.js 使用 MIT 许可证，文本位于 [vendor/LICENSE.threejs](vendor/LICENSE.threejs)。
- WorldMax 新增：白模技能（`agents/world_coder/skills/blockout/`，只做方块白模以控制 token）、持久世界与冻结/还原/补丁机制、世界验证与修复轮次、按分镜建世界、从世界拍摄的资产库与状态变体、镜头时间偏移、混合音频的安全拼接、基于 archive 的重做

## 开发检查

在仓库根目录运行。离线测试使用模拟模型，流水线测试需要 PATH 内有 FFmpeg 和 ffprobe。

```bash
uv sync --locked
uv run --locked ruff check
uv run --locked vulture
uv run --locked python -m unittest discover -s tests -v
uv run --locked python tests/test_editor.py
uv run --locked python tests/test_schedule.py
uv run --locked python tests/test_pipeline.py
npm --prefix web ci
npm --prefix web run typecheck
npm --prefix web run build
uv run --locked python tests/web_i18n.py
```
