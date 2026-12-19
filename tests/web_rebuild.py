"""Exercise the real Node → Python rebuild bridge with no credentials or remote calls."""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_editor import make_job

ROOT = Path(__file__).resolve().parents[1]


def check(browser, base, job):
    page = browser.new_page(locale="zh-CN")
    page.set_default_timeout(5500)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(base)
    page.locator('.job-card-open').first.click()
    expect(page.locator('.canvas-viewport')).to_be_visible()
    page.locator('.hub-title h1').dblclick()
    page.locator('.hub-title input').fill('重命名验证')
    page.locator('.hub-title input').press('Enter')
    expect(page.locator('.hub-title h1')).to_have_text('重命名验证')
    with job.exclusive():
        page.reload()
        expect(page.locator('.hub-title h1')).to_have_text('重命名验证')
        expect(page.get_by_text("外部任务，请在启动它的终端停止。")).to_be_visible()
        expect(page.get_by_role("button", name="停止", exact=True)).to_have_count(0)
        assert page.request.post(base + "/api/stop", data={"job": job.root.name}).status == 409
        assert job.running_pid == os.getpid()
    page.reload()
    page.locator(".tabs").get_by_text("镜头", exact=True).click()
    expect(page.locator(".shot-detail h2")).to_have_text("镜头 1")
    dialog = page.get_by_role("dialog")
    for _ in range(2):
        page.get_by_role("button", name="重做此镜头", exact=True).click()
        expect(dialog.locator(".plan-list").first).to_contain_text("镜头 1")
        dialog.get_by_text("开始重建", exact=True).click()
        expect(dialog.get_by_role("alert")).to_contain_text("Missing gateway settings")
        dialog.get_by_text("取消", exact=True).click()
        assert job.final_video_path.read_bytes() == b"final"
        assert not (job.root / "archive").exists()
    page.locator(".tabs").get_by_text("成片", exact=True).click()
    expect(page.locator(".final-player")).to_be_visible()
    assert not errors, errors
    page.close()


def main():
    with TemporaryDirectory() as tmp, sync_playwright() as playwright:
        root = Path(tmp)
        for folder in ("src", "web/dist", "web/server"):
            shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("web/server.mjs", "web/src/catalog.json"):
            (root / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / name, root / name)
        job = make_job(root / "outputs")
        env = {k: v for k, v in os.environ.items() if not k.startswith("WORLDMAX_") and k != "PYTHONPATH"}
        env.update(PYTHONPATH=str(root / "src"), WORLDMAX_WEB_PORT="0", WORLDMAX_PYTHON=sys.executable, WORLDMAX_CHROMIUM="/missing")
        browser = playwright.chromium.launch(executable_path=os.getenv("WORLDMAX_CHROMIUM") or None)
        with subprocess.Popen(["node", "web/server.mjs"], cwd=root, env=env,
                              stdout=subprocess.PIPE, text=True) as server:
            try:
                check(browser, server.stdout.readline().split()[2], job)
            finally:
                server.terminate()
                browser.close()
    print("Offline rebuild checks passed")


if __name__ == "__main__":
    main()
