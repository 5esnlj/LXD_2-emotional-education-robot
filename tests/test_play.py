from copy import deepcopy
from uuid import uuid4

import pytest

from app.domain.catalog import load
from app.domain.engine import advance
from app.domain.models import Flow
from app.domain.prompts import prompt


def walk(flow, *actions):
    for action in actions:
        kind, value = action if isinstance(action, tuple) else ("choice", action)
        assert prompt(flow).permits(kind, value), (flow.point, action)
        advance(flow, kind, value)


def journey(until):
    flow = Flow("별이")
    for step in load("fixtures/journey.json")["events"]:
        if step["fromState"] == until:
            return flow
        body = step["body"]
        walk(flow, (body["type"], body["value"]))
    raise AssertionError(until)


def test_t08_breathing_pause_and_resume():
    flow = journey("04")
    before = deepcopy(flow.episode)
    walk(flow, ("control", "regulate"), "breathe")
    assert flow.point.state == "19"
    walk(flow, ("control", "pause"))
    assert flow.point.state == "30"
    walk(flow, "resume")
    assert flow.point.state == "19"
    walk(flow, "done")
    assert flow.point.phase == "size"
    walk(flow, "medium")
    assert (flow.point.state, flow.point.mode) == ("04", "self")
    assert flow.episode == before


@pytest.mark.parametrize("mode", ["self", "other"])
@pytest.mark.parametrize(
    "method,option", [("count", "numbers"), ("encourage", "slowly")]
)
def test_t09_interrupted_second_reason(mode, method, option):
    if mode == "other":
        flow = journey("12")
        walk(flow, "yes", "unknown", "unseen")
    else:
        flow = journey("06")
    walk(flow, "sad", "next", "yes", "use", "more")
    walk(flow, "happy", "next", "yes", "use", "done")
    walk(flow, ("text", "만나지 못할까 봐."))
    assert flow.point.state == "11"
    before = deepcopy(flow.feelings)
    assert before[0].reason and not before[1].reason_asked
    question = prompt(flow)
    walk(flow, ("control", "regulate"), method)
    assert not prompt(flow).permits("choice", "done")
    assert not prompt(flow).text
    walk(flow, option)
    assert flow.point.phase == "active"
    assert not prompt(flow).permits("choice", option)
    if method == "encourage":
        walk(flow, ("text", "천천히 해도 괜찮아"))
    else:
        walk(flow, "done")
    walk(flow, "small")
    assert (flow.point.state, flow.point.mode) == ("11", mode)
    assert prompt(flow) == question
    assert flow.feelings == before


def test_t10_changed_feeling_and_retry():
    flow = journey("16")
    before = deepcopy(flow.episode.own)
    walk(flow, "large", "play", "count", "colors", "stop")
    assert (flow.point.state, flow.point.phase) == ("22", "checkFeeling")
    assert not prompt(flow).permits("choice", "large")
    walk(flow, "changed")
    assert flow.point.phase == "currentFeeling"
    walk(flow, ("text", "편안해"))
    assert flow.point.phase == "currentReason"
    walk(flow, ("text", "마음이 가벼워져서"), "large")
    assert flow.point.phase == "retry" and flow.play.large_count == 1
    walk(flow, "repeat")
    assert (flow.point.state, flow.point.phase) == ("20", "active")
    assert flow.play.option == "colors"
    walk(flow, "done")
    assert flow.point.phase == "size"
    walk(flow, "medium")
    assert flow.point.state == "23"
    assert flow.episode.current_feeling == "편안해"
    assert flow.episode.current_reason == "마음이 가벼워져서"
    assert flow.episode.own == before


def test_t11_standalone_help_declined(client, settings):
    path = settings.store_path
    before = path.read_bytes() if path.exists() else None
    view = client.post("/api/v1/sessions", json={"nickname": "별이"}).json()
    url = f"/api/v1/sessions/{view['sessionId']}/events"
    for value, destination in [
        ("regulate", "18"),
        ("breathe", "19"),
        ("done", "22"),
        ("large", "22"),
        ("repeat", "19"),
        ("done", "22"),
        ("large", "22"),
        ("choose", "18"),
        ("encourage", "21"),
        ("upset", "21"),
        ("stop", "22"),
        ("large", "28"),
        ("no", "02"),
    ]:
        response = client.post(
            url,
            json={
                "eventId": str(uuid4()),
                "revision": view["revision"],
                "type": "choice",
                "value": value,
            },
        )
        assert response.status_code == 200
        view = response.json()
        assert view["stateId"] == destination and view["saveStatus"] == "none"
        if value == "upset":
            assert "속상해도 괜찮아" in view["caption"]
    assert before == (path.read_bytes() if path.exists() else None)


def test_back_and_new_game_reset():
    flow = journey("16")
    walk(flow, ("control", "regulate"), "back")
    assert flow.point.state == "16"
    walk(flow, ("control", "regulate"), "breathe", "done", "large", "back")
    assert flow.point.state == "16"
    walk(flow, "large", "play", "breathe", "done", "same", "large")
    assert flow.play.large_count == 1
    walk(flow, "back")
    assert flow.point.state == "23"
