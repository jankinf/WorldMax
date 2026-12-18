"""Offline browser checks for the built workspace. Run after npm --prefix web run build."""

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
sys.path.insert(0, str(WEB.parent))
from worldmax.core.workflow import web_contract  # noqa: E402

URL = "http://worldmax.test/"
CONFIG = {
    "catalog": json.loads((WEB / "src/catalog.json").read_text(encoding="utf-8")),
    "config": {}, "overridden": [], "default_coder_backend": "codex", "default_coder_auth": "api",
    "repo_root": "/demo", "python": "python", "video_backend": "api",
}
CONFIG["catalog"]["workflow"] = web_contract()
EVENTS = [
    {"time": "2026-12-17T09:00:00.000Z", "run_id": "run-1", "event": "stage.done",
     "stage": "script", "elapsed_ms": 1200},
    {"time": "2026-12-17T09:01:00.000Z", "run_id": "run-1", "event": "clip.attempt",
     "stage": "video", "shot": 1, "attempt": 2},
    {"time": "2026-12-17T09:02:00.000Z", "run_id": "run-1", "event": "stage.failed",
     "stage": "video", "error": "RuntimeError",
     "frames": [{"file": "core/job.py", "line": 12, "function": "mark"}]},
]

JOB = {
    "id": "demo", "title": "世界", "idea": "Demo", "params": {"shots": 3, "shots_limit": 1},
    "stages": {"script": {"finished": "yes", "beats": 3, "characters": 1},
               "video": {"schedule": {"levels": [[0], [1]], "boundaries": [
                   {"before": 0, "after": 1, "mode": "serial", "score": 0.8, "shared": ["编辑"]}]}}},
}
DETAIL = {
    "id": JOB["id"], "meta": JOB, "log": ["保存", "Edit · 原始日志"],
    "chain": {"script": {"title": "世界", "globalCharacters": [], "globalLocations": [], "stylePrompt": "编辑"},
              "plots": [], "relationships": []},
    "screenplay": {"title": "世界", "scenes": [{"plotId": 1, "sceneHeading": "场景", "dialogues": [],
                                             "actionBlock": "动作", "synopsis": "梗概"}]},
    "shots": [{"idx": i, "plotId": 1, "location": "Studio", "shotSize": "wide", "cameraMove": "static",
               "ffDesc": "参考帧", "files": {}} for i in range(2)],
    "assets": {"locations": [], "props": [], "characters": [
        {"name": "编辑", "front": "front.png", "closeup": "close.png", "description": "角色"}]},
}


def workspace(browser, locale, width, jobs):
    page = browser.new_page(locale=locale, viewport={"width": width, "height": 844})
    page.set_default_timeout(5000)
    failures, writes = [], []
    page.on("pageerror", lambda error: failures.append(str(error)))

    def respond(route):
        request = route.request
        path = urlsplit(request.url).path
        if request.method != "GET":
            writes.append((request.method, path))
            if path in ("/api/rebuild/plan", "/api/rebuild"):
                route.fulfill(json={
                    "revision": "fixture", "action": {"type": "shots", "shots": [1]}, "keep": ["世界", "资产库"],
                    "stages": [{"stage": "shots", "shots": [1]}],
                    "counts": {"shots_restaged": 1, "image_calls": 1, "video_clips": 1},
                })
            else:
                route.fulfill(status=409, json={"error": "the job is running; stop it before editing"})
        elif path == "/api/config":
            route.fulfill(json=CONFIG)
        elif path == "/api/job/events":
            query = parse_qs(urlsplit(request.url).query)
            events = EVENTS
            if query.get("stage"):
                events = [row for row in events if row.get("stage") == query["stage"][0]]
            if query.get("shot"):
                events = [row for row in events if str(row.get("shot")) == query["shot"][0]]
            route.fulfill(json={"runs": [{"run_id": "run-1", "operation": "generate",
                                          "count": len(EVENTS), "started": EVENTS[0]["time"],
                                          "ended": EVENTS[-1]["time"]}],
                                "events": events, "truncated": False})
        elif path == "/api/jobs":
            route.fulfill(json={"jobs": jobs})
        elif path == "/api/job":
            route.fulfill(json=DETAIL)
        elif path == "/api/events":
            route.fulfill(status=204)
        elif path == "/api/artifact":
            route.fulfill(status=404)
        else:
            asset = WEB / "dist" / (path.lstrip("/") or "index.html")
            if asset.is_file() and asset.resolve().is_relative_to(WEB / "dist"):
                route.fulfill(path=asset)
            elif path.startswith("/api/"):
                route.abort()
            else:
                # Client routes such as /job/<id>/<tab> fall back to index.html.
                route.fulfill(path=WEB / "dist" / "index.html")

    page.route("**/*", respond)
    page.goto(URL)
    return page, failures, writes


def fits(locator):
    expect(locator).to_be_visible()
    assert locator.evaluate("el => el.scrollWidth <= el.clientWidth + 1"), str(locator)


