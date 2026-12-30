"""Check the actual HTTP exchange against the independent v0.2 handoff."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from urllib.parse import urlsplit
from uuid import uuid4

import yaml
from jsonschema import Draft202012Validator

from app.api import router
from app.config import ROOT

SPEC = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
BASE = urlsplit(SPEC["servers"][0]["url"]).path
OPERATIONS = {
    operation["operationId"]: (method.upper(), path)
    for path, item in SPEC["paths"].items()
    for method, operation in item.items()
    if method != "parameters"
}
JOURNEY = json.loads((ROOT / "fixtures/journey.json").read_text(encoding="utf-8"))


def test_route_coverage():
    routes = {
        (method, route.path) for route in router.routes for method in route.methods
    }
    assert len(routes) == 6
    assert routes == {(method, BASE + path) for method, path in OPERATIONS.values()}


def validator(schema):
    # Keep local #/components/schemas/... references rooted in the supplied file.
    return Draft202012Validator(
        {"components": SPEC["components"], **schema},
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def call(client, name, status, session_id=None, body=None, *, invalid_body=False):
    method, path = OPERATIONS[name]
    item = SPEC["paths"][path]
    operation = item[method.lower()]
    for parameter in item.get("parameters", []):
        validator(parameter["schema"]).validate(session_id)
    url = BASE + path.format(sessionId=session_id)
    response = client.request(method, url, json=body)
    assert response.status_code == status, response.text
    assert response.headers["cache-control"] == "no-store"

    if "requestBody" in operation:
        schema = operation["requestBody"]["content"]["application/json"]["schema"]
        request_body = json.loads(response.request.content)
        if invalid_body:
            assert not validator(schema).is_valid(request_body)
        else:
            validator(schema).validate(request_body)
    else:
        assert not response.request.content

    expected = operation["responses"][str(status)]
    if "content" not in expected:
        assert status == 204 and response.content == b""
        return None
    assert response.headers["content-type"].startswith("application/json")
    result = response.json()
    validator(expected["content"]["application/json"]["schema"]).validate(result)
    return result


def test_full_journey_and_closed_session(client):
    call(client, "health", 200)
    view = call(client, "start", 201, body=JOURNEY["start"])
    sid = view["sessionId"]
    assert call(client, "current", 200, sid) == view
    call(client, "activity", 204, sid)
    for step in JOURNEY["events"]:
        assert view["stateId"] == step["fromState"]
        view = call(client, "submit", step["expectedStatus"], sid, step["body"])
        if view is not None:
            assert view["stateId"] == step["expectedState"]
            assert view["revision"] == step["body"]["revision"] + 1
    assert view is None
    call(client, "current", 404, sid)
    call(client, "activity", 404, sid)
    call(client, "submit", 404, sid, JOURNEY["events"][-1]["body"])
    call(client, "discard", 204, sid)


def test_body_errors_control_and_conflict(client):
    call(client, "start", 422, body={"nickname": " "}, invalid_body=True)
    sid = call(client, "start", 201, body=JOURNEY["start"])["sessionId"]
    pause = {
        "eventId": str(uuid4()),
        "revision": 0,
        "type": "control",
        "value": "pause",
    }
    call(client, "submit", 422, sid, pause | {"nextState": "29"}, invalid_body=True)
    assert call(client, "submit", 200, sid, pause)["stateId"] == "30"
    conflict = call(client, "submit", 409, sid, JOURNEY["events"][0]["body"])
    assert conflict["code"] == "STALE"
    call(client, "discard", 204, sid)
    call(client, "current", 404, sid)


def test_storage_unavailable(client, settings):
    settings.store_path.write_bytes(b"{")
    error = call(client, "start", 503, body=JOURNEY["start"])
    assert error["code"] == "STORE_UNAVAILABLE"


def test_busy_session(client, monkeypatch):
    sid = call(client, "start", 201, body=JOURNEY["start"])["sessionId"]
    sessions = client.app.state.sessions
    process = sessions.process
    started, release = Event(), Event()

    async def delayed(*args):
        started.set()
        assert await asyncio.to_thread(release.wait, 5)
        return await process(*args)

    monkeypatch.setattr(sessions, "process", delayed)
    body = JOURNEY["events"][0]["body"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(call, client, "submit", 200, sid, body)
        try:
            assert started.wait(5)
            assert call(client, "submit", 503, sid, body)["code"] == "BUSY"
        finally:
            release.set()
        assert first.result()["stateId"] == "03A"
