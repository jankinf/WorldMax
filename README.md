# WorldMax

**English** · [简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Generate and resume](#generate-and-resume) · [Web workspace](#web-workspace) · [User guide](docs/en/README.md)

WorldMax turns an idea or a screenplay into a multi-shot film. A coding agent stages the action and camera moves in a shared Three.js world. The browser renders a rough animation called a *proxy* to guide motion and framing. A video model combines the proxy with reference images to render each shot, and WorldMax joins the clips into a film.

**Sunflower** · A gardening robot waters a sunflower in a greenhouse and watches it lift its head. The proxy is on the left and the finished film is on the right.

![Side-by-side comparison of the proxy and all three shots of Sunflower](docs/demo/comparison.webp)

[Watch the film](docs/demo/final.mp4) · [View the proxy](docs/demo/proxy.mp4) · [Offline comparison](docs/demo/index.html) (after cloning, open `docs/demo/index.html` in a browser to scrub both videos together)

## Quick start

The default [gateway](docs/gateway.md) setup requires no local GPU or model weights. Install Bash, [uv](https://docs.astral.sh/uv/), Python 3.10+, FFmpeg 6+ with ffprobe, and one [coding CLI](docs/gateway.md#coding-agents). WorldMax defaults to Codex and also supports Claude Code and Copilot.

From the repository root, install the dependencies and create your local settings file.

```bash
uv sync --locked --no-dev
source .venv/bin/activate
python -m playwright install chromium
cp -n .env.example .env
chmod 600 .env
```

Follow the [configuration examples](docs/gateway.md#configuration-examples) to set the gateway URL, API key, and text, image and video model IDs in `.env`. The CLI and workspace share this file. Choose how the coding agent signs in.

- **Gateway API (default)** — Set `WORLDMAX_CODER_MODEL` to a model that supports tools and image input.
- **Local login** — For Codex, run `codex login` to sign in with ChatGPT, then set `WORLDMAX_CODER_AUTH=subscription`. Only coding uses your subscription.

Run `./worldmax doctor` to check local tools and settings. Then choose the command line or the web workspace.

> The coding agent runs tools automatically. Configured services may receive prompts and media. Use trusted inputs in an isolated environment and keep the workspace local. See the [security notes](.github/SECURITY.md).

## Generate and resume

Generate three shots of about five seconds each. Generation may incur charges. Append `--dry-run` to check your settings and arguments without starting a job.

```bash
./worldmax generate "A robot waters a sunflower in a greenhouse" --plots 3 --shots 3 --shot-seconds 5
```

The CLI prints the job directory and saves the film there as `final/final.mp4`. Run `./worldmax generate --help` for more options.

**If any shot is interrupted**, replace `outputs/JOB` below with that directory. For example, if shot 2 stops midway, WorldMax reuses the completed clip from shot 1 and finishes the remaining work.

```bash
./worldmax resume outputs/JOB
```

**Want a short preview first?** Append `--shots-limit N` to the generation command to produce just the first N shots. `resume` keeps that limit unless you change it.

| Goal | Command |
|---|---|
| Set the trial limit to two shots | `./worldmax resume outputs/JOB --shots-limit 2` |
| Clear the limit and finish the film | `./worldmax resume outputs/JOB --all-shots` |

## Web workspace

The workspace requires Node.js (22 recommended) and npm. Run `./worldmax web` to install dependencies and build the frontend automatically on first launch. Open [the local workspace](http://127.0.0.1:4174) to start from an idea, screenplay or JSON file, edit the storyboard and assets, and compare each shot's proxy, reference image and final clip.

After an edit, review the affected shots before rebuilding. The previous film stays playable until the new one passes validation. See [recovery](docs/gateway.md#recovery) if a task stops.

![The English New video dialog with script source, visual style and shot settings](docs/images/workspace-en.png)

## How shots connect

At each cut, the [scheduler](src/worldmax/agents/video_producer/schedule.py) takes five samples in the second before the cut and five in the second after it. It scores how much the visible characters, props and scenery overlap across the cut. Characters and larger objects carry more weight.

```mermaid
flowchart TD
    A[Visible objects across a cut] --> B{Overlap score}
    B -->|≤ 0.20| C[Parallel · independent shot]
    B -->|Between 0.20 and 0.60| D[Anchor · match appearance]
    B -->|≥ 0.60| E[Serial · continue the action]
    D --> F[Wait for the previous clip]
    E --> F
```

In the default video reference mode, both anchor and serial shots receive the previous clip's last frame. The prompt asks the model to match appearance or continue the action, respectively.

## Troubleshooting

[Logs and recovery](docs/en/diagnostics.md) · [Editing and rebuilds](docs/en/workspace.md) · [CLI reference](docs/en/cli.md)

| Symptom | What to check |
|---|---|
| A setting has no effect | Check the root `.env` and the corresponding environment variable. Nonempty environment variables take precedence. |
| Chromium fails to launch | Run `python -m playwright install chromium` in the active environment or set `WORLDMAX_CHROMIUM` to your browser executable. |
| A request fails after `doctor` passes | `doctor` checks local settings and tools only. Verify [gateway endpoints and model access](docs/gateway.md). |
| A video request is unconfirmed | [Check the gateway history](docs/gateway.md#recovery) before retrying to avoid duplicate charges. |

[Local GPU video generation](docs/local-video.md) · [Contributing](.github/CONTRIBUTING.md) · [Apache-2.0 license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