def check_new_project(browser):
    page, failures, writes = workspace(browser, "zh-CN", 390, [])
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    page.evaluate("localStorage.setItem('worldmax-new-project', JSON.stringify({video_backend: 'local'}))")
    page.locator(".welcome button").click()
    dialog = page.get_by_role("dialog")
    dialog.locator("summary").click()
    expect(dialog.locator("details select")).to_have_value("api")
    expect(dialog.locator('input[type=range]').last).to_have_attribute("max", "32")
    dialog.locator('input[type=number]').fill("1")
    expect(dialog.locator(".estimate")).to_contain_text("0:10")
    keyword = dialog.locator('input[placeholder*="逗号"]')
    keyword.press_sequentially("abc,def")
    expect(keyword).to_have_value("abc,def")
    assert page.evaluate("JSON.parse(localStorage.getItem('worldmax-new-project')).keywords") == ["abc", "def"]
    dialog.locator("summary").click()
    dialog.locator("textarea").first.fill("世界 · Keep {count}")
    dialog.get_by_label("界面语言").select_option("en")
    expect(dialog.locator("textarea").first).to_have_value("世界 · Keep {count}")
    expect(dialog.get_by_role("heading")).to_have_text("New video")
    expect(dialog.locator(".style-card").first).to_contain_text("Cinematic realism")
    fits(dialog)
    dialog.get_by_text("Structured JSON", exact=True).click()
    dialog.locator("textarea").fill("{}")
    expect(dialog.locator(".form-error")).to_contain_text("plotChain and screenplay")
    dialog.get_by_label("Interface language").select_option("zh-CN")
    expect(dialog.locator(".form-error")).to_contain_text("需要 plotChain")
    expect(dialog.locator("textarea")).to_have_value("{}")
    dialog.get_by_label("界面语言").select_option("en")
    page.reload()
    expect(page).to_have_title("WorldMax · One world, one film")
    expect(page.locator("html")).to_have_attribute("lang", "en")
    page.get_by_role("button", name="Toggle sidebar").click()
    page.get_by_role("button", name="Settings").click()
    dialog.locator("input[type=password]").first.fill("unsaved")
    dialog.get_by_label("Interface language").select_option("zh-CN")
    expect(dialog.locator("input[type=password]").first).to_have_value("unsaved")
    fits(dialog)
    dialog.get_by_role("button", name="关闭", exact=True).first.click()
    page.add_init_script("Object.defineProperty(window, 'localStorage', {get() {throw new Error('blocked')}})")
    page.reload()
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    page.locator(".topbar select").select_option("en")
    expect(page.locator("html")).to_have_attribute("lang", "en")
    assert not failures and not writes, (failures, writes)
    page.close()


