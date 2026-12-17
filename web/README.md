# WorldMax Web

[Workspace guide](../docs/en/workspace.md) · [工作台使用指南](../docs/zh-CN/workspace.md)

Run from the repository root after [installing WorldMax](../README.md#quick-start), Node.js and npm. The workspace listens on [127.0.0.1:4174](http://127.0.0.1:4174) by default.

```bash
uv run --locked worldmax web
```

For development, use `uv run --locked worldmax web --dev` for Vite hot reload. If file watchers are unavailable, the development server falls back to polling. Set `CHOKIDAR_USEPOLLING=true` to enable it explicitly.

## Server settings

Set these variables in the shell before starting the server. The Python subprocess reads gateway settings from the project's `.env`.

| Variable | Purpose |
|---|---|
| `WORLDMAX_WEB_HOST` | Listen address. Keep the default loopback address for local use |
| `WORLDMAX_WEB_PORT` | HTTP port, default 4174 |
| `WORLDMAX_PYTHON` | Interpreter for Python subprocesses. The launcher selects its own interpreter by default |
| `WORLDMAX_OUTPUTS` | Directory of jobs to display, default `outputs/` in the repository |

`GET /api/job/events?id=JOB&run=&stage=&shot=` returns the structured rows of `<job>/logs/*.jsonl` for the canvas and event panel. Each run has its own JSONL file, so `run` picks one execution; `stage` and `shot` narrow the rows to one node. The response is capped at 20 run files and 2000 events. The `/api/events` SSE stream still carries only human-readable log lines.

See [local checks](../.github/CONTRIBUTING.md#local-checks) for TypeScript, build and browser tests.
