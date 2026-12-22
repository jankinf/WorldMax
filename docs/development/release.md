# Source distribution

Run the [offline checks](../../.github/CONTRIBUTING.md#local-checks) and confirm the
[release gates](../release-checklist.md) for the candidate commit.

On Linux, use Git, tar, Python, uv, Node.js 22 and npm to build a release archive.

```bash
python3 scripts/check_release.py --output WorldMax.tar.gz
```

The script exports `HEAD` to a temporary directory, runs `npm ci` and
`npm run build`, and adds only `web/dist` to the exported files. It ignores
uncommitted changes and local builds.

It then extracts the archive, installs the locked runtime dependencies with uv,
and starts the workspace without Node.js or npm on PATH. It checks the page,
static assets and API without downloading Chromium or calling a model.
Omit `--output` for a temporary build, as CI does.

Attach the verified archive separately when publishing. GitHub's automatic
source archives contain only the committed sources and require a UI build.