def check_job(browser, width):
    page, failures, writes = workspace(browser, "en-US", width, [JOB])
    picker = page.locator(".topbar select")
    expect(picker).to_have_value("en")
    fits(page.locator(".topbar"))
    expect(page.locator("h1")).to_have_text("世界")
    expect(page.locator(".timeline button").first).to_have_attribute("title", re.compile("Plot chain"))
    tabs = page.locator(".tabs")
    expect(page.locator(".timeline button").first).to_contain_text("1 character")
    page.locator(".artifact-head button").click()
    prompt = page.locator(".edit-form textarea").nth(2)
    expect(prompt).to_have_value("编辑")
    prompt.fill("世界 · {name} · prompt")
    picker.select_option("zh-CN")
    expect(prompt).to_have_value("世界 · {name} · prompt")
    picker.select_option("en")
    page.get_by_role("button", name="Cancel", exact=True).click()
    tabs.get_by_text("Screenplay", exact=True).click()
    expect(page).to_have_url(re.compile(r"/job/demo/screenplay$"))
    page.go_back()
    expect(tabs.locator(".is-selected")).to_have_text("Plot chain")
    expect(page).to_have_url(re.compile(r"/job/demo/plot$"))
    page.go_forward()
    expect(tabs.locator(".is-selected")).to_have_text("Screenplay")
    expect(page).to_have_url(re.compile(r"/job/demo/screenplay$"))
    page.get_by_role("button", name="Edit", exact=True).click()
    field = page.locator(".edit-form input").first
    field.fill("保存 · untouched")
    picker.select_option("zh-CN")
    expect(tabs.locator(".is-selected")).to_have_text("剧本")
    expect(field).to_have_value("保存 · untouched")
    expect(page.locator("h1")).to_have_text("世界")
    assert not writes, writes
    page.get_by_role("button", name="保存", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("请先停止运行")
    picker.select_option("en")
    expect(page.get_by_role("alert")).to_contain_text("stop it before editing")
    expect(field).to_have_value("保存 · untouched")
    tabs.get_by_text("Storyboard", exact=True).click()
    page.locator(".artifact-head button").click()
    frame = page.locator(".edit-form textarea").first
    frame.fill("Frame 1 · 参考帧")
    picker.select_option("zh-CN")
    expect(frame).to_have_value("Frame 1 · 参考帧")
    expect(page.get_by_title("上移").first).to_be_disabled()
    picker.select_option("en")
    expect(page.get_by_title("Move up").first).to_be_disabled()
    page.get_by_role("button", name="Cancel", exact=True).click()
    tabs.get_by_text("Shots", exact=True).click()
    page.locator(".shot-picker button").last.click()
    expect(page.get_by_label("Video schedule")).to_contain_text("Sequential")
    picker.select_option("zh-CN")
    expect(page.get_by_label("视频调度")).to_contain_text("串行")
    expect(page.locator(".shot-detail h2")).to_have_text("镜头 2")
    expect(page.locator(".shot-media img, .shot-media video")).to_have_count(0)
    fits(page.locator(".content"))
    page.get_by_role("button", name="重做此镜头", exact=True).click()
    plan = page.get_by_role("dialog")
    expect(plan).to_contain_text("重做 1 个受影响镜头")
    plan.get_by_label("界面语言").select_option("en")
    expect(plan).to_contain_text("1 shot to restage")
    expect(plan.locator(".is-keep")).to_contain_text("Assets")
    plan.get_by_role("button", name="Start rebuild", exact=True).click()
    expect(plan).to_have_count(0)
    picker.select_option("zh-CN")
    page.get_by_role("button", name="重做此镜头", exact=True).click()
    expect(plan.get_by_text("开始重建", exact=True)).to_be_enabled()
    plan.get_by_text("取消", exact=True).click()
    picker.select_option("zh-CN")
    tabs.get_by_text("资产库", exact=True).click()
    page.locator(".asset-pair button").first.click()
    dialog = page.get_by_role("dialog")
    dialog.locator("input[type=file]").set_input_files({
        "name": "preview.png", "mimeType": "image/png", "buffer": (WEB.parent / "docs/images/workspace.png").read_bytes(),
    })
    expect(dialog.locator(".asset-preview img")).to_have_attribute("src", re.compile("^data:image/png"))
    dialog.locator("textarea").fill("角色 · draft")
    dialog.get_by_label("界面语言").select_option("en")
    expect(dialog.locator("textarea")).to_have_value("角色 · draft")
    expect(dialog.locator("h2")).to_have_text("编辑")
    expect(dialog).to_contain_text("Portrait")
    fits(dialog)
    dialog.get_by_role("button", name="Close").click()
    tabs.get_by_text("Run log").click()
    expect(page.locator(".log-view")).to_have_text("\n".join(DETAIL["log"]))
    expect(page.locator(".event-panel")).to_contain_text("stage.failed")

    tabs.get_by_text("Canvas", exact=True).click()
    expect(page.locator(".canvas-node")).to_have_count(8 + 3 * len(DETAIL["shots"]))
    expect(page.locator(".canvas-edge.is-anchor")).to_have_count(1)
    expect(page.locator(".canvas-legend")).to_contain_text("Anchor chain")
    fits(page.locator(".content"))
    # Clicking a node narrows the event panel to that exact stage and shot.
    page.locator(".canvas-node").filter(has_text="#1 · video").click(force=True)
    expect(page.locator(".event-panel")).to_contain_text("clip.attempt")
    expect(page.locator(".event-panel")).not_to_contain_text("stage.failed")
    expect(page.locator(".event-panel select").nth(1)).to_have_value("video")
    expect(page.locator(".event-panel select").nth(2)).to_have_value("1")
    # Drag a marquee in select mode; the toolbar offers the scoped rebuild.
    page.get_by_role("button", name="Select", exact=True).click()
    box = page.locator(".canvas-viewport").bounding_box()
    page.mouse.move(box["x"] + 12, box["y"] + 12)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] - 12, box["y"] + box["height"] - 12)
    page.mouse.up()
    expect(page.locator(".canvas-count")).to_contain_text("nodes selected")
    expect(page.locator(".canvas-rebuild")).to_be_visible()
    expect(page).to_have_url(re.compile(r"/job/demo/canvas$"))
    # A deep link survives a full page load.
    page.goto(URL + "job/demo/storyboard")
    expect(tabs.locator(".is-selected")).to_have_text("Storyboard")
    expect(page).to_have_url(re.compile(r"/job/demo/storyboard$"))
    expect(page.locator("h1")).to_have_text("世界")
    assert not failures and writes == [("POST", path) for path in (
        "/api/edit", "/api/rebuild/plan", "/api/rebuild", "/api/rebuild/plan")], (failures, writes)
    page.close()


if __name__ == "__main__":
    assert (WEB / "dist/index.html").is_file(), "Build web/dist first"
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(executable_path=os.getenv("WORLDMAX_CHROMIUM") or None)
        check_new_project(chromium)
        for viewport in (1366, 390):
            check_job(chromium, viewport)
        chromium.close()
    print("Workspace language checks passed")
