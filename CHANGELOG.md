# Changelog

## Unreleased

### Added

- Optional local CLI login for Codex, Copilot and Claude Code. Select it in the workspace, set `WORLDMAX_CODER_AUTH=subscription` or pass `--coder-auth subscription` once. Existing setups keep using the gateway API. See [login checks](docs/gateway.md#coding-agents).
- Codex CLI and Claude Code for writing and repairing scenes, reviewing code and inspecting frames. Codex CLI is now the default. To keep using Copilot, set `WORLDMAX_CODER_BACKEND=copilot` in `.env`. Both new adapters have been tested with local simulated gateways.
- A backend selector and optional private coding endpoint in the web workspace. Use `--coder-backend` for a single command.

- API-first setup with a locked uv environment and a separate optional GPU installation.
- Shared dotenv settings for the CLI and web workspace, plus one-time migration from local YAML.
- A shot schedule view showing render groups, visible entities and cut decisions.
- Static checks and offline tests for Python and the web workspace in GitHub Actions.

### Fixed

- Unconfirmed video submissions stop for reconciliation. Rebuilds check pending tasks before archiving media, and cached clips are verified before reuse.
- Changing the trial limit refreshes downstream progress without discarding completed clips.
- The renderer serves scene assets inside Playwright. A browser probe checks shot dispatch, and fractional shot boundaries retain their full precision.

- Trial runs honor the selected range even when a project contains later clips.
- Resuming a recorded video task skips repeat uploads and task creation.
- Job mutations now take an exclusive lock. Web configuration responses omit API keys.

### Known limitations

- The live API trial completed after a manual correction to generated world code. A fresh unattended run and optional GPU inference still need verification.

### Migration

Run `uv sync --locked` and then `uv run --locked python -m core.settings_io migrate` before creating a new `.env` if you have a local YAML file. Verify the model IDs and gateway prefix with your provider. The old shell configuration file is no longer distributed.
