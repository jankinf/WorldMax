# Changelog

## Unreleased

- Settings now manages reusable service profiles: any number of model gateways, coding agents and video services (gateway API, H3 service, local inference), with defaults for new projects. New projects pin selected or default gateway, agent and video service IDs in `job.json`; on resume, `--agent-id`, `--video-id` and `--gateway-id` override only the current run. Profiles are stored in the git-ignored `profiles.json` (mode 0600, secrets never returned to the browser); `.env` keeps runtime knobs and existing setups without profiles are unchanged.
- Rebuilt internationalization on i18next. UI strings live in JSON resource files (`web/src/locales/zh-CN.json`, `en.json`) with namespaced keys, a generated `MessageKey` type checked at compile time, CLDR plural rules and `{{placeholder}}` interpolation; backend source labels are translated through a separate `catalog` namespace. The hand-written mini-i18n and its English table are removed.
- Language switching moved out of the toolbars into the settings panel. The settings panel is rebuilt as a two-pane layout: a category nav (General, Gateway and models, Coding agent, World and video, Execution) with scroll spy, a settings search box that filters rows and sections, and row-style fields with a label and hint on the left and the control on the right.
- Restore compact navigation on wide and narrow screens. The left rail has the WorldMax logo above the views and a flyout for settings and theme below. Projects and stage progress open on demand.

- The workspace keeps the selected project and tab in the URL (`/job/<id>/<tab>`). Copying the address, reloading or using browser Back/Forward restores the same view; an unknown project falls back to the newest one.

- Add a canvas tab and a structured-event panel to the workspace. The canvas shows stage headers and one node per shot and scope, with edges for stage order, in-shot dependencies and anchor chains; pan, zoom, fit, minimap and marquee selection are supported. Clicking a node filters `logs/*.jsonl` events by stage and shot, exposing failures, stack frames and retries. Marquee selections open the existing rebuild preview through a new `videoShots` request key, so a video-only rebuild does not repaint reference frames.

- Add an `h3` video backend for a served MiniMax-H3 ref2va (SGLang `/v1/videos`). Conditions carry the proxy window and appearance images inline as base64 data URIs, or absolute paths on a shared host. Each model window is its own recoverable task; clips are normalized to the render contract before joining. Configure with `WORLDMAX_H3_BASE_URL`, `WORLDMAX_H3_MODEL`, `WORLDMAX_H3_STEPS` and `WORLDMAX_H3_MEDIA`. See [the setup guide](docs/h3-ref2va.md).

- Verified a one-shot preview and continuation to three shots with a local Codex login and API media generation. The first clip was reused unchanged. All 363 frames matched the source clips, and the workspace download matched the assembled file.

- Verified one local MiniMax-H3 Ref2VA window with the GPU extra and shared uv lock on two 80 GB A800 cards. The decoded clip contains 121 frames and stereo audio.

- Install the local project with uv and run `uv run worldmax` or `./worldmax`. The Python code lives under `src/worldmax/`, with separate application, agent, backend and core packages.
- Added [English](docs/en/README.md) and [Chinese](docs/zh-CN/README.md) guides and per-operation diagnostics. The workspace reads a bounded tail of the job log after a CLI run.
- Preserve input fingerprints during manual gateway task recovery. Align short-story prompts and character dimensions with validation.

- Preserve edited imports and rebuild the exact stages and shots shown in the preview, including dependent cuts. The previous film stays available during regeneration.
- Resume short imported scripts and incomplete keyframe pairs. Check input fingerprints before reusing new cached media or gateway tasks.
- Fixed missing dialogue, repeated rebuild dialogs, keyword entry, upload previews, shot numbering and trial length estimates. External runs now show where to stop them.
- Run the offline Python suite with `uv run --locked pytest -q`. The workspace rebuilds outdated frontend assets on launch.

- Fixed a 404 on the workspace home page in development mode. The server falls back to polling when native file watchers are unavailable.
- Use `./worldmax generate "IDEA"` to start a film and `./worldmax resume DIR` to continue it. Add `--all-shots` to finish a trial. The original CLI forms still work.
- Check the project version with `./worldmax --version` and see each command's options with `--help`.
- The [local H3 integration test](tests/gpu/test_local_video.py) replaces the standalone validation script and runs only when explicitly enabled.

## 0.1.0-alpha.1 · 2026-12-15

### Added

- [Sunflower](docs/demo/final.mp4), a three-shot demo with a [proxy](docs/demo/proxy.mp4) and an [offline comparison player](docs/demo/index.html).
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
