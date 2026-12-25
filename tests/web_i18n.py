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
    "profiles": {
        "gateways": [{"id": "gw_main", "name": "内部网关", "base_url": "https://gw.invalid/v1",
                      "text_model": "text", "image_model": "image", "has_api_key": True}],
        "agents": [
            {"id": "ag_codex", "name": "Codex 内部", "backend": "codex", "auth": "api",
             "gateway_id": "gw_main", "model": "coder-a"},
            {"id": "ag_claude", "name": "Claude 主力", "backend": "claude", "auth": "subscription",
             "gateway_id": "", "model": ""},
        ],
        "videos": [
            {"id": "vd_api", "name": "云端视频 A", "backend": "api", "gateway_id": "", "model": "video-a",
             "reference": "reference", "resolution": "", "h3_base_url": "http://127.0.0.1:30053",
             "h3_model": "", "h3_steps": 24, "h3_media": "inline", "model_root": "",
             "text_device": "cuda:1", "generation_device": "cuda:0", "keep_steps": 5, "seed": 42,
             "has_api_key": False},
            {"id": "vd_h3", "name": "H3-u421", "backend": "h3", "gateway_id": "", "model": "",
             "reference": "reference", "resolution": "", "h3_base_url": "http://127.0.0.1:30053",
             "h3_model": "/models/h3", "h3_steps": 24, "h3_media": "inline", "model_root": "",
             "text_device": "cuda:1", "generation_device": "cuda:0", "keep_steps": 5, "seed": 42,
             "has_api_key": False},
        ],
        "defaults": {"gateway_id": "gw_main", "agent_id": "ag_codex", "video_id": "vd_api"},
    },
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


def workspace(browser, locale, width, jobs, on_write=None):
    page = browser.new_page(locale=locale, viewport={"width": width, "height": 844})
    page.set_default_timeout(5000)
    failures, writes = [], []
    page.on("pageerror", lambda error: failures.append(str(error)))

    def respond(route):
        request = route.request
        path = urlsplit(request.url).path
        if request.method != "GET":
            writes.append((request.method, path))
            if on_write and on_write(route, request, path):
                return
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
        elif path == "/api/diagnostics":
            route.fulfill(json={"run_id": "demo", "operation": "resume", "status": "failed", "elapsed_ms": 4300,
                                "counts": {"task.created": 2}, "stage_ms": {"video": 4000},
                                "first_error": {"stage": "video", "shot": 1, "error": "TimeoutError"}})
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


def open_settings(page):
    page.locator(".rail-trigger").click()
    page.locator(".rail-popover button").first.click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    return dialog


def close_dialog(page, dialog):
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)


def set_lang(page, value):
    dialog = open_settings(page)
    dialog.locator(".settings-control select").first.select_option(value)
    close_dialog(page, dialog)


def check_default_duration(browser):
    original = CONFIG["catalog"]["workflow"]
    try:
        CONFIG["catalog"]["workflow"] = web_contract(5)
        page, failures, writes = workspace(browser, "en", 1366, [])
        page.locator(".welcome button").click()
        options = page.get_by_role("dialog").locator("select:has(option[value='15'])")
        expect(options).to_have_value("5")
        expect(options.locator("option")).to_have_text(["5 seconds (default)", "10 seconds", "15 seconds"])
        assert not failures and not writes
        page.close()
    finally:
        CONFIG["catalog"]["workflow"] = original


