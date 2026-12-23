"""Bundle the UI from committed sources and verify startup without Node.js."""

import argparse
import gzip
import json
import os
import selectors
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]


def build(tmp):
    source = tmp / "source.tar"
    subprocess.run(["git", "archive", "--prefix=WorldMax/", "--output", source, "HEAD"], cwd=ROOT, check=True)
    stage = tmp / "build"
    stage.mkdir()
    subprocess.run(["tar", "-xf", source, "-C", stage], check=True)
    web = stage / "WorldMax/web"
    if (web / "dist").exists():
        raise ValueError("Build output must not be tracked in Git")
    subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=web, check=True)
    subprocess.run(["npm", "run", "build"], cwd=web, check=True)
    (web / "dist/.worldmax-release").touch()
    # Append only the UI to the tracked files. Keep build tools and caches out.
    subprocess.run(["tar", "-rf", source, "-C", stage, "WorldMax/web/dist"], check=True)
    archive = tmp / "WorldMax.tar.gz"
    with source.open("rb") as src, gzip.open(archive, "wb") as dest:
        shutil.copyfileobj(src, dest)
    return archive


def verify(root, tools):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("WORLDMAX_", "PYTHON"))}
    for key in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"):
        env.pop(key, None)
    subprocess.run(["uv", "sync", "--locked", "--no-dev"], cwd=root, env=env, check=True)
    for name in ("bash", "dirname"):
        (tools / name).symlink_to(shutil.which(name))
    env.update(PATH=str(tools), WORLDMAX_WEB_HOST="127.0.0.1", WORLDMAX_WEB_PORT="0")
    subprocess.run(["./worldmax", "setup", "--skip-browser"], cwd=root, env=env, check=True)
    assert (root / ".env").read_bytes() == (root / ".env.example").read_bytes()
    with subprocess.Popen(
        ["./worldmax", "web"], cwd=root, env=env, stdout=subprocess.PIPE, text=True
    ) as server:
        try:
            with selectors.DefaultSelector() as selector:
                assert server.stdout is not None
                selector.register(server.stdout, selectors.EVENT_READ)
                if not selector.select(20):
                    raise TimeoutError("Workspace did not announce its port")
            url = server.stdout.readline().split()[2]
            opener = build_opener(ProxyHandler({}))
            with opener.open(url, timeout=10) as page:
                assert b'id="root"' in page.read()
            for asset in (root / "web/dist/assets").glob("*"):
                with opener.open(url + "/assets/" + asset.name, timeout=10) as response:
                    assert response.read() == asset.read_bytes()
            for endpoint in ("/api/health", "/api/config", "/api/jobs"):
                with opener.open(url + endpoint, timeout=10) as response:
                    data = json.load(response)
                    assert "error" not in data
        finally:
            server.terminate()
            server.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="save the verified tar.gz at this path")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        archive = build(tmp)
        subprocess.run(["tar", "-xzf", archive, "-C", tmp], check=True)
        root = tmp / "WorldMax"
        for path in (".env", ".venv", "outputs", "models", "web/node_modules"):
            if (root / path).exists():
                raise ValueError(f"Unexpected release path: {path}")
        verify(root, tmp)
        if args.output:
            with archive.open("rb") as source, args.output.open("xb") as dest:
                shutil.copyfileobj(source, dest)
    print("Clean installation and workspace checks passed without Node.js or npm.")


if __name__ == "__main__":
    main()
