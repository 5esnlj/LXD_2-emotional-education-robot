"""HTTP acceptance checks for invalid input, retries and storage (T14, T15, T18–T20)."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import ROOT
from app.main import create_app

BASE = "/api/v1/sessions"
JOURNEY = json.loads((ROOT / "fixtures/journey.json").read_text(encoding="utf-8"))
STEPS = JOURNEY["events"]
COMPLETE = STEPS[-2]["body"]
EXAMPLE = json.loads((ROOT / "fixtures/store.example.json").read_text(encoding="utf-8"))
RECORD = EXAMPLE["records"][0]


def open_at(client, state):
    response = client.post(BASE, json=JOURNEY["start"])
    assert response.status_code == 201
    url = BASE + "/" + response.json()["sessionId"]
    for step in STEPS:
        if step["fromState"] == state:
            return url, response.json()
        response = client.post(url + "/events", json=step["body"])
        assert response.status_code == 200
        assert response.json()["stateId"] == step["expectedState"]
    raise AssertionError(state)


def submit(client, url, view, value, kind="choice"):
    body = {
        "eventId": str(uuid4()),
        "revision": view["revision"],
        "type": kind,
        "value": value,
    }
    response = client.post(url + "/events", json=body)
    assert response.status_code == 200
    return response.json()


def check_error(response, status, code):
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert response.json().keys() == {"code", "message"}
    assert response.json()["code"] == code


def test_invalid_events_are_private_and_do_not_change_view(client, caplog):
    url, view = open_at(client, "03B")
    marker = "비공개테스트원문"
    text = STEPS[2]["body"] | {"value": marker}
    events = url + "/events"
    check_error(client.post(events), 422, "INVALID_BODY")
    for changes in (
        {"value": "   \t\n"},
        {"value": marker.ljust(1001, "가")},
        {"nextState": "29"},
        {"eventId": "bad-id"},
        {"revision": True},
        {"revision": -1},
        {"type": "audio"},
    ):
        response = client.post(events, json=text | changes)
        check_error(response, 422, "INVALID_BODY")
        assert marker not in response.text
    invalid = text | {"type": "choice", "value": "journey"}
    check_error(client.post(events, json=invalid), 422, "INVALID_EVENT")
    assert client.get(url).json() == view
    assert marker not in caplog.text


@pytest.mark.parametrize("nickname", ["", "  ", "가" * 17])
def test_nickname_validation(client, nickname):
    check_error(client.post(BASE, json={"nickname": nickname}), 422, "INVALID_BODY")


def test_last_event_id_precedes_revision_and_saves_once(client, settings):
    url, _ = open_at(client, "26B")
    events = url + "/events"
    response = client.post(events, json=COMPLETE)
    assert response.status_code == 200
    view = response.json()
    assert view["stateId"] == "29"
    assert view["saveStatus"] == "saved"
    original = settings.store_path.read_bytes()
    duplicate = client.post(events, json=dict(reversed(COMPLETE.items())))
    assert duplicate.status_code == 200
    assert duplicate.json() == view
    check_error(
        client.post(events, json=COMPLETE | {"value": "repeat"}), 409, "REUSED_ID"
    )
    check_error(client.post(events, json=STEPS[-3]["body"]), 409, "STALE")
    assert client.get(url).json() == view

    paused = submit(client, url, view, "pause", "control")
    assert paused["stateId"] == "30" and paused["saveStatus"] == "none"
    resumed = submit(client, url, paused, "resume")
    assert resumed["stateId"] == "29" and resumed["saveStatus"] == "saved"
    assert settings.store_path.read_bytes() == original
    assert len(json.loads(original)["records"]) == 1


def test_concurrent_completions_survive_restart_without_personal_data(settings):
    with TestClient(create_app(settings)) as client:
        urls = [open_at(client, "26B")[0] for _ in range(2)]
        barrier = Barrier(2, timeout=5)

        def complete(url):
            barrier.wait()
            response = client.post(url + "/events", json=COMPLETE)
            assert response.status_code == 200
            assert response.json()["saveStatus"] == "saved"

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(complete, urls))

    original = settings.store_path.read_bytes()
    document = json.loads(original)
    assert document.keys() == {"schemaVersion", "records"}
    assert document["schemaVersion"] == 1
    records = document["records"]
    assert len(records) == len({UUID(r["episodeId"]) for r in records}) == 2
    for record in records:
        assert record.keys() == {"episodeId", "completedAt", "summary"}
        assert datetime.fromisoformat(record["completedAt"]).utcoffset() == timedelta(0)
        assert record["summary"] == "마음과 바라는 점을 말하는 연습을 했다."
    assert list(settings.store_path.parent.iterdir()) == [settings.store_path]

    with TestClient(create_app(settings)) as restarted:
        for url in urls:
            check_error(restarted.get(url), 404, "SESSION_GONE")
        assert restarted.post(BASE, json=JOURNEY["start"]).status_code == 201
        assert settings.store_path.read_bytes() == original


@pytest.mark.parametrize(
    "contents",
    [
        b"{",
        b'{"schemaVersion":2,"records":[]}',
        b'{"schemaVersion":1}',
        b'{"schemaVersion":1,"records":[],"extra":1}',
        json.dumps(EXAMPLE | {"records": [RECORD, RECORD]}).encode(),
        json.dumps(EXAMPLE | {"records": [RECORD | {"nickname": "별이"}]}).encode(),
        json.dumps(
            EXAMPLE | {"records": [RECORD | {"summary": "검수되지 않은 문장"}]}
        ).encode(),
    ],
)
def test_invalid_store_blocks_start_and_preserves_bytes(settings, contents):
    settings.store_path.write_bytes(contents)
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/health").status_code == 200
        check_error(client.post(BASE, json=JOURNEY["start"]), 503, "STORE_UNAVAILABLE")
    assert settings.store_path.read_bytes() == contents


def test_failed_replace_preserves_old_data_and_allows_recovery(
    client, settings, monkeypatch
):
    old = (ROOT / "fixtures/store.example.json").read_bytes()
    settings.store_path.write_bytes(old)
    url, _ = open_at(client, "26B")

    def fail_replace(*args, **kwargs):
        raise OSError("simulated write failure")

    with monkeypatch.context() as patch:
        patch.setattr("app.adapters.store.os.replace", fail_replace)
        response = client.post(url + "/events", json=COMPLETE)
    assert response.status_code == 200
    assert response.json()["stateId"] == "29"
    assert response.json()["saveStatus"] == "failed"
    assert settings.store_path.read_bytes() == old
    assert list(settings.store_path.parent.iterdir()) == [settings.store_path]
    assert client.post(url + "/events", json=COMPLETE).json() == response.json()
    _, view = open_at(client, "29")
    assert view["saveStatus"] == "saved"
    assert len(json.loads(settings.store_path.read_bytes())["records"]) == 2


def test_new_episode_retains_only_nickname_and_abort_does_not_save(client, settings):
    url, view = open_at(client, "29")
    session = client.app.state.sessions.items[UUID(view["sessionId"])]
    assert session.flow.episode is None
    original = settings.store_path.read_bytes()
    (record,) = json.loads(original)["records"]
    view = submit(client, url, view, "new")
    assert view["stateId"] == "03A" and view["saveStatus"] == "none"
    flow = session.flow
    assert flow.nickname == JOURNEY["start"]["nickname"]
    assert flow.play is None and flow.pause_point is None
    assert flow.episode.id != UUID(record["episodeId"])
    assert not flow.episode.own and not flow.episode.other
    assert not flow.episode.story and not flow.episode.statement
    for _ in range(2):
        response = client.delete(url)
        assert response.status_code == 204 and response.content == b""
    check_error(client.get(url), 404, "SESSION_GONE")
    assert settings.store_path.read_bytes() == original
