# Workspace and rebuilds

[Guide](README.md) · [简体中文](../zh-CN/workspace.md)

Install Node.js and npm. Run `uv run --locked worldmax web` from the repository root. The first launch downloads frontend dependencies. Open the address printed in the terminal, usually [127.0.0.1:4174](http://127.0.0.1:4174). Switching languages changes the interface while preserving your project text.

The selected project and tab live in the URL (`/job/<id>/<tab>`), for example `/job/robot-fight/storyboard`. Copying the address, reloading or using browser Back/Forward restores the same view; an unknown project falls back to the newest one.

## Choose an input

- **Idea** — Describe the subject, setting and action. Limit the preview to one shot to check the result first.
- **Plain text** — Paste your screenplay. The text model extracts the plot and script structure.
- **JSON** — Download the template in the creation dialog. Keep `plotChain` and `screenplay` at the top level. Number the beats consecutively from 1 and match each to one screenplay scene. Use registered character and location names. Import supplies the script stage. Later generation still calls the configured services.

## Review the scope

| Edit | What to check in the preview |
|---|---|
| Change dialogue | Whether the storyboard and downstream shots need updating |
| Change framing or action | The proxy, reference, clip and dependent shots |
| Replace an asset | References and clips that use it. An appearance change can usually keep the proxy |
| Change both storyboard and assets | Check each row separately. The two edits may affect different shots |
| Remove the last shot | Whether the film needs reassembly |

1. Stop any running process for this job. Stop a terminal job in the terminal that launched it.
2. Save the edits and select **Review and rebuild**. Check the preserved work and affected shots. Reopen the preview after any further edit.
3. Select **Start rebuild** to execute the plan. Saving text or uploading a replacement does not automatically regenerate the film. **Repainting an image and requesting a world revision can themselves call paid services.**
4. Compare the proxy, reference and generated clip under Shots. Play or download `final.mp4` from the film view. The previous film can stay visible until its replacement passes validation.

## Canvas and structured events

The **Canvas** tab expands a job into nodes: the eight stage headers along the top, and one node per shot in the `shots / references / video` columns. Thin dashed lines carry stage order, solid lines the three steps inside a shot, and blue dashed lines the `anchor` / `serial` chains decided by the scheduler. Node borders mark done, running, stale and failed states; the badge shows stage progress.

- Scroll to zoom around the pointer and drag empty space to pan. The toolbar switches pan/select, fits or resets the view, and the minimap jumps to a region.
- Clicking a node filters the **Structured events** panel to that stage and shot, reading `logs/*.jsonl`: the exception type and last six stack frames of `stage.failed`, the attempt number of `clip.attempt`, and rows such as `task.unconfirmed`, without guessing from the text log. The panel also filters by run, stage and shot on its own and refreshes every 5 seconds during a run.
- Select several nodes with a marquee and choose **Review rebuild for selected nodes**. The existing rebuild preview computes the scope and call counts; nothing is archived until confirmed. Selecting only `video` nodes does not repaint reference frames; selecting `shots` nodes includes the two downstream steps.

Resolve pending edits before resuming. For a limited preview, use **Finish film** to clear the limit. See [logs and recovery](diagnostics.md) if blocked.
