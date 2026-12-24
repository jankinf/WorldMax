# Changelog

## Unreleased

- Generate subtitles from storyboard dialogue. Toggle them in the player or download an SRT or a separate subtitled MP4.

- Feature [Midnight Train](docs/demo/final.mp4) with its [Three.js proxy](docs/demo/proxy.mp4) and [synchronized player](docs/demo/index.html). Use its first shot for the optional local GPU test.

- Support rigid subjects in proxy and reference generation. Recheck source and delivery files before resuming an unfinished world.

- Browse projects, compare shots on a canvas and filter structured events in the bilingual workspace.
- Pin gateway, agent and video profiles per job. Validate settings together and redact keys from every configured account.

- Add served MiniMax-H3 video generation, per-window recovery, and compatibility with saved API clips.

- Track UI source and lockfile content even in extracted checkouts. Stop remaining workspace processes when their parent exits during shutdown.

- FastAPI serves the workspace. Source checkouts build the UI on demand with Node.js and npm. Release bundles include the compiled UI.
- Stop workspace-owned workers on server shutdown. Closing a browser tab leaves the job running. Publish imported jobs only after intake succeeds.
- Show the latest operation, stage timings and first failure in the workspace log. Support logging without a console callback.
- Share shot duration defaults and numeric bounds between the CLI and workspace. Resume saved jobs with their original parameters unless overridden.
- Normalize numeric video task IDs so interrupted gateway requests can resume.
- Use `./worldmax setup` to initialize configuration and install Chromium. The launcher selects the project virtual environment and preserves an explicit Python override.
- Inspect run summaries with `./worldmax inspect DIR` and filter events with `./worldmax logs DIR --level error`.
- Validate saved settings independently of environment overrides. Redact credentials from live worker logs.
- Share local and CI checks, including an isolated installation of the release bundle.

- Verified a one-shot preview and continuation to three shots with a local Codex login and API media generation. The first clip was reused unchanged. All 363 frames matched the source clips, and the workspace download matched the assembled file.

- Verified one local MiniMax-H3 Ref2VA window with the GPU extra and shared uv lock on two 80 GB A800 cards. The decoded clip contains 121 frames and stereo audio.

- Install the local project with uv and run `uv run worldmax` or `./worldmax`. The Python code lives under `src/worldmax/`, with separate application, agent, backend and core packages.
- Added [English](docs/en/README.md) and [Chinese](docs/zh-CN/README.md) guides and per-operation diagnostics. The workspace reads a bounded tail of the job log after a CLI run.
- Preserve input fingerprints during manual gateway task recovery. Align short-story prompts and character dimensions with validation.

- Preserve edited imports and rebuild the exact stages and shots shown in the preview, including dependent cuts. The previous film stays available during regeneration.
- Resume short imported scripts and incomplete keyframe pairs. Check input fingerprints before reusing new cached media or gateway tasks.
- Fixed missing dialogue, repeated rebuild dialogs, keyword entry, upload previews, shot numbering and trial length estimates. External runs now show where to stop them.
- Run the offline Python suite with `uv run --locked pytest -q`.

- Fixed a 404 on the workspace home page in development mode. The server falls back to polling when native file watchers are unavailable.
- Use `./worldmax generate "IDEA"` to start a film and `./worldmax resume DIR` to continue it. Add `--all-shots` to finish a trial. The original CLI forms still work.
- Check the project version with `./worldmax --version` and see each command's options with `--help`.
- The [local H3 integration test](tests/gpu/test_local_video.py) replaces the standalone validation script and runs only when explicitly enabled.

## 0.1.0-alpha.1 · 2026-12-15

### Added

- [Sunflower](https://github.com/jankinf/WorldMax/tree/v0.1.0-alpha.1/docs/demo), a three-shot demo with a proxy and an offline comparison player.
- `./worldmax doctor` for per-service local checks, including optional H3 imports, checkpoint shards and visible CUDA devices.
- Optional local CLI login for Codex, Copilot and Claude Code. Select it in the workspace, set `WORLDMAX_CODER_AUTH=subscription` or pass `--coder-auth subscription` once. Existing setups keep using the gateway API. See [login checks](docs/gateway.md#coding-agents).
- Codex CLI and Claude Code for writing and repairing scenes, reviewing code and inspecting frames. Codex CLI is now the default. To keep using Copilot, set `WORLDMAX_CODER_BACKEND=copilot` in `.env`. Both new adapters have been tested with local simulated gateways.
- A backend selector and optional private coding endpoint in the web workspace. Use `--coder-backend` for a single command.
- API-first setup with a locked uv environment and a separate optional GPU installation.
- Shared dotenv settings for the CLI and web workspace, plus one-time migration from local YAML.
- A shot schedule view showing render groups, visible entities and cut decisions.
- Static checks and offline tests for Python and the web workspace in GitHub Actions.

### Fixed

- A separate video gateway requires its own key during preflight and request setup.
- Unconfirmed video submissions stop for reconciliation. Rebuilds check pending tasks before archiving media, and cached clips are verified before reuse.
- Changing the trial limit refreshes downstream progress without discarding completed clips.
- The renderer serves scene assets inside Playwright. A browser probe checks shot dispatch, and fractional shot boundaries retain their full precision.
- Trial runs honor the selected range even when a project contains later clips.
- Resuming a recorded video task skips repeat uploads and task creation.
- Job mutations now take an exclusive lock. Web configuration responses omit API keys.

### Live validation

- Sunflower used a local Codex login and API text, image and video models. The job recovered from an interrupted second shot using `--job`. Generated files were never edited by hand. The first clip retained its SHA-256 and modification time. All 363 decoded frames matched the three source clips in order.

### Known limitations

- The flower changes pose at cuts. The run included one extra resume. Local H3 inference and end-to-end subscription runs with Claude Code and Copilot still need verification.

### Migration

Run `uv sync --locked` and then `uv run --locked python -m worldmax.core.settings_io migrate` before creating a new `.env` if you have a local YAML file. Verify the model IDs and gateway prefix with your provider. The old shell configuration file is no longer distributed.
