# Gateway compatibility · 网关兼容性

[English guide](../README.md) · [中文首页](../README.zh-CN.md#快速开始)

Use a gateway with the following contracts. A chat-compatible endpoint alone cannot run the entire pipeline. Endpoint paths are relative to the API prefix in `WORLDMAX_BASE_URL`. Use a trusted HTTPS endpoint. The Python clients send bearer credentials. The coding CLI uses its own protocol.

仅支持文本对话的网关无法运行整条流水线。下表中的接口相对于配置中的 API 根地址。地址应包含版本路径，不要重复追加具体接口。请使用可信的 HTTPS 网关。

| Stage / 阶段 | Request / 请求 | Expected response / 响应 |
|---|---|---|
| Script and storyboard · 剧本与分镜 | `POST /chat/completions` with messages, non-streaming | `choices[0].message.content` containing model text |
| Coding agent · 编程智能体 | [Codex, Copilot or Claude Code](#coding-agents) | Model with tool use and image input for review |
| Assets · 参考图 | `POST /images/generations` with optional `image` array of data URIs | `data[0].url` or `data[0].b64_json` |
| Upload · 文件上传 | `POST /files` multipart with `file`, `purpose=file-url`, `format=text` | `url` accessible to the video service |
| Video · 视频 | `POST /videos/generations` with `async=true`, model, duration, aspect ratio, prompt and references | `task_id` |
| Poll · 查询任务 | `GET /videos/{task_id}` | `task_status=succeed` with `video_result[0].url`, or `failed` |

These rows describe the default `api` video backend. With `WORLDMAX_VIDEO_BACKEND=h3` the video stage uses SGLang's `/v1/videos` instead, and `/files` and `/videos/generations` are not used; text, image and coding services still need the endpoints above. See [served H3 ref2va](h3-ref2va.md).

以上为默认 `api` 视频后端的接口。设为 `WORLDMAX_VIDEO_BACKEND=h3` 时，视频阶段改走 SGLang 的 `/v1/videos`，不再使用 `/files` 和 `/videos/generations`；文本、图像与编程服务仍需上表接口。见[服务化 H3 ref2va](h3-ref2va.md#配置)。

## Configuration examples

These are **placeholders** for the default API video backend. Replace the address, key and model IDs with values from your provider in your local `.env`. Update existing entries there. Keep credentials out of Git.

以下示例适用于默认的 API 视频后端。请在本地 `.env` 中修改对应行，替换示例地址、密钥和模型 ID，避免重复定义。不要提交真实配置。

### All API · 全部使用网关

```dotenv
WORLDMAX_BASE_URL=https://gateway.example/v1
WORLDMAX_API_KEY=replace-with-your-key
WORLDMAX_TEXT_MODEL=your-chat-model
WORLDMAX_IMAGE_MODEL=your-reference-image-model
WORLDMAX_VIDEO_MODEL=your-reference-video-model
WORLDMAX_CODER_BACKEND=codex
WORLDMAX_CODER_AUTH=api
WORLDMAX_CODER_MODEL=your-responses-model
```

### Codex login · 编程使用本机订阅

Sign in with `codex login` first. Only the coding agent uses your subscription. The other services still require a gateway.

先运行 `codex login` 登录 ChatGPT。编程智能体使用本机登录，其他服务仍需网关。

```dotenv
WORLDMAX_BASE_URL=https://gateway.example/v1
WORLDMAX_API_KEY=replace-with-your-key
WORLDMAX_TEXT_MODEL=your-chat-model
WORLDMAX_IMAGE_MODEL=your-reference-image-model
WORLDMAX_VIDEO_MODEL=your-reference-video-model
WORLDMAX_CODER_BACKEND=codex
WORLDMAX_CODER_AUTH=subscription
```

Run `./worldmax doctor` to check settings and local tools. Exit code 1 means a local check failed. It does not test the example values against a real provider.

运行 `./worldmax doctor` 逐项检查配置与本机工具。退出码 1 表示有本地检查未通过。示例值也可能通过必填检查，请务必替换为服务商提供的真实配置。

## Coding agents

Install one CLI on the PATH used by WorldMax. Select the backend and authentication independently. Both choices apply to scene creation, repairs, code review and visual review.

只需安装一个 CLI，确保启动 WorldMax 的用户能在终端运行它。编写、修复、代码审查和画面审查使用同一后端和认证方式。

| `WORLDMAX_CODER_BACKEND` | Local login · 本机登录 | API protocol · 网关协议 |
|---|---|---|
| `codex` (default · 默认) | [ChatGPT](https://developers.openai.com/codex/noninteractive/) · `codex login` | Streaming Responses · 流式 Responses |
| `copilot` | [GitHub Copilot](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli) · `copilot login` | BYOK, Responses by default · 默认 Responses |
| `claude` | [Claude Code](https://code.claude.com/docs/en/cli-reference) · `claude auth login` | Streaming Anthropic Messages · 流式 Messages |

### Local CLI login · 本机登录

Sign in once through the official CLI under the same OS user as WorldMax. Choose **本机 CLI 登录（订阅）** in the workspace, or add the following to `.env`. Change only the first line to switch tools.

在运行 WorldMax 的同一系统账号下，用上表命令登录所选 CLI。工作台选择「设置 → 编程智能体 → 本机 CLI 登录（订阅）」，也可以在 `.env` 写入以下两行。切换工具只需修改第一行。

```dotenv
WORLDMAX_CODER_BACKEND=codex
WORLDMAX_CODER_AUTH=subscription
```

- Codex and Claude Code use their CLI defaults. Copilot uses `--model auto`. Saved coding gateway credentials and model IDs stay inactive. WorldMax never retries a failed login with its API key. Usage limits, extra charges and model access depend on the account. Script, image and API video calls still use their configured services.
- WorldMax checks for a ChatGPT or Claude account login before generation. Copilot CLI has no equivalent local status command, so its check confirms installation only. Copilot access may fail after earlier stages have incurred charges. Dry runs cannot verify quotas or remote access.
- Use current CLIs. Codex must support `exec --ignore-user-config`. Claude Code must support `auth status --json`. Complete [Claude authentication](https://code.claude.com/docs/en/legal-and-compliance) in the official CLI. Never enter session tokens into WorldMax.

Codex 和 Claude Code 使用 CLI 默认模型，Copilot 使用 `--model auto`。已保存的编程网关配置会保留，登录失败也不会改用网关密钥。可用模型、额度和额外计费由账号方案决定。剧本、图像和 API 视频仍会调用对应的服务。

工作台和自检可确认 ChatGPT 或 Claude 账号的本机登录状态。请使用支持 `exec --ignore-user-config` 的 Codex 和支持 `auth status --json` 的 Claude Code。Copilot 只能预先检查安装，实际调用时才会确认权限，此前的剧本和分镜可能已经产生费用。自检无法验证剩余额度。请在官方 CLI 内完成登录，勿向 WorldMax 提供会话令牌。

### Gateway API · 编程网关

`WORLDMAX_CODER_AUTH=api` is the default. Set `WORLDMAX_CODER_MODEL` to a model with tool use and image input. Use the shared gateway or set **both** `WORLDMAX_CODER_BASE_URL` and `WORLDMAX_CODER_API_KEY` for a separate service. Codex and Claude Code use temporary CLI configurations. Include the API version prefix for Codex. Claude Code appends `/v1/messages`, so WorldMax strips a trailing `/v1`. See [execution permissions](../.github/SECURITY.md).

默认值为 `api`。请将 `WORLDMAX_CODER_MODEL` 设为支持工具调用和图片输入的模型 ID。默认沿用公共网关，使用独立服务时请同时填写编程网关地址和专用密钥。Codex 和 Claude Code 使用临时配置。Codex 地址包含版本前缀，通常为 `/v1`。Claude Code 会追加 `/v1/messages`，因此 WorldMax 会先去掉末尾的 `/v1`。

### Check configuration · 配置自检

```bash
./worldmax generate "Offline check" --dry-run
./worldmax generate "Offline check" --coder-backend codex --coder-auth subscription --dry-run
./worldmax generate "Offline check" --coder-backend claude --coder-auth api --dry-run
```

The flags apply once. Check `coder_backend`, `coder_auth`, `notes` and `problems` in the output. Save both choices in `.env` for future runs and resumes. Nonempty environment variables override the file.

命令行参数仅对本次生效。查看输出中的 `coder_backend`、`coder_auth`、`notes` 和 `problems`。要让续跑沿用设置，请将两项选择写入 `.env`。非空环境变量优先于文件。

## Video settings · 视频设置

- If `WORLDMAX_VIDEO_BASE_URL` differs from the shared API root, set `WORLDMAX_VIDEO_API_KEY` too. Only trailing slashes are ignored. Preflight stops before generation if this key is missing.<br>
  视频地址与公共网关地址不同时，必须设置视频专用密钥，否则自检会在生成前停止。比较地址时只忽略末尾的斜杠。
- `WORLDMAX_VIDEO_REFERENCE=reference` sends the proxy in `video` and appearance images in `images`. The model must accept both simultaneously.<br>
  默认同时提交运动参考视频和外观参考图，模型需要支持这两类输入。
- `WORLDMAX_VIDEO_REFERENCE=keyframes` sends `image` and optionally `image_tail`. It loses proxy motion conditioning and the extra cross-shot frame.<br>
  关键帧模式只传首帧和可用的尾帧，结果标记为 `degraded`。
- Leave `WORLDMAX_VIDEO_RESOLUTION` blank for the gateway default. The pipeline normalizes clips to 960 × 544 at 24 fps.<br>
  视频请求分辨率和最终拼接规格相互独立。选择 5、10、15 秒分别对应 121、242、363 帧。

## Recovery

`--dry-run` checks local prerequisites and settings. A 401 or 403 points to authentication or model permissions. For 404s, check the base prefix. For rejected media, check the accepted durations, image count and reference mode. Resume an interrupted task with `./worldmax resume DIR` and keep its `video.task.json` private.

自检不会发送请求。出现 401 或 403 时核对密钥与模型权限。404 时检查版本路径。媒体被拒收时检查镜头时长、参考图数量及参考模式。中断后保留原任务目录，通过 `./worldmax resume DIR` 续跑。不要分享带有下载地址的任务记录。

### Rebuilding edited shots · 编辑后重建

In the workspace, review the proxy, reference and video rows separately. Changing a shot can affect later shots that used its final frame. A replacement asset can require a new clip while keeping the proxy. Reopen the preview if the project changes before confirmation. Stop an external run in the terminal where you started it.

If the second image fails in keyframe mode, resume the same job. WorldMax keeps the first image. WorldMax records input fingerprints for proxies, references, clips and gateway tasks. If inputs differ, restore the original inputs or explicitly rebuild the affected shots. Check pending gateway tasks before rebuilding.

在工作台中分别查看白模、参考帧和视频的重建范围。修改一镜可能影响使用其末帧的后续镜头。替换资产时，相关镜头通常可保留白模。确认前如果项目有新改动，请重新打开预览。外部任务请在启动它的终端停止。

首尾帧模式下，如果尾帧生成失败，续跑同一任务会保留已完成的首帧。新生成的白模、参考帧、视频和网关任务会记录输入指纹。输入不一致时，请恢复原输入，或核对未决网关任务后主动重建相关镜头。

### Unconfirmed video requests · 核对未确认的任务

If a request may have been accepted but the ID is missing, WorldMax keeps an
`unconfirmed` record in the shot's `video.task.json` and stops automatic submission.
Stop the job and check the gateway history. If you find the matching task, back
up the file. Replace only `"state": "unconfirmed"` with `"task_id": "YOUR_TASK_ID"`.
Keep `inputVersion` and all other fields intact, then resume
with `./worldmax resume DIR`. Only if the provider confirms no task was accepted or the task
failed, move the marker aside before retrying. If unsure, keep it and contact the provider.

如果网关可能已受理请求但未返回任务 ID，程序会在镜头目录的 `video.task.json`
中保留 `unconfirmed` 标记并停止自动提交。停止任务后核对网关记录。找到对应任务时，
备份文件，仅把 `"state": "unconfirmed"` 改为 `"task_id": "实际任务ID"`，保留原有的 `inputVersion` 等字段。使用 `./worldmax resume DIR` 续跑。
只有确认未受理或任务已失败后，才可移走标记并重新提交。无法确认时请保留文件并联系服务商。

## Protocol variants · 兼容格式

The image client accepts a direct object or a `data` object/list containing `url` or `b64_json`. Set `WORLDMAX_IMAGE_OPTIONS=basic` to omit the extended sequential-generation, response-format and watermark fields. Both modes still require the gateway to accept reference images when supplied.

图片接口支持直接返回结果对象，也支持 `data` 对象或数组。若服务拒收扩展字段，可设置 `WORLDMAX_IMAGE_OPTIONS=basic`，参考图的传递格式保持不变。

The video client also accepts `id` on creation and `status=completed` or `succeeded` with a top-level `url` when polling. These are response variants for the same endpoint paths. The offline tests exercise both formats.

视频任务也支持创建时返回 `id`，轮询完成时返回 `status=completed` 或 `succeeded` 与顶层 `url`。这些变体使用相同的请求路径，均有离线测试覆盖。