def check_new_project(browser):
    page, failures, writes = workspace(browser, "zh-CN", 1366, [])
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    page.evaluate("localStorage.setItem('worldmax-new-project', JSON.stringify({video_backend: 'local'}))")
    page.locator(".welcome button").click()
    dialog = page.get_by_role("dialog")
    dialog.locator("summary").click()
    expect(dialog.locator("details select").first).to_have_value("api")
    expect(dialog.locator("details select").nth(1)).to_have_value("vd_api")
    expect(dialog.locator("details select").nth(2)).to_have_value("ag_codex")
    dialog.locator("details select").nth(1).select_option("vd_h3")
    expect(dialog.locator("details select").first).to_have_value("h3")
    dialog.locator("details select").nth(2).select_option("ag_claude")
    expect(dialog.locator('input[type=range]').last).to_have_attribute("max", "32")
    dialog.locator('input[type=number]').fill("1")
    expect(dialog.locator(".estimate")).to_contain_text("0:10")
    keyword = dialog.locator('input[placeholder*="逗号"]')
    keyword.press_sequentially("abc,def")
    expect(keyword).to_have_value("abc,def")
    draft = page.evaluate("JSON.parse(localStorage.getItem('worldmax-new-project'))")
    assert draft["keywords"] == ["abc", "def"]
    assert (draft["gateway_id"], draft["agent_id"], draft["video_id"]) == ("gw_main", "ag_claude", "vd_h3")
    dialog.locator("summary").click()
    dialog.locator("textarea").first.fill("世界 · Keep {count}")
    dialog.get_by_role("button", name="取消", exact=True).click()
    expect(dialog).to_have_count(0)
    set_lang(page, "en")
    expect(page).to_have_title("WorldMax · One world, one film")
    page.locator(".welcome button").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading")).to_have_text("New video")
    expect(dialog.locator('input[type=number]').first).to_have_value("1")
    expect(dialog.locator(".style-card").first).to_contain_text("Cinematic realism")
    fits(dialog)
    dialog.get_by_text("Structured JSON", exact=True).click()
    dialog.locator("textarea").fill("{}")
    expect(dialog.locator(".form-error")).to_contain_text("plotChain and screenplay")
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    expect(dialog).to_have_count(0)
    set_lang(page, "zh-CN")
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    page.locator(".welcome button").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_text("结构化 JSON", exact=True).click()
    dialog.locator("textarea").fill("{}")
    expect(dialog.locator(".form-error")).to_contain_text("需要 plotChain")
    dialog.get_by_role("button", name="取消", exact=True).click()
    expect(dialog).to_have_count(0)
    set_lang(page, "en")
    page.reload()
    expect(page).to_have_title("WorldMax · One world, one film")
    expect(page.locator("html")).to_have_attribute("lang", "en")
    dialog = open_settings(page)
    dialog.locator("input[type=password]").first.fill("unsaved")
    dialog.get_by_label("Interface language").select_option("zh-CN")
    expect(dialog.locator("input[type=password]").first).to_have_value("unsaved")
    fits(dialog)
    close_dialog(page, dialog)
    page.add_init_script("Object.defineProperty(window, 'localStorage', {get() {throw new Error('blocked')}})")
    page.reload()
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    set_lang(page, "en")
    expect(page.locator("html")).to_have_attribute("lang", "en")
    assert not failures and not writes, (failures, writes)
    page.close()


def check_viewer(browser):
    page, failures, writes = workspace(browser, 'zh-CN', 1800, [JOB])
    shots = [dict(s, files={'reference': f'{i}.png', 'video': f'{i}.mp4'})
             for i, s in enumerate(DETAIL['shots'])]
    page.route('**/api/job?id=*', lambda route: route.fulfill(json=dict(DETAIL, shots=shots)))
    page.route('**/api/artifact?*png*', lambda route: route.fulfill(path=WEB.parent / 'docs/images/workspace.png'))
    page.goto(URL + 'job/demo/canvas')
    expect(page.locator('.canvas-tools output')).to_have_text('100%')
    node = page.locator('.canvas-node[data-stage="references"][data-shot="0"]')
    node.locator('.node-bar').click()
    expect(page.locator('.graph-inspector')).to_be_visible()
    node.locator('.node-media').click()
    viewer = page.locator('.media-viewer')
    expect(viewer.locator('img')).to_be_visible()
    page.keyboard.press('ArrowRight')
    expect(viewer.locator('strong')).to_contain_text('#2')
    page.keyboard.press('Escape')
    expect(viewer).to_have_count(0)
    expect(page.locator('.graph-inspector')).to_be_visible()
    expect(page.locator('.canvas-node.is-selected')).to_have_count(1)
    page.go_forward()
    expect(viewer.locator('strong')).to_contain_text('#2')
    page.reload()
    expect(viewer.locator('strong')).to_contain_text('#2')
    page.go_back()
    expect(viewer).to_have_count(0)
    assert not failures and not writes, (failures, writes)
    page.close()


