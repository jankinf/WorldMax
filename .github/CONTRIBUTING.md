# Contributing

Start from `main` and keep each commit focused on one change. Use a short imperative subject such as `fix(cli): preserve the saved shot limit`. Include a regression test and update both guides when user-facing behavior changes.

## Local checks

Install uv, Python 3.10 or newer, FFmpeg 6+ with ffprobe on PATH, Node.js and npm. Run these commands at the repository root. No gateway key, GPU or coding CLI login is required for the offline suites.

```bash
uv sync --locked
uv run --locked ruff check
uv run --locked vulture
uv run --locked python -m unittest discover -s tests -v
uv run --locked python tests/test_editor.py
uv run --locked python tests/test_schedule.py
uv run --locked python tests/test_pipeline.py
npm --prefix web ci
npm --prefix web run typecheck
npm --prefix web run build
npm --prefix web test
uv run --locked python tests/web_i18n.py
```

The [GPU integration test](../docs/local-video.md#gpu-integration-test) is skipped by default. Run it separately with local H3 weights and a GPU environment.

Before opening a pull request, inspect `git diff --cached` and `git status`. Include steps to reproduce the issue and the checks you ran. Keep real settings, private media and job directories out of the diff. See [security reporting](SECURITY.md) for confidential issues.

离线检查命令见[上文](#local-checks)，[GPU 集成测试](../docs/local-video.md#gpu-集成测试)需单独开启。每个提交只处理一个独立变更，附上对应测试。涉及用户操作时同步更新中英文文档。
