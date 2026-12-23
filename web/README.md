# WorldMax Web

[Workspace guide](../docs/en/workspace.md) · [工作台使用指南](../docs/zh-CN/workspace.md)

Run from the repository root after [installing WorldMax](../README.md#quick-start). For a source checkout, install Node.js 22 and npm. The launcher builds the UI when needed. Release bundles with `web/dist` are ready to run. The workspace listens on [127.0.0.1:4174](http://127.0.0.1:4174) by default.

```bash
uv run --locked worldmax web
```

For frontend development, install Node.js 22 and npm. Use `uv run --locked worldmax web --dev` for Vite hot reload. If file watchers are unavailable, the development server falls back to polling. Set `CHOKIDAR_USEPOLLING=true` to enable it explicitly.

## Server settings

Set these variables in the shell before starting the server. The Python service reads gateway settings from the project's `.env` and optional `profiles.json`. Keep both local.

| Variable | Purpose |
|---|---|
| `WORLDMAX_WEB_HOST` | Listen address. Keep the default loopback address for local use |
| `WORLDMAX_WEB_PORT` | HTTP port, default 4174 |
| `WORLDMAX_PYTHON` | Override the interpreter selected by the Bash launcher |
| `WORLDMAX_OUTPUTS` | Directory of jobs to display, default `outputs/` in the repository |

See [local checks](../.github/CONTRIBUTING.md#local-checks) for TypeScript, build and browser tests.

## Frontend changes

For a manual rebuild run the following commands from the repository root.

```bash
npm --prefix web ci
npm --prefix web run build
```

Restart the server after frontend updates. Git ignores `web/dist`. Commit UI sources and any
dependency changes. [FastAPI](../src/worldmax/web/) serves the built files at runtime.
