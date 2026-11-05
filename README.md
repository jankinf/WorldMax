# WorldMax

一个生成长视频的多智能体框架。内核是 Code Video Model：整部片子由一个 coding agent 维护的**同一个三维世界**承载，每个镜头都在这个世界里取景，渲染出 proxy 视频，再由 MiniMax-H3 以 R2V 模式（proxy + 参考图）渲染成真实画面。ViMax 那一侧提供了剧本生成、参考图资产管理和断点续跑的流水线。

## 为什么这样设计

| 传统长视频 Agent 的问题 | WorldMax 的做法 |
|---|---|
| 片段各自生成，世界演进不连续 | 全片只有一个世界、一条时间轴；镜头 N 在镜头 N-1 之后的世界副本里编排，已有文件被冻结 |
| 运动、机位、空间关系靠视频模型猜 | 在世界里算准，写进 proxy；视频模型只负责画质 |
| 参考图和画面布局对不上 | 场景图、道具图从世界里拍出来再转成真实质感，和 proxy 的几何完全一致 |
| 分镜写出来的画面世界里拍不了 | 分镜在世界建好之后才做，只能用世界里已有的点位（marks）和机位（cameras） |

## 流程与 Agent

```
创意
 ├─ ① script_writer      情节链（全局角色/场景/道具表、因果链、伏笔）→ 剧本（台词与动作）
 ├─ ② world_coder        建世界：每行一个模块；world.json 记录点位、机位、范围和故事里会出现的所有状态
 │                        → 流水线验证（文件、schema、渲染、逐个 setView），不通过就交回 coder 修复
 ├─ ③ storyboard         在世界地图上做分镜：每镜 10.08 秒（两个模型窗口），注明起始机位和每个角色站的点位
 ├─ ④ reference_assets   资产库：场景（常态 + 每种时段/状态）和道具从世界里拍，再重绘为真实质感；
 │                        角色画定妆照和特写
 ├─ ② world_coder        逐镜头编排：在冻结的世界副本里写镜头程序，接上一镜的真实末帧 → proxy.mp4
 │                        改动世界文件会被还原并要求重做；新增模块通过 patch 合回世界
 ├─ ④ reference_assets   每镜参考帧：proxy 首帧（构图）+ 本镜用到的场景/角色/道具参考图 → reference.png
 └─ ⑤ video_producer     MiniMax-H3 R2V 生成每段 clip → 拼接 final.mp4
```

| Agent | 目录 | 产物 |
|---|---|---|
| 写剧本 | `agents/script_writer/` | `script/plot_chain.json`、`screenplay.json`、`screenplay.txt` |
| 全局 coding agent | `agents/world_coder/` | `world/`（世界 + `world.json`），`shots/shot_NNN/proxy.mp4`；按 `skills/blockout/SKILL.md` 只做粗糙白模 |
| 分镜脚本 | `agents/storyboard/` | `storyboard/shots.json` |
| 参考图资产管理 | `agents/reference_assets/` | `assets/library.json` 及各图，`shots/shot_NNN/reference.png` |
| 视频生成 | `agents/video_producer/` | `shots/shot_NNN/video.mp4`，`final/final.mp4` |

各 agent 之间不互相 import，只通过运行目录里的文件交接，由 `agents/pipeline.py` 串起来。公共基础设施放在 `core/`：配置、文本/图像/视频客户端、渲染器、ffmpeg、运行目录。

## 使用

```bash
cd WorldMax
# configs/worldmax.local.yaml 里填 api_key（文本、图像、视频、coding agent 共用这一个 key）

python -m agents.pipeline "一把旧钥匙打开了书店老板隐藏二十年的秘密" --genre suspense_thriller

# 先低成本试跑：只编排、渲染、拼接前 2 个镜头
python -m agents.pipeline "..." --shots-limit 2

# 断点续跑（已有产物全部复用，不会重复付费）
python -m agents.pipeline --job outputs/20261030-154200-xxx

# 从某一阶段重做；旧结果移到 job/archive/，不会删除
python -m agents.pipeline --job outputs/... --from storyboard
```

网页端还支持：

- **剧本导入**：新建项目时粘贴纯文本剧本，WorldMax 只从中提取角色/场景/道具表、节拍和对齐后的场次，不重新创作剧情；也可以导入含 `plotChain` 与 `screenplay` 的结构化 JSON（网页里可下载模板）。导入后仍先建世界，再做分镜。
- **逐项编辑**：情节链、剧本、分镜、资产图（上传替换 / 按描述重画 / 改描述）都可以在网页里修改；世界可以用自然语言让 coding agent 修改。
- **范围重建**：保存只写文件，并在 `job.json` 里标记待重建的 stage；用户在「查看并重建」里确认后，才归档并重做受影响的部分。有未重建修改时普通运行会被拒绝（CLI 可用 `--allow-stale` 显式忽略）。
- **命令行入口**：`--revise-world FILE` 只修改并验证世界；`--regenerate-asset` 处理 `assets/regenerate_request.json` 里的一张资产图，两种模式都复用流水线的锁与日志。

