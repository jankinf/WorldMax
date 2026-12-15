# Gateway compatibility · 网关兼容性

[English guide](../README.md) · [中文配置](../README.zh-CN.md#配置-env)

Use a gateway with the following contracts. A chat-compatible endpoint alone cannot run the entire pipeline. Endpoint paths are relative to the API prefix in `WORLDMAX_BASE_URL`. Use a trusted HTTPS endpoint. The clients send bearer credentials.

仅支持文本对话的网关无法运行整条流水线。下表中的接口相对于配置中的 API 根地址。地址应包含版本路径，不要重复追加具体接口。请使用可信的 HTTPS 网关。

| Stage / 阶段 | Request / 请求 | Expected response / 响应 |
|---|---|---|
| Script and storyboard · 剧本与分镜 | `POST /chat/completions` with messages, non-streaming | `choices[0].message.content` containing model text |
| Coding agent · 编程智能体 | Copilot CLI BYOK, OpenAI provider, `responses` wire protocol by default | Model with tool use and image input for review |
| Assets · 参考图 | `POST /images/generations` with optional `image` array of data URIs | `data[0].url` or `data[0].b64_json` |
| Upload · 文件上传 | `POST /files` multipart with `file`, `purpose=file-url`, `format=text` | `url` accessible to the video service |
| Video · 视频 | `POST /videos/generations` with `async=true`, model, duration, aspect ratio, prompt and references | `task_id` |
| Poll · 查询任务 | `GET /videos/{task_id}` | `task_status=succeed` with `video_result[0].url`, or `failed` |

## Video settings · 视频设置

- `WORLDMAX_VIDEO_BASE_URL` and `WORLDMAX_VIDEO_API_KEY` override the common gateway independently. If the video host is different, configure its own key to avoid forwarding the shared key.<br>
  视频地址和密钥独立覆盖公共配置。更换视频服务商时同时设置专用密钥，避免将公共密钥发到另一个服务。
- `WORLDMAX_VIDEO_REFERENCE=reference` sends the proxy in `video` and appearance images in `images`. The model must accept both simultaneously.<br>
  默认同时提交运动参考视频和外观参考图，模型需要支持这两类输入。
- `WORLDMAX_VIDEO_REFERENCE=keyframes` sends `image` and optionally `image_tail`. It loses proxy motion conditioning and the extra cross-shot frame.<br>
  关键帧模式只传首帧和可用的尾帧，结果标记为 `degraded`。
- Leave `WORLDMAX_VIDEO_RESOLUTION` blank for the gateway default. The pipeline normalizes clips to 960 × 544 at 24 fps.<br>
  视频请求分辨率和最终拼接规格相互独立。选择 5、10、15 秒分别对应 121、242、363 帧。

## Recovery · 失败恢复

`--dry-run` checks local prerequisites and settings. A 401 or 403 points to authentication or model permissions. For 404s, check the base prefix. For rejected media, check the accepted durations, image count and reference mode. Resume an interrupted task with `--job` and keep its `video.task.json` private.

自检不会发送请求。出现 401 或 403 时核对密钥与模型权限。404 时检查版本路径。媒体被拒收时检查镜头时长、参考图数量及参考模式。中断后保留原任务目录，通过 `--job` 续跑。不要分享带有下载地址的任务记录。

## Protocol variants · 兼容格式

The image client accepts a direct object or a `data` object/list containing `url` or `b64_json`. Set `WORLDMAX_IMAGE_OPTIONS=basic` to omit the extended sequential-generation, response-format and watermark fields. Both modes still require the gateway to accept reference images when supplied.

图片接口支持直接返回结果对象，也支持 `data` 对象或数组。若服务拒收扩展字段，可设置 `WORLDMAX_IMAGE_OPTIONS=basic`，参考图的传递格式保持不变。

The video client also accepts `id` on creation and `status=completed` or `succeeded` with a top-level `url` when polling. These are response variants for the same endpoint paths. The offline tests exercise both formats.

视频任务也支持创建时返回 `id`，轮询完成时返回 `status=completed` 或 `succeeded` 与顶层 `url`。这些变体使用相同的请求路径，均有离线测试覆盖。

## Unconfirmed video requests · 核对未确认的任务

If a request may have been accepted but the ID is missing, WorldMax keeps an
`unconfirmed` record in the shot's `video.task.json` and stops automatic submission.
Stop the job and check the gateway history. If you find the matching task, back
up the file and replace the marker with `{"task_id":"YOUR_TASK_ID"}`, then resume
with `--job`. Only if the provider confirms no task was accepted or the task
failed, move the marker aside before retrying. If unsure, keep it and contact the provider.

如果网关可能已受理请求但未返回任务 ID，程序会在镜头目录的 `video.task.json`
中保留 `unconfirmed` 标记并停止自动提交。停止任务后核对网关记录。找到对应任务时，
备份文件，再将内容改为 `{"task_id":"实际任务ID"}`，使用 `--job` 续跑。
只有确认未受理或任务已失败后，才可移走标记并重新提交。无法确认时请保留文件并联系服务商。