def check_compact_rail(browser):
    page, failures, writes = workspace(browser, "zh-CN", 390, [JOB])
    expect(page).to_have_url(URL)
    page.locator('.job-card-open').click()
    expect(page).to_have_url(URL + 'job/demo/canvas')
    page.locator('.rail-new').click()
    expect(page).to_have_url(URL + 'job/demo/canvas?dialog=new')
    page.go_back()
    expect(page.get_by_role('dialog')).to_be_hidden()
    page.go_forward()
    expect(page.get_by_role('dialog')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page).to_have_url(URL + 'job/demo/canvas')
    page.locator('.rail-logo').click()
    expect(page).to_have_url(URL)
    page.reload()
    page.locator('.hub-search input').fill('不存在')
    expect(page.locator('.job-card-open')).to_have_count(0)
    page.locator('.hub-search input').fill('')
    page.locator('.hub-resume').click()
    for width in (390, 1366):
        page.set_viewport_size({'width': width, 'height': 844})
        expect(page.locator('.canvas-viewport')).to_be_visible()
        expect(page.locator('.sidebar')).to_be_hidden()
        assert page.locator('.rail-logo').evaluate('img => img.naturalWidth > 0')
        trigger = page.locator('.rail-trigger')
        trigger.click()
        popup = page.locator('.rail-popover')
        expect(popup).to_be_visible()
        assert popup.bounding_box()['x'] > trigger.bounding_box()['x'] + trigger.bounding_box()['width']
        page.keyboard.press('Escape')
        expect(popup).to_have_count(0)
        page.locator('.sidebar-toggle').click()
        expect(page).to_have_url(URL + 'job/demo/canvas?panel=jobs')
        expect(page.locator('.job-drawer')).to_be_visible()
        page.keyboard.press('Escape')
        expect(page).to_have_url(URL + 'job/demo/canvas')
        page.locator('.sidebar-toggle').click()
        page.locator('.project-open').first.click()
        expect(page.locator('.sidebar')).to_be_hidden()
    assert not failures and not writes, (failures, writes)
    page.close()


