# Served H3 ref2va · 服务化 H3 ref2va

[English guide](../README.md) · [中文首页](../README.zh-CN.md) · [本地 H3 推理](local-video.md#本地推理) · [中文说明](#配置)

## Setup

`WORLDMAX_VIDEO_BACKEND=h3` replaces only the video stage with a MiniMax-H3 ref2va service exposing SGLang's `/v1/videos`. Script, storyboard, asset images and the coding agent keep using the configured gateway; the service does not provide those endpoints. No GPU, checkpoint or GPU Python extra is needed on the machine running WorldMax.

Set these in the root `.env`:

```dotenv
WORLDMAX_VIDEO_BACKEND=h3
WORLDMAX_H3_BASE_URL=http://127.0.0.1:30053
WORLDMAX_H3_MODEL=/path/on/the/service/host/MiniMax-H3
WORLDMAX_H3_STEPS=24
WORLDMAX_H3_MEDIA=inline
```

`WORLDMAX_H3_MODEL` is the model path as seen by the *service*, not by WorldMax. `WORLDMAX_H3_BASE_URL` must include the scheme; a local tunnel to a remote GPU node works, since the connection is only WorldMax → service. `WORLDMAX_H3_MEDIA=path` sends absolute file paths instead of inline bytes and requires WorldMax and the service to share a filesystem.

Check local settings with `./worldmax doctor --video-backend h3`, then run `./worldmax generate "IDEA" --video-backend h3` or choose `h3` in the workspace's video backend field. Doctor checks local tools and settings; it does not verify that the service is reachable.

## Contract

Each shot consists of one to three 121-frame windows. Every window is one `/v1/videos` task:

- `POST /v1/videos` with `task=ref2va`, `model`, `prompt`, `seed`, `num_inference_steps`, `quality=lossless` and `target` (`short_edge=768`, `aspect_ratio=16:9`, `duration_seconds=CLIP_SECONDS`).
- `conditions` is ordered: the boundary frame first, then the shot's own first frame when a cut anchor exists, then appearance contact sheets, then one `video` condition carrying that window's slice of the proxy. This order matches the picture numbering in the prompt.
- `GET /v1/videos/{id}` is polled for `status=completed` / `failed` / `cancelled`; `GET /v1/videos/{id}/content` returns the mp4.

With `inline`, each condition's `uri` is a `data:image/...;base64,...` or `data:video/mp4;base64,...` URI. The H3 service localizes those URIs before encoding, so no upload endpoint, shared filesystem or reverse connection is needed. With `path`, `uri` is an absolute path on the service host.

H3 aligns output to a 17n+5 frame boundary (124 frames for a 121-frame window). WorldMax cuts the excess and normalizes each window to 960×544, 24 fps, H.264/yuv420p with AAC, then joins the windows. A later window starts from the real last frame of the previous one and receives only its own slice of beats and dialogue.

## Recovery

Every window has its own `clip_N.task.json` inside `video.h3windows/` next to the shot's `video.mp4`. The task id is written before polling; a crash, timeout or unconfirmed submission resumes that task instead of paying for another. A changed input or an unconfirmed submission stops with an actionable error. Only a provider-reported failure deletes the task file and allows a new task. Finished windows stay on disk after a failure, so a retry submits only the missing ones. Switching video backends changes the cached clip's input version, so a gateway clip is not silently kept.

## Limitations

The service has no API key setting of its own; keep `WORLDMAX_H3_BASE_URL` on a trusted network or local tunnel. Large inline condition sets make a large JSON request body; use `path` when the service and WorldMax share a host. The backend does not change the render contract (960×544, 24 fps) or the gateway requirements for text and image models. `doctor` does not probe the service, so check `/health` and `/v1/videos` on the service host before a long run.

## 配置

`WORLDMAX_VIDEO_BACKEND=h3` 只替换视频阶段，改为调用提供 SGLang `/v1/videos` 的 MiniMax-H3 ref2va 服务。剧本、分镜、资产图像和编程智能体仍走已配置的网关，服务不提供这些接口。运行 WorldMax 的机器不需要 GPU、模型权重或 GPU 版依赖。

在根目录 `.env` 中填写上面「Setup」段的配置。`WORLDMAX_H3_MODEL` 填服务所在机器上的模型路径，不是本机的；`WORLDMAX_H3_BASE_URL` 必须带 `http://` 或 `https://`。连到远端 GPU 节点的本地隧道可用，链路只需 WorldMax → 服务单向可达。`WORLDMAX_H3_MEDIA=path` 改为传绝对路径，要求两端共享文件系统。

用 `./worldmax doctor --video-backend h3` 检查本机设置，再用 `./worldmax generate "创意" --video-backend h3` 或在工作台把视频后端选为 `h3`。自检不验证服务是否可达。

## 接口契约

一个镜头由一到三个 121 帧窗口组成，每个窗口提交一个 `/v1/videos` 任务：`POST /v1/videos` 带 `task=ref2va`、`model`、`prompt`、`seed`、`num_inference_steps`、`quality=lossless` 和 `target`（`short_edge=768`、`aspect_ratio=16:9`、`duration_seconds=CLIP_SECONDS`）；`GET /v1/videos/{id}` 轮询到 `completed`/`failed`/`cancelled`；`GET /v1/videos/{id}/content` 取回 mp4。

`conditions` 按提示词里 Picture 的编号排序：起帧、切镜锚点存在时的本镜首帧参考、外观拼图，最后是承载该窗口 proxy 片段的 `video` 条件。`inline` 模式下每项的 `uri` 是 `data:` base64 URI，由服务端在编码前落地，不需要上传接口、共享盘或反向连接；`path` 模式下是服务所在机器上的绝对路径。

H3 输出按 17n+5 帧对齐（121 帧窗口产出 124 帧）。WorldMax 裁掉多余帧，把每个窗口归一到 960×544、24 fps、H.264/yuv420p 带 AAC，再拼接成镜头。后一个窗口从前一个窗口的真实末帧接续，只拿到属于该窗口的情节与对白。

## 任务恢复

每个窗口在 `video.h3windows/` 里有独立的 `clip_N.task.json`，任务 id 在轮询前就写盘；崩溃、超时或结果未确认时续跑同一个任务，不重复计费。输入变化或未确认的提交会直接报错停下。只有服务端明确报告失败才删除任务文件并允许新任务。失败后已完成的窗口留在磁盘上，重试只补没做完的窗口。切换视频后端会改变缓存片段的输入版本，不会误用网关产出的片段。

## 限制

服务本身没有 API key 配置，`WORLDMAX_H3_BASE_URL` 应放在可信网络或本地隧道里。内联条件较多时请求体较大，同机部署改用 `path`。该后端不改变成片规格（960×544、24 fps），也不取消文本与图像模型的网关要求。`doctor` 不探测服务，长任务开始前先在服务所在机器确认 `/health` 与 `/v1/videos`。
