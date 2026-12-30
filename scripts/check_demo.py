"""Optional Playwright smoke test for a running local demo with a disposable store."""

import argparse
import json
import re
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
JOURNEY = json.loads((ROOT / "fixtures/journey.json").read_text(encoding="utf-8"))
# The v0.3 student UI asks for a free response in 04 and skips the
# apology offer in the eraser story. The original API replay stays intact.
STEPS = []
for step in JOURNEY["events"]:
    state = step["fromState"]
    if state == "23":
        continue
    body = step["body"]
    kind, value = (
        ("text", "얼굴이 뜨거웠어") if state == "04" else (body["type"], body["value"])
    )
    STEPS.append((state, kind, value, "24" if state == "16" else step["expectedState"]))

FACES = {
    "02": "smile",
    "03A": "listen",
    "08A": "neutral",
    "29": "cheer",
    "30": "calm",
    "28": "worry",
}


def check_view(page: Page, view, state):
    assert view["stateId"] == state, (state, view["stateId"])
    expect(page.locator("#caption")).to_have_text(view["caption"])
    image = page.locator("#expression")
    expect(image).to_be_visible()
    if state in FACES:
        expect(image).to_have_attribute(
            "src", re.compile(rf"/faces/{FACES[state]}\.png$")
        )
    page.wait_for_function("""() => {
        const image = document.querySelector('#expression');
        return image.complete && image.naturalWidth > 0;
    }""")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), state
    viewport = page.viewport_size
    width, height = viewport["width"], viewport["height"]
    caption = page.locator("#caption").bounding_box()
    assert abs(caption["x"] + caption["width"] / 2 - width / 2) < 2, state
    assert 0 <= height - caption["y"] - caption["height"] < height * 0.1, state
    if view["acceptsText"]:
        submit = page.locator("#submit").bounding_box()
        assert submit["width"] >= 130 and submit["height"] >= 44, state
        assert abs(submit["x"] + submit["width"] / 2 - width / 2) < 2, state
        center_y = submit["y"] + submit["height"] / 2
        assert abs(center_y - height / 2) < height * 0.16, state


def start(page: Page, action):
    with page.expect_response(lambda r: r.url.endswith("/api/v1/sessions")) as info:
        action()
    response = info.value
    assert response.status == 201
    assert response.request.post_data_json == {
        "nickname": "친구",
        "dialogueVersion": "0.3",
    }
    view = response.json()
    check_view(page, view, "02")
    expect(page.locator("#answer")).to_be_hidden()
    expect(page.locator('#choices [data-id="journey"]')).to_be_visible()
    return view


def send(page: Page, value, state, kind="choice"):
    with page.expect_response(lambda r: r.url.endswith("/events")) as info:
        if kind == "text":
            page.locator("#answer").fill(value)
            page.locator("#submit").click()
        else:
            container = "controls" if kind == "control" else "choices"
            page.locator(f'#{container} [data-id="{value}"]').click()
    response = info.value
    sent = response.request.post_data_json
    assert (sent["type"], sent["value"]) == (kind, value)
    if state is None:
        assert response.status == 204
        expect(page.locator("#restart")).to_be_visible()
        expect(page.locator("#answer")).to_have_value("")
        return None
    assert response.status == 200, (value, response.status)
    view = response.json()
    check_view(page, view, state)
    return view


def check_demo(page: Page, url: str):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console",
        lambda message: (
            errors.append(message.text) if message.type == "error" else None
        ),
    )
    page.set_default_timeout(5000)
    initial = start(page, lambda: page.goto(url))
    view = start(page, page.reload)
    assert view["sessionId"] != initial["sessionId"]
    for revision, (state, kind, value, target) in enumerate(STEPS, 1):
        assert view["stateId"] == state
        view = send(page, value, target, kind)
        if view is not None:
            assert view["revision"] == revision
            if view["stateId"] == "29":
                assert view["saveStatus"] == "saved"

    home = start(page, page.locator("#restart").click)
    send(page, "pause", "30", "control")
    resumed = send(page, "resume", "02")
    assert resumed["caption"] == home["caption"]
    send(page, "help", "28", "control")
    send(page, "yes", "28")
    expect(page.locator("#caption")).to_contain_text("이 화면을 선생님께")
    send(page, "next", "02")
    send(page, "regulate", "18", "control")
    send(page, "breathe", "19")
    expect(page.locator("#breath")).to_be_visible()
    send(page, "done", "22")
    send(page, "small", "02")
    send(page, "regulate", "18", "control")
    send(page, "count", "20")
    send(page, "numbers", "20")
    page.locator("#count").click()
    expect(page.locator("#count")).to_have_text("1")
    send(page, "done", "22")
    send(page, "small", "02")
    send(page, "games", "02")
    send(page, "duel", "02")
    send(page, "afraid", "02")
    send(page, "upset", "02")
    send(page, "약속한 친구가 안 와서", "02", "text")
    send(page, "back", "02")
    send(page, "finish", None)
    start(page, page.locator("#restart").click)
    for _, kind, value, target in STEPS:
        view = send(page, value, target, kind)
        if view["stateId"] == "06":
            break
    send(page, "more", "07")
    expect(page.locator("#choices button")).to_have_count(9)
    send(page, "pause", "30", "control")
    send(page, "finish", None)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--chromium", help="Path to an installed Chromium executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=args.chromium)
        for width, height in [(1280, 720), (375, 812), (320, 568), (568, 320)]:
            page = browser.new_page(viewport={"width": width, "height": height})
            try:
                check_demo(page, f"http://127.0.0.1:{args.port}/")
                print(
                    f"{width}×{height} OK — auto-start, journey, faces, layout, restart, pause, help, games"
                )
            finally:
                page.close()
        browser.close()


if __name__ == "__main__":
    main()
