# Working on WorldMax

Use [Contributing](.github/CONTRIBUTING.md) for setup and offline checks. Start with
the [architecture](docs/en/architecture.md) and the smallest relevant test.

- `src/worldmax/app` owns orchestration, edits, recovery and job lifecycle.
  Keep stage dependencies in `core/workflow.py` and test rebuild scope after edits.
- `src/worldmax/core` owns shared settings, job files, locking and diagnostics.
  Use the same settings loader and lock for CLI and workspace operations.
- `src/worldmax/agents` and `backends` implement generation and service adapters.
  Keep local GPU imports optional. The world coder's AGENTS.md is a prompt template.
- `web/src` contains the bilingual UI. Check both languages and update both
  [English](docs/en/README.md) and [Chinese](docs/zh-CN/README.md) guides for behavior changes.

Run tests in temporary jobs. Keep real settings, job data and credentials out of
fixtures, logs and commits. Offline checks do not need a model or login.
Separate paid and GPU validation from offline regression tests.

Keep commits focused. Add a regression test for each fix. Record user-visible history
in [CHANGELOG](CHANGELOG.md) and track release gates in the [checklist](docs/release-checklist.md).