def check_job(browser, width):
    page, failures, writes = workspace(browser, "en-US", width, [JOB])
    page.goto(URL + 'job/demo/plot')
    expect(page.locator("html")).to_have_attribute("lang", "en")
    fits(page.locator(".topbar"))
    expect(page.locator("h1")).to_have_text("世界")
    page.locator('.stage-toggle').click()
    expect(page.locator(".timeline button").first).to_have_attribute("title", re.compile("Plot chain"))
    tabs = page.locator(".tabs")
    expect(page.locator(".timeline button").first).to_contain_text("1 character")
    page.locator(".artifact-head button").click()
    prompt = page.locator(".edit-form textarea").nth(2)
    expect(prompt).to_have_value("编辑")
    prompt.fill("世界 · {name} · prompt")
    set_lang(page, "zh-CN")
    expect(prompt).to_have_value("世界 · {name} · prompt")
    set_lang(page, "en")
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
    set_lang(page, "zh-CN")
    expect(tabs.locator(".is-selected")).to_have_text("剧本")
    expect(field).to_have_value("保存 · untouched")
    expect(page.locator("h1")).to_have_text("世界")
    assert not writes, writes
    page.get_by_role("button", name="保存", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("请先停止运行")
    set_lang(page, "en")
    expect(page.get_by_role("alert")).to_contain_text("stop it before editing")
    expect(field).to_have_value("保存 · untouched")
    tabs.get_by_text("Storyboard", exact=True).click()
    page.locator(".artifact-head button").click()
    frame = page.locator(".edit-form textarea").first
    frame.fill("Frame 1 · 参考帧")
    set_lang(page, "zh-CN")
    expect(frame).to_have_value("Frame 1 · 参考帧")
    expect(page.get_by_title("上移").first).to_be_disabled()
    set_lang(page, "en")
    expect(page.get_by_title("Move up").first).to_be_disabled()
    page.get_by_role("button", name="Cancel", exact=True).click()
    tabs.get_by_text("Shots", exact=True).click()
    page.locator(".shot-picker button").last.click()
    expect(page.get_by_label("Video schedule")).to_contain_text("Sequential")
    set_lang(page, "zh-CN")
    expect(page.get_by_label("视频调度")).to_contain_text("串行")
    expect(page.locator(".shot-detail h2")).to_have_text("镜头 2")
    expect(page.locator(".shot-media img, .shot-media video")).to_have_count(0)
    fits(page.locator(".content"))
    page.get_by_role("button", name="重做此镜头", exact=True).click()
    plan = page.get_by_role("dialog")
    expect(plan).to_contain_text("重做 1 个受影响镜头")
    plan.get_by_text("取消", exact=True).click()
    expect(plan).to_have_count(0)
    set_lang(page, "en")
    page.get_by_role("button", name="Rebuild shot", exact=True).click()
    expect(plan).to_contain_text("1 shot to restage")
    expect(plan.locator(".is-keep")).to_contain_text("Assets")
    plan.get_by_role("button", name="Start rebuild", exact=True).click()
    expect(plan).to_have_count(0)
    set_lang(page, "zh-CN")
    page.get_by_role("button", name="重做此镜头", exact=True).click()
    expect(plan.get_by_text("开始重建", exact=True)).to_be_enabled()
    plan.get_by_text("取消", exact=True).click()
    expect(plan).to_have_count(0)
    set_lang(page, "en")
    tabs.get_by_text("Assets", exact=True).click()
    page.locator(".asset-pair button").first.click()
    dialog = page.get_by_role("dialog")
    dialog.locator("input[type=file]").set_input_files({
        "name": "preview.png", "mimeType": "image/png", "buffer": (WEB.parent / "docs/images/workspace.png").read_bytes(),
    })
    expect(dialog.locator(".asset-preview img")).to_have_attribute("src", re.compile("^data:image/png"))
    dialog.locator("textarea").fill("角色 · draft")
    expect(dialog.locator("textarea")).to_have_value("角色 · draft")
    expect(dialog.locator("h2")).to_have_text("编辑")
    expect(dialog).to_contain_text("Portrait")
    fits(dialog)
    dialog.get_by_role("button", name="Close").click()
    tabs.get_by_text("Run log").click()
    summary = page.locator(".run-summary")
    expect(summary).to_contain_text("Latest operation")
    expect(summary).to_contain_text("Shot 2")
    expect(summary).to_contain_text("4.3 s")
    fits(summary)
    set_lang(page, "zh-CN")
    expect(summary).to_contain_text("最近一次执行")
    expect(summary).to_contain_text("首个错误")
    fits(summary)
    set_lang(page, "en")
    expect(page.locator(".log-view")).to_have_text("\n".join(DETAIL["log"]))
    expect(page.locator(".event-panel")).to_contain_text("stage.failed")

    tabs.get_by_text("Canvas", exact=True).click()
    expect(page.locator(".canvas-node")).to_have_count(8 + 3 * len(DETAIL["shots"]))
    zoom = page.locator('.canvas-tools output')
    expect(zoom).to_have_text('100%')
    page.locator('.canvas-tools button[aria-label="+"]').click()
    expect(zoom).to_have_text('120%')
    page.locator('.canvas-tools button').nth(3).click()
    expect(zoom).to_have_text('100%')
    expect(page.locator(".canvas-edge.is-anchor")).to_have_count(1)
    expect(page.locator(".canvas-legend")).to_contain_text("Anchor chain")
    fits(page.locator(".content"))
    # Clicking a node narrows the event panel to that exact stage and shot.
    viewport = page.locator(".canvas-viewport")
    assert viewport.bounding_box()["height"] >= page.viewport_size["height"] * 0.85
    expect(page.locator(".graph-inspector")).to_have_count(0)
    page.get_by_role('button', name='Fit view', exact=True).click()
    page.locator('.canvas-node[data-stage="video"][data-shot="1"]').click()
    expect(page.locator(".graph-inspector")).to_be_visible()
    # The graph and its inspector must follow the workspace, not force dark mode.
    page.emulate_media(reduced_motion="reduce")
    for theme in ("light", "dark", "light"):
        if page.locator("html").get_attribute("data-theme") != theme:
            page.locator('.rail-trigger').click()
            page.locator('.rail-popover button').last.click()
        expect(page.locator(".canvas-layout")).to_have_css("color-scheme", theme)
        for selector in (".canvas-viewport", ".canvas-tools", ".canvas-minimap", ".graph-inspector", ".canvas-node.is-scope"):
            color = page.locator(selector).first.evaluate("el => getComputedStyle(el).backgroundColor")
            assert (int(re.findall(r"\d+", color)[0]) > 128) == (theme == "light"), (selector, theme, color)
    expect(page.locator(".event-panel")).to_contain_text("clip.attempt")
    expect(page.locator(".event-panel")).not_to_contain_text("stage.failed")
    expect(page.locator(".event-panel select").nth(1)).to_have_value("video")
    expect(page.locator(".event-panel select").nth(2)).to_have_value("1")
    page.keyboard.press("Escape")
    expect(page.locator(".graph-inspector")).to_have_count(0)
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
        "/api/edit", "/api/rebuild/plan", "/api/rebuild/plan", "/api/rebuild", "/api/rebuild/plan")], (failures, writes)
    page.close()


