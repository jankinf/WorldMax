# Local video generation · 本地视频生成

[English guide](../README.md) · [中文首页](../README.zh-CN.md) · [中文说明](#本地推理)

## Setup

MiniMax-H3 Ref2VA runs the video stage locally. Text and images still use the gateway. The default API setup skips the GPU packages. Both modes use the same [uv lockfile](../uv.lock).

The `gpu` extra targets Linux x86-64 with Python 3.10–3.13 and CUDA 12.6 PyTorch wheels. Use Python 3.10 to match the two-A800 test. From the repository root, create a separate environment to keep your default `.venv` unchanged.

```bash
UV_PROJECT_ENVIRONMENT=.venv-gpu uv sync --locked --extra gpu --no-dev --python 3.10
```

Download and localize the checkpoint with the [upstream downloader](https://github.com/code-video-model/CodeVideoModel/blob/404e03d67c2977b441622ce94411470bb84984a8/download_h3.py) under the [model license](../THIRD_PARTY_NOTICES.md#minimax-h3-model-weights). Set `WORLDMAX_MODEL_ROOT` to the checkpoint directory. The defaults use `cuda:1` for text and `cuda:0` for generation. Set `WORLDMAX_TEXT_DEVICE` and `WORLDMAX_GENERATION_DEVICE` to match the visible devices.

For a full job, install Chromium with `.venv-gpu/bin/python -m playwright install chromium` or set `WORLDMAX_CHROMIUM`. Run `WORLDMAX_PYTHON="$PWD/.venv-gpu/bin/python" ./worldmax doctor --video-backend local` before starting. Use the same prefix and `--video-backend local` when running the job. The checks inspect devices, imports, index and shards. They cannot guarantee enough VRAM or verify file contents.

### GPU integration test

The opt-in [GPU integration test](../tests/gpu/test_local_video.py) calls `worldmax.backends.video.generate` with the first 121 Sunflower proxy frames and the first frame of the demo film, seed 42 and 5 proxy steps out of 20. It requires the local backend, full proxy conditioning and an audio stream. Each run creates `outputs/h3-*/sunflower.mp4`. Missing gateway settings still cause doctor to exit nonzero. This test only needs its local H3 and FFmpeg checks.

The run took 576.6 s including load and cleanup. Peak device usage sampled every 500 ms was 76.73 GiB for generation and 75.38 GiB for text. Peak process RSS reached 136.97 GiB during cleanup. Single-card and RTX 3090 operation remain untested. The upstream hashes matched. All 121 frames decoded at 960 × 544, 24 fps (5.042 s), H.264 with 48 kHz stereo AAC. A process-tree trace of connect calls recorded no IPv4 or IPv6 connections.

The original [A800 environment snapshot](https://github.com/jankinf/WorldMax/blob/1096f78c857f330ab29cbca56e48f0e85bedffd6/requirements-local.lock) used filelock 4.1.0. The shared lock uses 3.x and has not been retested on those GPUs. Replace the verifier path below with the one in your upstream checkout. The subshell keeps these settings local to the test.

Linux x86-64 · 2 × NVIDIA A800-SXM4-80GB · NVIDIA 610.57.04 · Python 3.10.12 · PyTorch 2.7.1+cu126 · Diffusers 0.40.0.dev0 (90b4e34) · FFmpeg 6.0 · MiniMax-H3 `42ed227ee7df40d41602854ae760620d6eb651fe`

```bash
(
  export CUDA_VISIBLE_DEVICES=0,1 WORLDMAX_TEXT_DEVICE=cuda:1 WORLDMAX_GENERATION_DEVICE=cuda:0
  export WORLDMAX_MODEL_ROOT="$PWD/models/MiniMax-H3-ref2va"
  export WORLDMAX_PYTHON="$PWD/.venv-gpu/bin/python"
  "$WORLDMAX_PYTHON" /path/to/CodeVideoModel/download_h3.py --verify-only --output "$WORLDMAX_MODEL_ROOT" || exit 1
  WORLDMAX_TEST_GPU=1 "$WORLDMAX_PYTHON" -m unittest discover -s tests/gpu -v
)
```

## 本地推理

本地 MiniMax-H3 Ref2VA 只负责视频生成，剧本和图像仍使用网关。默认 API 安装会跳过 GPU 依赖。两种模式共用 [uv 锁文件](../uv.lock)。

`gpu` 可选依赖适用于 Linux x86-64、Python 3.10–3.13，使用 CUDA 12.6 版 PyTorch。建议采用双 A800 验收时使用的 Python 3.10。在仓库根目录执行以下命令，单独创建 GPU 环境，保留原有的 `.venv`。

```bash
UV_PROJECT_ENVIRONMENT=.venv-gpu uv sync --locked --extra gpu --no-dev --python 3.10
```

按[模型许可](../THIRD_PARTY_NOTICES.md#minimax-h3-model-weights)使用[上游下载脚本](https://github.com/code-video-model/CodeVideoModel/blob/404e03d67c2977b441622ce94411470bb84984a8/download_h3.py)下载并本地化权重，将 `WORLDMAX_MODEL_ROOT` 指向权重目录。文本编码和视频生成默认分别使用 `cuda:1` 和 `cuda:0`，可按实际可见设备设置 `WORLDMAX_TEXT_DEVICE` 和 `WORLDMAX_GENERATION_DEVICE`。

如需运行完整任务，先用 `.venv-gpu/bin/python -m playwright install chromium` 安装 Chromium 或设置 `WORLDMAX_CHROMIUM`，再运行 `WORLDMAX_PYTHON="$PWD/.venv-gpu/bin/python" ./worldmax doctor --video-backend local`。正式运行时沿用同样的命令前缀和 `--video-backend local` 参数。自检会检查设备、依赖、索引和权重分片，无法保证显存足够，也不校验文件内容。

### GPU 集成测试

[GPU 集成测试](../tests/gpu/test_local_video.py) 取《向日葵》白模视频前 121 帧和示例成片首帧，调用 `worldmax.backends.video.generate`。种子为 42，20 步去噪中的前 5 步使用白模视频。默认跳过，显式启用后会验证使用本地后端、未降级且成片包含音轨。每次输出到新的 `outputs/h3-*/sunflower.mp4`。缺少网关配置时 doctor 仍会返回非零退出码，本测试只需本地 H3 与 FFmpeg 检查通过。

含加载与释放模型共耗时 576.6 秒。每 500 毫秒采样一次，生成卡和文本卡显存峰值分别为 76.73 GiB 和 75.38 GiB。进程常驻内存在释放模型时达到峰值 136.97 GiB。单卡及 RTX 3090 尚未验证。上游哈希校验通过。输出完整解码通过，视频为 H.264、960 × 544、24 fps、121 帧（5.042 秒），音频为 48 kHz 双声道 AAC。跟踪推理进程及子进程的 connect 调用，未发现 IPv4 或 IPv6 连接。

原始 [A800 验收环境](https://github.com/jankinf/WorldMax/blob/1096f78c857f330ab29cbca56e48f0e85bedffd6/requirements-local.lock)使用 filelock 4.1.0。共用锁文件采用 3.x，尚未在双 A800 上复测。请将下方校验脚本路径替换为上游仓库中的实际路径。括号内的环境变量仅在本次验收时生效。

Linux x86-64 · 2 × NVIDIA A800-SXM4-80GB · NVIDIA 610.57.04 · Python 3.10.12 · PyTorch 2.7.1+cu126 · Diffusers 0.40.0.dev0 (90b4e34) · FFmpeg 6.0 · MiniMax-H3 `42ed227ee7df40d41602854ae760620d6eb651fe`

```bash
(
  export CUDA_VISIBLE_DEVICES=0,1 WORLDMAX_TEXT_DEVICE=cuda:1 WORLDMAX_GENERATION_DEVICE=cuda:0
  export WORLDMAX_MODEL_ROOT="$PWD/models/MiniMax-H3-ref2va"
  export WORLDMAX_PYTHON="$PWD/.venv-gpu/bin/python"
  "$WORLDMAX_PYTHON" /path/to/CodeVideoModel/download_h3.py --verify-only --output "$WORLDMAX_MODEL_ROOT" || exit 1
  WORLDMAX_TEST_GPU=1 "$WORLDMAX_PYTHON" -m unittest discover -s tests/gpu -v
)
```
