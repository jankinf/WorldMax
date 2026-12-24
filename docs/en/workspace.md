# Workspace and rebuilds

[Guide](README.md) · [简体中文](../zh-CN/workspace.md)

For a source checkout, install Node.js 22 and npm. The first launch builds the UI automatically. Restart after updating frontend sources. CLI-only use and release bundles with `web/dist` need neither tool.

Source builds check the contents and names of UI files at startup, even in an extracted source archive.

FastAPI serves the built files directly.

Run `./worldmax web` from the repository root. Open the address printed in the terminal, usually [127.0.0.1:4174](http://127.0.0.1:4174). Switching languages changes the interface while preserving your project text.

## Projects and settings

Open an existing project from the home screen or create a new one. Renaming a project changes its display title and preserves its folder and links.

1. In **Settings**, add a model gateway for text and images. Each account has its own key, even if two accounts use the same address.
2. Add a coding agent and a video service. For a subscription, sign in with the official coding CLI on the WorldMax machine. For API access, select the intended gateway. Video can also use a [served H3 model](../h3-ref2va.md) or local inference.
3. Select defaults for new projects. Save once to validate all changes. Leave a key blank to keep the saved key. Reassign linked services before removing a gateway.

Local service profiles and keys live in `profiles.json` (mode 0600). Execution settings such as shot length and concurrency live in `.env`. Both files are ignored by Git. Environment variables take priority. The [CLI](cli.md) accepts the IDs shown on the profile cards.

## Canvas and events

Open **Canvas** to compare each shot’s proxy, reference and video. Drag on empty space to pan and scroll to zoom. Select a node to filter the event list by stage and shot. Select several nodes to preview a rebuild together. Check the downstream work before confirming. **Run log** shows the latest execution summary and filters events by run, stage and shot. For older events use the [log commands](diagnostics.md).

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

Resolve pending edits before resuming. For a limited preview, use **Finish film** to clear the limit. See [logs and recovery](diagnostics.md) if blocked.

## Film subtitles

When shots contain dialogue, assembly writes `final/final.srt` and `final/final.vtt` using storyboard timing. Untimed lines get equal slots in their shot. Speech may differ from the planned timing. In the film view, toggle subtitles in the player, download the SRT, or choose **MP4 with burned-in subtitles**. This export requires FFmpeg with libass and a font for the dialogue language. It leaves `final.mp4` unchanged.

## Stopping work

Closing a browser tab leaves the server and its tasks running. Stopping the server
requests shutdown of its own workers and allows ten seconds for cleanup. CLI jobs
are independent. A rebuild with no startup confirmation after two minutes receives
a stop request. Before resuming, check [pending gateway tasks](../gateway.md#recovery).
Stopping the local process does not cancel a request already accepted by a provider.