def check_settings_profiles(browser):
    """Settings keeps several gateways, agents and video services and saves them."""
    saved = {}

    def echo_profiles(body):
        profiles = dict(body)
        for section in ("gateways", "videos"):
            rows = []
            for item in body.get(section, []):
                row = {key: value for key, value in item.items() if key != "api_key"}
                row["has_api_key"] = bool(item.get("api_key") or item.get("has_api_key"))
                rows.append(row)
            profiles[section] = rows
        return {**CONFIG, "profiles": profiles}

    def on_write(route, request, path):
        body = json.loads(request.post_data or "{}")
        saved[path] = body
        if path == "/api/config":
            merged = echo_profiles(body["profiles"])
            merged["config"] = {key: value for key, value in body.items() if key != "profiles"}
            route.fulfill(json=merged)
            return True
        return False

    page, failures, writes = workspace(browser, "zh-CN", 1366, [], on_write=on_write)
    dialog = open_settings(page)
    expect(dialog.locator(".settings-nav button")).to_have_text(
        ["通用", "模型网关", "编程智能体", "视频生成", "默认配置", "运行"])
    expect(dialog.locator('[data-profile="gateway"]')).to_have_count(1)
    expect(dialog.locator('[data-profile="agent"]')).to_have_count(2)
    expect(dialog.locator('[data-profile="video"]')).to_have_count(2)
    fits(dialog)

    gateway = dialog.locator('[data-profile="gateway"]').first
    expect(gateway.locator("code")).to_have_text("gw_main")
    gateway.locator(".profile-card-head button").click()
    expect(dialog).to_contain_text("请先更换关联的网关")
    expect(gateway).to_be_visible()

    # A second gateway: the API key goes only to the server, never back into the page.
    dialog.get_by_role("button", name="新增网关").click()
    card = dialog.locator('[data-profile="gateway"]').last
    inputs = card.locator("input")
    inputs.nth(0).fill("外部网关")
    inputs.nth(1).fill("https://other.invalid/v1")
    inputs.nth(2).fill("secret-new")
    inputs.nth(3).fill("text-b")
    inputs.nth(4).fill("image-b")

    # Subscription agents hide the gateway and model fields; API agents show them.
    claude = dialog.locator('[data-profile="agent"]').nth(1)
    expect(claude.locator(".coder-login")).to_be_visible()
    expect(claude.locator("select")).to_have_count(2)
    claude.locator("select").nth(1).select_option("api")
    expect(claude.locator("select")).to_have_count(3)
    expect(claude.locator("input")).to_have_count(2)
    claude.locator("select").nth(1).select_option("subscription")

    # Video services show the fields of their backend only.
    video = dialog.locator('[data-profile="video"]').first
    expect(video.get_by_label("视频模型")).to_have_value("video-a")
    video.get_by_label("视频后端").select_option("h3")
    expect(video.get_by_label("H3 模型路径")).to_have_value("")
    video.get_by_label("H3 模型路径").fill("/models/new-h3")
    expect(video.get_by_label("H3 推理步数")).to_have_value("24")
    expect(video.get_by_label("视频模型")).to_have_count(0)

    dialog.get_by_label("默认视频生成").select_option("vd_h3")
    dialog.get_by_role("button", name="保存", exact=True).click()
    expect(dialog.locator(".save-ok")).to_have_text("已保存")
    sent = saved["/api/config"]["profiles"]
    assert [row["name"] for row in sent["gateways"]] == ["内部网关", "外部网关"]
    assert sent["gateways"][1]["api_key"] == "secret-new" and sent["gateways"][1]["base_url"] == "https://other.invalid/v1"
    assert "api_key" not in sent["gateways"][0] and sent["gateways"][0]["has_api_key"] is True
    assert sent["videos"][0]["backend"] == "h3" and sent["videos"][0]["h3_model"] == "/models/new-h3"
    assert sent["defaults"]["video_id"] == "vd_h3"
    assert set(saved["/api/config"]) == {"coder_repairs", "image_workers", "coding_timeout", "clip_retries", "shot_seconds", "video_workers", "profiles"}
    assert "secret-new" not in json.dumps(sent["gateways"][0])
    expect(dialog.locator('[data-profile="gateway"]')).to_have_count(2)
    fits(dialog)
    assert not failures, failures
    assert writes == [("PUT", "/api/config")], writes
    page.close()


if __name__ == "__main__":
    assert (WEB / "dist/index.html").is_file(), "Build web/dist first"
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(executable_path=os.getenv("WORLDMAX_CHROMIUM") or None)
        check_viewer(chromium)
        check_compact_rail(chromium)
        check_default_duration(chromium)
        check_new_project(chromium)
        check_settings_profiles(chromium)
        check_job(chromium, 1366)
        chromium.close()
    print("Workspace language checks passed")
