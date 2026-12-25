# WorldMax guide

[简体中文](../zh-CN/README.md) · [Project home](../../README.md)

Start with [installation](../../README.md#quick-start). To see what the pipeline produces without running it, open the [comparison page](../demo/index.html) in your checkout.

| Goal | Guide |
|---|---|
| Explore sample films | [Explore the prompts, models and settings](../examples/en.md) |
| Connect a gateway or use a Codex subscription | [Configuration examples](../gateway.md#configuration-examples) · [Coding agents](../gateway.md#coding-agents) |
| Preview one shot, finish the film or join clips again | [CLI workflow](cli.md) |
| Import a script, edit shots or replace images | [Workspace and rebuilds](workspace.md) |
| Investigate failures and decide whether to retry | [Logs and recovery](diagnostics.md) |
| Render clips with a served MiniMax-H3 ref2va | [Served H3 ref2va](../h3-ref2va.md#setup) |
| Render clips on your GPUs | [Local MiniMax-H3](../local-video.md#setup) |
| Follow the data or change the code | [Architecture and development](architecture.md) · [Local checks](../../.github/CONTRIBUTING.md#local-checks) |

The CLI and workspace share the root `.env` file and job directories. You can start in the terminal and edit in the workspace. Only one process may write to a job at a time. Keep the workspace local and read the [security notes](../../.github/SECURITY.md).
