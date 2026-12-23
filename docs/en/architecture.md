# Architecture and development

[Guide](README.md) · [简体中文](../zh-CN/architecture.md)

The CLI and workspace call the same Python pipeline. Stages exchange files inside the job directory. Start with the [workflow definition](../../src/worldmax/core/workflow.py) and [pipeline](../../src/worldmax/app/pipeline.py).

| Stage | Main artifacts relative to the job directory |
|---|---|
| `script` | `script/plot_chain.json`, `script/screenplay.json` |
| `storyboard` | `storyboard/shots.json` describes shots using registered names |
| `world` | `world/world.json` and `world/case/` define the shared scene and runtime |
| `assets` | `assets/library.json` and appearance images for characters, places and props |
| `shots` | `shots/shot_000/proxy.mp4` captures framing and motion in a browser |
| `references` | `reference.png` and `reference_record.json` in the shot directory |
| `video` | `video.mp4`, `last_frame.png` and `video.json` in the shot directory |
| `final` | `final/final.mp4` |

People and moving objects can both be registered as subjects. The [proxy builder](../../src/worldmax/agents/world_coder/templates/figure.js) uses an upright marker for people. For rigid objects, pass up to 12 boxes or cylinders in `parts` to describe the silhouette in metres. The lowest point must touch the ground at y = 0 and the top must match the declared height. A resumed, unfinished world must pass source and delivery checks before the pipeline can reuse it.

## Where to make changes

- [app](../../src/worldmax/app/) handles preflight, execution, editing, rebuild plans and archiving. Preview and execution share the same scope calculation. Consider both proxy continuity and video anchors when changing dependencies.
- [agents](../../src/worldmax/agents/) handles script, storyboard, world, asset and video work. The world coder owns role definitions, skills and [render templates](../../src/worldmax/agents/world_coder/templates/).
- [backends](../../src/worldmax/backends/) connects coding CLIs and text, image and video services. Video dispatch loads GPU dependencies only for H3 inference.
- [core](../../src/worldmax/core/) provides configuration, locks, validation, logging, browser rendering and media tools. Job parameters live in the job directory. Service configuration comes from the environment and `.env`.
- The [web server](../../src/worldmax/web/) launches Python processes and streams files and events. The [UI](../../web/src/) receives the workflow and defaults from Python. Keep JSON responses separate from logs when changing the process protocol.

For development, use `uv sync --locked` and `npm --prefix web ci`. Follow the [local checks](../../.github/CONTRIBUTING.md#local-checks). Start with [logs](diagnostics.md) when debugging and use temporary jobs and mock gateways in tests.
