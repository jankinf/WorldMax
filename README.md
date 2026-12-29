# WorldMax

**WorldMax turns an idea or screenplay into a multi-shot film.** When AI generates each shot separately, a character’s outfit or a prop’s position can change between cuts. WorldMax uses one shared 3D world to help keep these details consistent.

- **Plan the shots.** Generate a screenplay from an idea or import your own, then edit the storyboard.
- **Stage the action.** A coding agent builds the scene in Three.js and plans the movement of subjects and cameras.
- **Preview motion and framing.** Check a rough animation (*proxy*) in the browser before generating video.
- **Generate the film.** A video model uses the proxy and reference images for each shot. WorldMax joins the clips into one MP4.
- **Revise or resume.** Rebuild the shots affected by an edit, or resume an interrupted job using completed clips.

**English** · [简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Generate and resume](#generate-and-resume) · [Web workspace](#web-workspace) · [User guide](docs/en/README.md) · [Paper](https://arxiv.org/abs/2612.25832)

**Midnight Train** · A miniature red tram leaves a snowy forest, crosses a stone viaduct and pulls into a lantern-lit station. The proxy is on the left and the finished film is on the right.

![Side-by-side comparison of the proxy and all three shots of Midnight Train](docs/demo/comparison.webp)

[Watch the film](docs/demo/final.mp4) · [View the proxy](docs/demo/proxy.mp4) · [Offline comparison](docs/demo/index.html) (after cloning, open `docs/demo/index.html` in a browser to scrub both videos together)

### More demo films

| Relive · 60.5 s | Linear Equations in Two Unknowns · 50.4 s |
|---|---|
| [![Relive](docs/demo/relive-final.webp)](docs/demo/relive.mp4) | [![Linear Equations in Two Unknowns](docs/demo/linear-equations-final.webp)](docs/demo/linear-equations.mp4) |

[Explore the prompts, models and settings](docs/examples/en.md)

## Quick start

The default [gateway](docs/gateway.md) setup requires no local GPU or model weights. Install Bash, [uv](https://docs.astral.sh/uv/), Python 3.10+, FFmpeg 6+ with ffprobe, and one [coding CLI](docs/gateway.md#coding-agents). WorldMax defaults to Codex and also supports Claude Code and Copilot.

If you haven't cloned the repository yet, run:

```bash
git clone https://github.com/jankinf/WorldMax.git
cd WorldMax
```

From the repository root, install the dependencies and create your local settings file.

The commands below use Bash syntax. On Windows, run them in Git Bash or WSL.

```bash
uv sync --locked --no-dev
./worldmax setup
```

Follow the [configuration examples](docs/gateway.md#configuration-examples) to set the gateway URL, API key, and text, image and video model IDs in `.env`. The CLI and workspace share this file. Choose how the coding agent signs in.

- **Gateway API (default)** — Set `WORLDMAX_CODER_MODEL` to a model that supports tools and image input.
- **Local login** — For Codex, run `codex login` to sign in with ChatGPT, then set `WORLDMAX_CODER_AUTH=subscription`. Only coding uses your subscription.

Run `./worldmax doctor` to check local tools and settings. Then choose the command line or the web workspace.

> The coding agent runs tools automatically. Configured services may receive prompts and media. Use trusted inputs in an isolated environment and keep the workspace local. See the [security notes](.github/SECURITY.md).

## Generate and resume

Generate three shots of about five seconds each. Generation may incur charges. Append `--dry-run` to check your settings and arguments without starting a job.

```bash
./worldmax generate "A miniature red tram crosses a snowy viaduct and pulls into a warmly lit station" --plots 3 --shots 3 --shot-seconds 5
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

For a source checkout, install Node.js 22 and npm. The first launch builds the UI automatically. Restart after updating frontend sources. CLI-only use and release bundles with `web/dist` need neither tool.

Run `./worldmax web`. Open [the local workspace](http://127.0.0.1:4174) to start from an idea, screenplay or JSON file, edit the storyboard and assets, and compare each shot's proxy, reference image and final clip.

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
| Chromium fails to launch | Run `./worldmax setup` or set `WORLDMAX_CHROMIUM` to your browser executable. |
| A request fails after `doctor` passes | `doctor` checks local settings and tools only. Verify [gateway endpoints and model access](docs/gateway.md). |
| A video request is unconfirmed | [Check the gateway history](docs/gateway.md#recovery) before retrying to avoid duplicate charges. |

[Served H3 ref2va](docs/h3-ref2va.md) · [Local GPU video generation](docs/local-video.md) · [Contributing](.github/CONTRIBUTING.md) · [Apache-2.0 license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

## Citation

If you use WorldMax in your research, please cite our paper:

```bibtex
@misc{ding2026worldmaxagenticlongvideo,
      title={WorldMax: Agentic Long Video Generation from a Code World},
      author={Renhua Ding and Jingwen Zhang and Xiao Yang and Kun He and Zhengwei Fang and Kang Zhao},
      year={2026},
      eprint={2612.25832},
      archivePrefix={arXiv},
      primaryClass={cs.CV},
      url={https://arxiv.org/abs/2612.25832},
}
```

## Questions

If you run into problems, scan the QR code to join the WorldMax group and ask there.

![WorldMax official group QR code](docs/images/official-group.png)
