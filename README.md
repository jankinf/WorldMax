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

> **Before running** — The coding agent writes and reviews scene code. Tools run without interactive approval. The optional Copilot backend uses `--allow-all-tools` for editing and source review. Use an isolated environment and trusted inputs. Prompts, reference images and proxy videos may leave your machine. Read the [security notes](.github/SECURITY.md).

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

Codex is the default. Set `WORLDMAX_CODER_BACKEND=copilot` or `WORLDMAX_CODER_BACKEND=claude` to switch. See [login commands, checks and billing](docs/gateway.md#coding-agents). For a single check, try `./worldmax generate "Test" --coder-backend codex --coder-auth subscription --dry-run`. Command-line selections are temporary, so save them in `.env` to apply them on resume.

See [both configuration examples](docs/gateway.md#configuration-examples). The easiest way to start is the [web workspace](#web-workspace). Open [localhost](http://127.0.0.1:4174) after the server starts. These commands do not start generation.

```bash
./worldmax doctor
./worldmax web
```

### Command line

Use this workflow if you prefer the terminal. `./worldmax --version` prints the project version. Run `./worldmax --help` or add `--help` after any command. Both `doctor` and `--dry-run` check local readiness only.

```bash
# Check the environment without contacting the gateway.
./worldmax generate "A gardener revives a wilting seedling" --plots 3 --shots 3 --shot-seconds 5 --shots-limit 1 --dry-run

# Generating the story, world, assets and first shot may incur charges.
./worldmax generate "A gardener revives a wilting seedling" --plots 3 --shots 3 --shot-seconds 5 --shots-limit 1
```

Use the job directory printed by the pipeline in place of `outputs/JOB`.

| Goal | Command |
|---|---|
| Continue an interrupted trial with the saved limit | `./worldmax resume outputs/JOB` |
| Preview the full run without changing the job | `./worldmax resume outputs/JOB --all-shots --dry-run` |
| Keep completed clips and finish the film | `./worldmax resume outputs/JOB --all-shots` |
| Archive and rebuild from the storyboard | `./worldmax resume outputs/JOB --from storyboard` |

Older commands `./worldmax "IDEA"` and `./worldmax --job DIR` still work. Use `generate` explicitly if your idea is a command name.

The pipeline writes the stage ledger to `job.json`, individual clips under `shots/`, and the assembled film to `final/final.mp4` inside the job directory.

## Web workspace

Run `./worldmax web` and open [localhost](http://127.0.0.1:4174). Use the language selector in the top bar or an open dialog to switch between **English** and **简体中文**. Chinese browser locales start in Simplified Chinese. Other locales start in English. Your browser remembers your choice. Switching keeps the current project, view and unsaved edits in place. It leaves prompts, generated content and logs untouched and never starts a run.

Start with an idea, paste a screenplay, or import structured JSON. You can edit the story, storyboard and assets, then review which stages need rebuilding. The settings panel writes to the local `.env`. Blank key fields preserve stored secrets.

If you upgraded an existing checkout and the selector is missing, run `npm --prefix web ci && npm --prefix web run build` and refresh the page.

![WorldMax’s New video dialog in English, with cinematic realism selected and three 5-second shots](docs/images/workspace-en.png)

## Optional local rendering

MiniMax-H3 Ref2VA runs the video stage locally. Text and images still use the gateway. The default API setup skips the GPU packages. Both modes use the same [uv lockfile](uv.lock).

The `gpu` extra targets Linux x86-64 with Python 3.10–3.13 and CUDA 12.6 PyTorch wheels. Use Python 3.10 to match the two-A800 test. From the repository root, create a separate environment to keep your default `.venv` unchanged.

```bash
UV_PROJECT_ENVIRONMENT=.venv-gpu uv sync --locked --extra gpu --no-dev --python 3.10
```

Download and localize the checkpoint with the [upstream downloader](https://github.com/code-video-model/CodeVideoModel/blob/404e03d67c2977b441622ce94411470bb84984a8/download_h3.py) under the [model license](THIRD_PARTY_NOTICES.md#minimax-h3-model-weights). Set `WORLDMAX_MODEL_ROOT` to the checkpoint directory. The defaults use `cuda:1` for text and `cuda:0` for generation. Set `WORLDMAX_TEXT_DEVICE` and `WORLDMAX_GENERATION_DEVICE` to match the visible devices.

For a full job, install Chromium with `.venv-gpu/bin/python -m playwright install chromium` or set `WORLDMAX_CHROMIUM`. Run `WORLDMAX_PYTHON="$PWD/.venv-gpu/bin/python" ./worldmax doctor --video-backend local` before starting. Use the same prefix and `--video-backend local` when running the job. The checks inspect devices, imports, index and shards. They cannot guarantee enough VRAM or verify file contents.

### Local video validation (issue #2)

The opt-in [GPU integration test](tests/gpu/test_local_video.py) calls `core.video.generate` with the first 121 Sunflower proxy frames and the first frame of the demo film, seed 42 and 5 proxy steps out of 20. It requires the local backend, full proxy conditioning and an audio stream. Each run creates `outputs/h3-*/sunflower.mp4`. Missing gateway settings still cause doctor to exit nonzero. This test only needs its local H3 and FFmpeg checks.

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

See [contributing](.github/CONTRIBUTING.md) for offline checks and [the release checklist](docs/release-checklist.md) for planned work. WorldMax's original code uses [Apache-2.0](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for CodeVideoModel, ViMax, Three.js and model weights.
