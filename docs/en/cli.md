# Generate and resume

[Guide](README.md) · [简体中文](../zh-CN/cli.md)

Run commands from the repository root. The `./worldmax` launcher uses `.venv` automatically. You can also use `uv run --locked worldmax` as shown below.

Run `./worldmax setup` to initialize local settings and install Chromium. It preserves existing `.env` files. Set `WORLDMAX_CHROMIUM` to a browser executable to use your own installation, or pass `--skip-browser` to defer installation.

## First run

Check your tools and [configuration](../gateway.md#configuration-examples). The second command resolves the parameters and checks the local environment. Inspect the returned `problems` list.

```bash
uv run --locked worldmax doctor
uv run --locked worldmax generate "A miniature red tram crosses a snowy viaduct and pulls into a warmly lit station" --plots 3 --shots 3 --shot-seconds 5 --shots-limit 1 --dry-run
```

Check model access and quota, then remove `--dry-run` to start. Generation can incur charges. A one-shot preview still prepares the screenplay, storyboard, shared world and assets for the film. The limit applies to staging, reference frames, clip generation and assembly.

| Option | Default | Effect |
|---|---|---|
| `--plots` | 8 | At least three beats for a new idea |
| `--shots` | 16 | Target one to four shots per beat. Higher targets are capped |
| `--shot-seconds` | `WORLDMAX_SHOT_SECONDS` (10) | Choose 5, 10 or 15 seconds for 121, 242 or 363 frames |
| `--shots-limit` | All | Work on the first N shots |
| `--video-backend` | Configured value, initially `api` | Also accepts `h3` and `local`. The job saves this choice |
| `--coder-backend`, `--coder-auth` | Configured values, initially `codex` and `api` | Override for one invocation. Repeat on resume or configure in `.env` |

Use `--gateway-id`, `--agent-id` and `--video-id` with IDs from [workspace settings](workspace.md). New projects store the selected IDs, including configured defaults. A video service selects its backend. An explicit backend skips an incompatible default service. On resume, overrides apply only to that invocation. Restore a missing profile or pass a replacement ID before retrying.

## Return to a job

Replace `outputs/JOB` with the directory printed by the CLI. Choose one command.

| Goal | Command |
|---|---|
| Continue within the saved range | `uv run --locked worldmax resume outputs/JOB` |
| Extend the preview to two shots | `uv run --locked worldmax resume outputs/JOB --shots-limit 2` |
| Clear the limit and finish the film | `uv run --locked worldmax resume outputs/JOB --all-shots` |
| Join existing clips again | `uv run --locked worldmax resume outputs/JOB --from final` |

If shot three stops, resume checks existing artifacts and picks up unfinished work automatically. A one-shot preview keeps its limit on resume. Reducing the limit replaces `final/final.mp4` while retaining other cached clips.

**Regeneration** — `--from` archives a stage and downstream results. Regeneration may incur charges. Even with `--from final`, missing upstream inputs can trigger work. To redo one shot, preview the scope in the [workspace](workspace.md). For unconfirmed video submissions, follow the [recovery guide](diagnostics.md) first.
