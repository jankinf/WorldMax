# Changelog

## Unreleased

### Added

- API-first setup with a locked uv environment and a separate optional GPU installation.
- Shared dotenv settings for the CLI and web workspace, plus one-time migration from local YAML.
- A shot schedule view showing render groups, visible entities and cut decisions.
- Static checks and offline tests for Python and the web workspace in GitHub Actions.

### Fixed

- Trial runs honor the selected range even when a project contains later clips.
- Resuming a recorded video task skips repeat uploads and task creation.
- Job mutations now take an exclusive lock. Web configuration responses omit API keys.

### Migration

Run `uv sync --locked` and then `uv run --locked python -m core.settings_io migrate` before creating a new `.env` if you have a local YAML file. Verify the model IDs and gateway prefix with your provider. The old shell configuration file is no longer distributed.