| 参数 | 默认 | 说明 |
|---|---|---|
| `--plots N` | 8 | 情节节点数（至少 3；≥5 时强制覆盖五个叙事阶段） |
| `--shots N` | 16 | 目标镜头数，每个 10.08 秒（2 × 5.04 秒模型窗口） |
| `--shots-limit N` | — | 只做前 N 个镜头并拼接 |
| `--genre` | modern_urban | sci_fi、suspense_thriller、fantasy、martial_arts_xianxia、post_apocalyptic、military_realism、military_action、romance、comedy |
| `--style` | cinematic_realism | 3d_animation、2d_anime、chinese_ink、cyberpunk、retro_film、dark_fantasy、minimalist_illustration |
| `--from STAGE` | — | script / world / storyboard / assets / shots / references / video / final；旧结果移到 job 的 archive/ |
| `--revise-world FILE` | — | 只对已有世界应用 FILE 里的自然语言修改并验证，不继续跑下游 |
| `--regenerate-asset` | — | 重画 `assets/regenerate_request.json` 指定的资产图，不继续跑下游 |
| `--allow-stale` | — | 有待重建的网页编辑时仍强制运行（默认拒绝，避免沿用旧下游） |
| `--video-backend` | local | `local`：H3 checkpoint，用 proxy 约束运动；`api`：网关首尾帧插值，不用 GPU，记为 degraded |

画幅固定 16:9。渲染合约：960×544、24fps；一个镜头 242 帧（10.08 秒），由两段 H3 训练长度内的 121 帧窗口拼成，第二段从第一段的真实末帧接着生成。

## 自动执行与失败恢复

一条命令从创意跑到成片，不需要人工干预；中途任何地方断掉，重跑同一条命令即可。

- **阶段账本**：每个阶段在 `job.json` 的 `status` 与 `stages` 里记录开始时间、完成时间或错误；
  网页据此显示进度与失败原因，并给出「从这里继续」。
- **失败即停、可续跑**：某个阶段失败时流水线停下并记录是哪个阶段、什么错误，
  已完成阶段与阶段内已完成的工作（世界修复轮、单个镜头、单段视频）全部保留；
  `--job` 重跑时只做未完成的部分。
- **开跑前自检**：`ffmpeg/ffprobe`、Playwright、`copilot` CLI、本地 checkpoint、API key
  在创建任务前一次性检查，缺什么直接报出来，不会跑到一半才失败。
- **阶段内重试**：世界和每个镜头被验证拒绝时，会自动带问题清单再交给 coding agent 修（`coder_repairs`）；
  已验证的世界、已渲染的镜头、已生成的视频都跳过。
- **`--dry-run`**：打印解析后的参数与环境检查结果，不创建任务、不花钱。
- **`--shots-limit N`**：先只做前 N 个镜头并拼成成片，确认方向再补全（已完成的不会重做）。
- **SIGTERM / Ctrl-C**：记录为 `interrupted`，释放运行锁，下次可以直接续跑。

## 运行环境要求

| 依赖 | 要求 | 说明 |
|---|---|---|
| Python | 能 import `torch` 与带 `ComponentsManager` 的 `diffusers`（即代码里的 cvm 环境） | 用 `WORLDMAX_PYTHON` 指定；开跑前自检会报错 |
| ffmpeg | **>= 6**（用到 `-fps_mode`） | PATH 上的 `/usr/bin/ffmpeg` 往往只有 4.x；用 `WORLDMAX_FFMPEG` / `WORLDMAX_FFPROBE` 指向新版本 |
| Playwright | 已安装 Chromium | 世界渲染器用 |
| copilot CLI | 在 PATH 上 | 世界与镜头编排的 coding agent |
| 本地视频后端 | 生成卡上约 **50 GB 空闲显存**（一张整卡最稳） | 共享机器上显存不够时，用 `--video-backend api` |
| API 视频后端 | 无需 GPU | 首尾帧条件化，`job.json` 里标 `degraded` |

## 配置 `configs/worldmax.local.yaml`

| 键 | 默认 | 说明 |
|---|---|---|
| `base_url` / `api_key` | geekai.co | 所有模型共用的网关 |
| `text_model` / `coder_model` | deepseek-flash | 剧本与分镜 / coding agent（copilot CLI，BYOK 自动注入，无需 export） |
| `image_model` | doubao-seedream-5.0-pro | 资产库和每镜参考帧 |
| `video_model` | minimax-h3 | api 后端使用 |
| `video_backend`, `model_root`, `text_device`, `generation_device`, `keep_steps`, `seed` | local … | 本地 H3；相对路径按 WorldMax 目录解析 |
| `coder_repairs` | 2 | 世界和每个镜头验证失败后，coder 最多再修几轮 |
| `image_workers` | 4 | 图像并发数 |

每个键也可以用环境变量 `WORLDMAX_<键名大写>` 覆盖。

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

## 来源

- ViMax：情节链模型与校验、剧本分批扩写、题材要点、参考图选择思路
- CodeVideoModel：H3 ref2va 运行时（`core/backbone.py`）、Playwright 确定性渲染器（`core/render.py`）、copilot BYOK 方式
- WorldMax 新增：白模技能（`agents/world_coder/skills/blockout/`，只做方块白模以控制 token）、持久世界与冻结/还原/补丁机制、世界验证与修复轮次、基于世界地图的分镜、从世界拍摄的资产库与状态变体、镜头时间偏移、混合音频的安全拼接、基于 archive 的重做
