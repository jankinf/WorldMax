# 命令行生成与续跑

[使用指南](README.md) · [English](../en/cli.md)

在仓库根目录操作。`./worldmax` 自动使用 `.venv`，也可用下文的 `uv run --locked worldmax`。

运行 `./worldmax setup` 创建本地配置并安装 Chromium。已有的 `.env` 会保留。使用系统浏览器时，设置 `WORLDMAX_CHROMIUM` 指向可执行文件，或用 `--skip-browser` 暂缓安装。

## 第一次生成

先检查工具和[配置](../gateway.md#configuration-examples)。第二条命令只解析参数并在本机检查环境，核对返回的 `problems` 列表。

```bash
uv run --locked worldmax doctor
uv run --locked worldmax generate "一列朱红色微缩电车穿过覆雪高架桥，缓缓停在亮着暖灯的小站" --plots 3 --shots 3 --shot-seconds 5 --shots-limit 1 --dry-run
```

确认模型和额度后，去掉 `--dry-run` 执行。生成可能收费。即使只试一镜，剧本、分镜、三维世界和共享资产也会为全片准备。镜头编排、参考帧、视频和拼接只处理选定范围。

| 选项 | 默认值 | 作用 |
|---|---|---|
| `--plots` | 8 | 创意生成至少 3 个情节节点 |
| `--shots` | 16 | 分镜目标，每个情节 1 到 4 镜。超过上限会下调 |
| `--shot-seconds` | `WORLDMAX_SHOT_SECONDS` (10) | 选择 5、10 或 15 秒，对应 121、242、363 帧 |
| `--shots-limit` | 全片 | 从第一镜起选前 N 镜 |
| `--video-backend` | 按配置，默认 `api` | 可选 `h3` 和 `local`，任务保存所选后端 |
| `--coder-backend`、`--coder-auth` | 按配置，默认 `codex` 和 `api` | 仅本次覆盖，续跑时需再次传入或写入 `.env` |

在[工作台设置](workspace.md)查看服务 ID，用 `--gateway-id`、`--agent-id`、`--video-id` 指定服务。新项目会保存所选 ID，包括已设定的默认服务。视频服务决定使用哪个后端，显式选择后端会跳过与其不兼容的默认视频服务。续跑时覆盖 ID 仅本次生效。已绑定的配置被删除后，请恢复该配置或明确指定替代 ID。

## 找回任务

将 `outputs/JOB` 替换成终端打印的目录。以下命令按目标选一条。

| 目标 | 命令 |
|---|---|
| 中途停止，沿用已保存的范围 | `uv run --locked worldmax resume outputs/JOB` |
| 将试跑扩大到前两镜 | `uv run --locked worldmax resume outputs/JOB --shots-limit 2` |
| 取消试跑上限，补齐全片 | `uv run --locked worldmax resume outputs/JOB --all-shots` |
| 已有片段，只需重新拼接 | `uv run --locked worldmax resume outputs/JOB --from final` |

如果第三镜中断，普通续跑会检查已有产物并继续未完成的部分，无需指定镜头号。若任务只试跑一镜，普通续跑仍以一镜为目标。缩小范围会更新 `final/final.mp4`，其余镜头的缓存仍保留。

**主动重做**　`--from` 会归档指定阶段及其下游结果，可能触发付费生成。即使指定 `final`，缺失的上游文件也会触发检查或补做。只想重做某一镜时用[工作台](workspace.md)预览范围。遇到未确认的视频请求，先按[恢复指南](diagnostics.md)核对。
