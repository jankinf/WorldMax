# 运行日志与故障恢复

[使用指南](README.md) · [English](../en/diagnostics.md)

先找到这次任务的目录，再判断是否可以续跑。**视频请求未确认时，先查网关记录。** 重建可能产生新费用。

| 位置 | 适合回答的问题 |
|---|---|
| `job.json` | 当前状态、已保存的参数和待重建项是什么？ |
| `run.log` | 整个任务最近输出了什么？可在工作台查看或用 `tail -f` 跟踪 |
| `logs/*.jsonl` | 哪次执行、哪个阶段、哪一镜失败？是否复用了任务？ |
| `world/logs/`、`shots/shot_000/logs/` | 编程或审查会话返回了什么？ |
| `shots/shot_000/video.task.json` | 是否有未处理完的视频任务？文件可能含私密下载链接 |
| `archive/` | 重建时哪些产物被移走或备份？ |

## 定位一次失败

将 `outputs/JOB` 换成任务目录。在仓库根目录运行下列命令，按时间读取最近三次操作的关键事件。一次编辑也可能产生独立记录。

```bash
python3 - outputs/JOB <<'PY'
import json, pathlib, sys
for path in sorted((pathlib.Path(sys.argv[1]) / "logs").glob("*.jsonl"))[-3:]:
    print(path.name)
    for line in path.read_text().splitlines():
        row = json.loads(line)
        if row["event"].startswith(("run.", "stage.", "task.")) or "error" in row:
            print(row["time"], row["event"], row.get("stage", "-"),
                  row.get("shot", "-"), row.get("error", "-"), row.get("frames", [])[-1:])
PY
```

时间使用 UTC。每个文件一个 `run_id`，每行一个事件。镜头索引从 0 开始，`shot=1` 对应界面第二镜和 `shot_001`。从第一条失败记录往后看，最末尾的 `run.failed` 可能只是上层汇总。强制结束进程可能没有结束记录。新建任务的预检失败时还没有任务目录，请查看终端或工作台提示。

| 观察到的事件或现象 | 下一步 |
|---|---|
| `preflight.failed` | 用相同后端运行 `worldmax doctor`，修正配置后再续跑 |
| `text.invalid` | 模型返回内容未通过校验，查看随后是否有修复请求以及阶段是否完成 |
| `proxy.reused`、`reference.reused`、`clip.reused` | 相应产物来自缓存 |
| `task.created` 后出现 `task.resumed` 或 `task.download_resumed` | 后续操作在继续查询或下载已提交的任务 |
| `task.unconfirmed` 或提交后没有任务 ID | 停止操作，按[网关恢复步骤](../gateway.md#recovery)核对，保留输入指纹 |
| 输入变化、片段损坏 | 备份任务，核对未决请求，再恢复原输入或在[工作台](workspace.md)查看重建范围 |

**交给 Agent 排查**　先让它只读目标任务的事件文件，给出失败阶段、镜头、错误类型和最后一个代码位置。需要时再在本机核对 `run.log` 和会话文件。日志留在任务目录，不自动上传。对外报告前只摘录必要字段，人工检查并去除敏感信息。请勿上传整个任务、密钥、提示词、会话记录或带签名的链接。
