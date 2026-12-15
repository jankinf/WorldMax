# WorldMax

**English** · [简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Gateway requirements](docs/gateway.md) · [Troubleshooting](#troubleshooting)

WorldMax turns a story into a multi-shot film set in a shared Three.js world. A coding agent stages each shot in that world. A browser renders a rough animation called a *proxy* to guide motion and framing. Reference images guide appearance, and a video model renders the clips.

**Sunflower** · An orange gardening robot crosses a greenhouse bench, waters a sunflower and watches it lift its head. The Three.js proxy is on the left and the generated clip is on the right.

![Three-shot comparison of the proxy and generated film](docs/demo/comparison.webp)

[Final film](docs/demo/final.mp4) · [Proxy](docs/demo/proxy.mp4) · [Offline comparison player](docs/demo/index.html)

After cloning, open `docs/demo/index.html` in an H.264 browser to scrub both videos together. No keys or installation required. The clips are silent. Watch the flower at the cuts. Its angle changes abruptly between shots.

**Preview status** · This three-shot run used Codex with a local ChatGPT login and gateway models for text, images and video. It resumed after a process interruption, with no manual edits to generated files. A separate local Ref2VA test passed on two A800 GPUs.

## How shots connect

The [scheduler](agents/video_producer/schedule.py) samples the last second of one shot and the first second of the next, five times each. It compares visible entities using a weighted intersection over union. A character carries more weight than a background location, and larger subjects carry more weight than smaller ones.

```mermaid
flowchart TD
    A[Visible entities across a cut] --> B{Overlap score}
    B -->|≤ 0.20| C[Parallel · independent shot]
    B -->|Between 0.20 and 0.60| D[Anchor · match appearance]
    B -->|≥ 0.60| E[Serial · continue the action]
    D --> F[Wait for the previous clip]
    E --> F
```

In API reference mode, both ordered cuts attach the previous clip's last frame. The prompt tells the model whether to match appearance or continue the action. If measurements fail, WorldMax waits for the previous clip and uses the weaker appearance instruction. Keyframe mode omits this extra attachment. Independent shots can render concurrently on the API backend.

## Quick start

Use a Bash shell with [uv](https://docs.astral.sh/uv/), Python 3.10+, FFmpeg 6+ with ffprobe, one [coding CLI](docs/gateway.md#coding-agents) (Codex, Copilot or Claude Code), and a [compatible gateway](docs/gateway.md). Node.js and npm are needed for the web workspace. API mode needs no local model weights.

> **Before running** — The coding agent writes and reviews scene code. Tools run without interactive approval. The optional Copilot backend uses `--allow-all-tools` for editing and source review. Use an isolated environment and trusted inputs. Prompts, reference images and proxy videos may leave your machine. Read the [security notes](SECURITY.md).

```bash
uv sync --locked --no-dev
source .venv/bin/activate
python -m playwright install chromium
cp -n .env.example .env
chmod 600 .env
```

**Upgrading from YAML?** Replace the last two commands with `python -m core.settings_io migrate`. This reads the old local YAML once, preserves it and refuses to overwrite an existing `.env`.

Fill the first five entries from [the template](.env.example) in your local `.env` for the default video pipeline. Set the gateway URL including the version prefix, key, and text, image and video model IDs. The CLI and web workspace share this file. Nonempty process variables take precedence.

Choose how the **coding agent** signs in, either in the workspace settings or in `.env`.

- **Gateway API (default)** — set `WORLDMAX_CODER_MODEL` to a model supporting tools and image input.
- **Local CLI login** — run `codex login` once with ChatGPT, then set `WORLDMAX_CODER_AUTH=subscription`. No coding key or model ID is needed. WorldMax will not switch to the coding API if login fails.

Codex is the default. Set `WORLDMAX_CODER_BACKEND=copilot` or `WORLDMAX_CODER_BACKEND=claude` to switch. See [login commands, checks and billing](docs/gateway.md#coding-agents). For a single check, try `./worldmax "Test" --coder-backend codex --coder-auth subscription --dry-run`. Command-line selections are temporary, so save them in `.env` to apply them on resume.

See [both configuration examples](docs/gateway.md#configuration-examples). Run `./worldmax doctor` for a local checklist. Use `--dry-run` to inspect a particular job. Neither checks remote access or starts generation.

```bash
./worldmax doctor

# Check the environment without contacting the gateway.
./worldmax "A gardener revives a wilting seedling" --plots 3 --shots 3 --shot-seconds 5 --shots-limit 1 --dry-run

# Start the first shot. The upstream story, world and asset stages also run.
./worldmax "A gardener revives a wilting seedling" --plots 3 --shots 3 --shot-seconds 5 --shots-limit 1
```

Use the job directory printed by the pipeline in place of `outputs/JOB`.

| Goal | Command |
|---|---|
| Continue an interrupted trial with the saved limit | `./worldmax --job outputs/JOB` |
| Preview the full run without changing the job | `./worldmax --job outputs/JOB --all-shots --dry-run` |
| Keep completed clips and finish the film | `./worldmax --job outputs/JOB --all-shots` |
| Archive and rebuild from the storyboard | `./worldmax --job outputs/JOB --from storyboard` |

The pipeline writes the stage ledger to `job.json`, individual clips under `shots/`, and the assembled film to `final/final.mp4` inside the job directory.

## Web workspace

Run `./worldmax web` and open [localhost](http://127.0.0.1:4174). Use the language selector in the top bar or an open dialog to switch between **English** and **简体中文**. Chinese browser locales start in Simplified Chinese. Other locales start in English. Your browser remembers your choice. Switching keeps the current project, view and unsaved edits in place. It leaves prompts, generated content and logs untouched and never starts a run.

Start with an idea, paste a screenplay, or import structured JSON. You can edit the story, storyboard and assets, then review which stages need rebuilding. The settings panel writes to the local `.env`. Blank key fields preserve stored secrets.

If you upgraded an existing checkout and the selector is missing, run `npm --prefix web ci && npm --prefix web run build` and refresh the page.

![WorldMax project form with story input, visual styles and shot controls](docs/images/workspace.png)

## Optional local rendering

Local MiniMax-H3 Ref2VA replaces video inference only. Script and image generation still need a gateway. Coding uses the authentication mode selected above. In a separate activated GPU environment, install CUDA PyTorch per the [upstream instructions](https://github.com/code-video-model/CodeVideoModel/tree/404e03d67c2977b441622ce94411470bb84984a8#installation).

```bash
uv pip install --python "$VIRTUAL_ENV/bin/python" -r pyproject.toml -r requirements-local.txt
python -m playwright install chromium
```

Download the checkpoint with the upstream downloader under its [model license](THIRD_PARTY_NOTICES.md#minimax-h3-model-weights). Set `WORLDMAX_MODEL_ROOT`, `WORLDMAX_TEXT_DEVICE` and `WORLDMAX_GENERATION_DEVICE` for your machine. Use `--video-backend local` to opt in. The GPU stack is separate from the API lockfile.

The defaults use `cuda:1` for text and `cuda:0` for generation. On a single visible GPU, set both to `cuda:0` if it has enough memory. Run `./worldmax "Check" --video-backend local --dry-run` before starting a job. It checks visible CUDA devices, H3 imports, the local index and weight shards. It cannot guarantee enough VRAM or validate file contents. For full hashes run the [upstream verifier](https://github.com/code-video-model/CodeVideoModel/blob/404e03d67c2977b441622ce94411470bb84984a8/download_h3.py) with `--verify-only --output /absolute/path/to/checkpoint`.

### Local video validation (issue #2)

The [test](scripts/validate_local.py) calls `core.video.generate` with the first 121 Sunflower proxy frames and the first frame of the demo film, seed 42 and 5 proxy steps out of 20. Each run creates `outputs/h3-*/sunflower.mp4`. Missing gateway settings still cause doctor to exit nonzero. This test only needs its local H3 and FFmpeg checks.

The run took 576.6 s including load and cleanup. Peak device usage sampled every 500 ms was 76.73 GiB for generation and 75.38 GiB for text. Peak process RSS reached 136.97 GiB during cleanup. Single-card and RTX 3090 operation remain untested. The upstream hashes matched. All 121 frames decoded at 960 × 544, 24 fps (5.042 s), H.264 with 48 kHz stereo AAC. A process-tree trace of connect calls recorded no IPv4 or IPv6 connections.

Use the localized checkpoint above and replace the upstream verifier path. Install the [GPU lockfile](requirements-local.lock) in a fresh environment. It records the video test’s `filelock==4.1.0`, while the default project requires `filelock<4`. Keep the default API environment separate.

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

## Troubleshooting

| Symptom | What to check |
|---|---|
| Missing settings | Edit the root `.env`. Check exported variables if a saved change has no effect. |
| Browser launch failed | Install Chromium in the active environment or set `WORLDMAX_CHROMIUM` to a local Chrome or Chromium executable. |
| Missing tools | Run the selected CLI with `--version`, plus `ffmpeg -version` and `ffprobe -version` in the same shell. |
| Preflight passes but a remote call fails | Verify [model access and gateway endpoints](docs/gateway.md). Preflight makes no remote calls. |
| A resumed job still renders one shot | Use `--all-shots` to clear the saved trial limit. |
| Unconfirmed video request | Check [gateway history and recovery](docs/gateway.md#recovery) before retrying. |
| Invalid cached clip | Restore a valid clip from backup or explicitly rebuild the affected shot. Rebuilding can incur charges. |
| Job is busy | Check the running CLI or workspace before retrying. Do not remove an active lock. |

## Development and licensing

See [contributing](CONTRIBUTING.md) for offline checks and [the release checklist](docs/release-checklist.md) for planned work. WorldMax's original code uses [Apache-2.0](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for CodeVideoModel, ViMax, Three.js and model weights.
