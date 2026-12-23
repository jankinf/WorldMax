# 架构与开发

[使用指南](README.md) · [English](../en/architecture.md)

命令行和工作台调用同一条 Python 流水线。每个任务通过文件传递产物。要理解一次运行，从[阶段定义](../../src/worldmax/core/workflow.py)和[流水线](../../src/worldmax/app/pipeline.py)开始。

| 阶段 | 主要产物，相对于任务目录 |
|---|---|
| `script` | `script/plot_chain.json`、`script/screenplay.json` |
| `storyboard` | `storyboard/shots.json`，分镜使用已登记的名称描述场景 |
| `world` | `world/world.json`、`world/case/`，共享场景和渲染代码 |
| `assets` | `assets/library.json` 与角色、场景、道具的外观图 |
| `shots` | `shots/shot_000/proxy.mp4`，由浏览器渲染构图和动作 |
| `references` | 同目录的 `reference.png`、`reference_record.json` |
| `video` | 同目录的 `video.mp4`、`last_frame.png`、`video.json` |
| `final` | `final/final.mp4` |

人物和运动物体都能登记为主体。[白模模板](../../src/worldmax/agents/world_coder/templates/figure.js)为人物提供直立标记。刚性物体可通过 `parts` 传入最多 12 个盒体或圆柱，以米为单位描述轮廓。最低点必须接触 y = 0 的地面，最高点与登记高度一致。续跑未完成的世界时，源码与交付文件都要通过校验才能复用。

## 修改代码时从哪里开始

- [app](../../src/worldmax/app/) 管理预检、执行、编辑、重建计划和归档。重建预览和实际执行共用范围计算。修改依赖时，分别检查白模的连续性和视频末帧的引用。
- [agents](../../src/worldmax/agents/) 组织剧本、分镜、世界、资产和视频任务。编程角色、技能与[渲染模板](../../src/worldmax/agents/world_coder/templates/)跟随世界编排模块。
- [backends](../../src/worldmax/backends/) 连接编程 CLI、文本、图片和视频服务。视频入口按后端分派，加载 H3 时才需要 GPU 依赖。
- [core](../../src/worldmax/core/) 提供配置、锁、产物校验、日志、浏览器渲染和媒体工具。项目参数保存在任务里，服务配置来自环境和 `.env`。
- [Web 服务](../../src/worldmax/web/) 启动 Python 子进程并提供文件访问和事件流。[界面](../../web/src/)使用 Python 返回的流程和默认值。修改进程协议时保持 JSON 响应与日志分离。

开发使用 `uv sync --locked`，前端使用 `npm --prefix web ci`。按[贡献指南](../../.github/CONTRIBUTING.md#local-checks)运行检查。调试任务时先看[日志](diagnostics.md)，测试使用临时目录和模拟网关，避免触发真实请求。
