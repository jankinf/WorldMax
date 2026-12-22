"""Local workspace HTTP API and process management."""

import re

BUILD_HINT = "Build the workspace with Node.js and npm: npm --prefix web ci && npm --prefix web run build"


def workspace_ready(root):
    index = root / "web/dist/index.html"
    if not index.is_file() or not (root / "web/src/catalog.json").is_file():
        return False
    assets = re.findall(r'(?:src|href)="/(assets/[^"]+)"', index.read_text(encoding="utf-8"))
    return bool(assets) and all((index.parent / asset).is_file() for asset in assets)
