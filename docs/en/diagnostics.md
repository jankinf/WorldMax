# Logs and recovery

[Guide](README.md) · [简体中文](../zh-CN/diagnostics.md)

Find the job directory before deciding whether to resume. **Check gateway history first if video submission is uncertain.** Rebuilding can incur a new charge.

| Location | What it tells you |
|---|---|
| `job.json` | Current status, saved parameters and pending edits |
| `run.log` | Progress across attempts. Use the workspace or `tail -f` |
| `logs/*.jsonl` | Execution, stage, shot, failure location and task reuse |
| `world/logs/`, `shots/shot_000/logs/` | Coding and review session output |
| `shots/shot_000/video.task.json` | Pending video request. May contain a private download URL |
| `archive/` | Artifacts set aside during rebuilds |

## Locate the first failure

Replace `outputs/JOB` with your directory. `inspect` summarizes timing, event counts and the first error in the latest operation. `logs` shows events with optional severity filtering. Both accept `--all` to include earlier operations and edits.

```bash
./worldmax inspect outputs/JOB
./worldmax logs outputs/JOB --level error
./worldmax logs outputs/JOB --all
```

Each file has one `run_id` and one event per line, with UTC timestamps. Shots are zero-based. For example, `shot=1` means the second shot in the UI and directory `shot_001`. Look for the first failure. The last `run.failed` may only summarize it. A hard kill can leave a trace without a final event. If a new job fails preflight, no directory exists yet. Read the terminal or workspace error.

| Event or symptom | Interpretation or action |
|---|---|
| `preflight.failed` | Run `worldmax doctor` with the same backends. Fix configuration and resume |
| `text.invalid` | Model output failed validation. Check for a repair request and stage completion |
| `proxy.reused`, `reference.reused`, `clip.reused` | The corresponding artifact came from cache |
| `task.created` followed by `task.resumed` or `task.download_resumed` | Polling or downloading continued for an existing task |
| `task.unconfirmed` or a submission without a task ID | Stop and follow [gateway recovery](../gateway.md#recovery). Preserve the input fingerprint |
| Changed inputs or a damaged clip | Back up the job and reconcile pending requests. Restore inputs or review the rebuild scope in the [workspace](workspace.md) |

**For agent-assisted debugging**, first request a read-only review of the job's events. Ask for the stage, shot, error type and last code location. Consult the human log and coding sessions locally if needed. Logs stay in the job directory. Inspect and redact excerpts before sharing. Keep job folders, credentials, prompts, transcripts and signed links private.

The workspace **Run log** tab summarizes the latest operation, including edits.
It shows elapsed time, stage timings, request counts, retries and the first error.
Video task counts cover new gateway submissions only. Use `inspect --all` for earlier operations.
