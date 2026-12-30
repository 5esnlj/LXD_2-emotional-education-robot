import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import UUID

import pytest

from tests.test_branches import SCHOOL, Conversation


@pytest.fixture
def clock(client):
    sessions = client.app.state.sessions
    now = [0]
    sessions.clock = lambda: now[0]
    return now


def to_story(client):
    chat = Conversation(client)
    chat.send("journey", "03A")
    chat.send("next", "03B")
    return chat


def test_idle_ttl(clock, client):
    chat = to_story(client)
    chat.send(SCHOOL, "03C", "text")
    chat.send("yes", "04")
    original = chat.view
    for second, expected in [(15, "04"), (30, "04"), (45, "30")]:
        clock[0] = second
        chat.send("idle", expected, "control")
        assert chat.view["expiresAt"] == original["expiresAt"]
        assert chat.view["caption"] != original["caption"]
        if second == 30:
            assert {"regulate", "continue"} <= set(chat.view["controls"])
            assert not chat.view["acceptsText"]
    assert chat.choices == {"resume", "finish"}
    clock[0] = 119
    assert client.get(chat.url).json() == chat.view
    sessions = client.app.state.sessions
    session = sessions.items[UUID(original["sessionId"])]
    clock[0] = 120
    assert client.get(chat.url).status_code == 404
    assert not sessions.items
    assert session.flow.episode is None and not session.flow.nickname
    assert client.post(chat.url + "/activity").status_code == 404
    assert client.delete(chat.url).status_code == 204


def test_activity_and_sweep(clock, client):
    chat = to_story(client)
    clock[0] = 119
    activity = client.post(chat.url + "/activity")
    assert activity.status_code == 204 and not activity.content
    clock[0] = 120
    assert client.get(chat.url).json()["revision"] == chat.view["revision"]
    chat.send("idle", "03B", "control")
    chat.send("idle", "03B", "control")
    chat.send("continue", "03B", "control")
    assert chat.view["caption"] == "네 이야기를 들려줘."
    for state in ["03B", "03B", "30"]:
        chat.send("idle", state, "control")
    chat.send("resume", "03B")
    assert chat.view["caption"] == "네 이야기를 들려줘."
    clock[0] = 240
    client.app.state.sessions.sweep()
    assert not client.app.state.sessions.items


@pytest.mark.parametrize(
    "operation,expected",
    [("pause", 409), ("help", 409), ("delete", 404), ("expiry", 404)],
)
def test_preempt_slow_work(clock, client, operation, expected):
    chat = to_story(client)
    sessions = client.app.state.sessions
    process = sessions.process
    entered = Event()
    release = Event()

    async def slow(*args):
        entered.set()
        try:
            while not release.is_set():
                await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            pass  # Simulate a late result even when cancellation was requested.
        return await process(*args)

    sessions.process = slow
    with ThreadPoolExecutor() as pool:
        result = pool.submit(chat.request, SCHOOL, "text")
        try:
            assert entered.wait(2)
            busy = chat.request(SCHOOL, "text")
            assert busy.status_code == 503 and busy.json()["code"] == "BUSY"
            if operation == "delete":
                assert client.delete(chat.url).status_code == 204
            elif operation == "expiry":
                clock[0] = 120
            else:
                chat.send(operation, "30" if operation == "pause" else "28", "control")
        finally:
            release.set()
        assert result.result(timeout=2).status_code == expected
    if expected == 409:
        assert client.get(chat.url).json() == chat.view
    else:
        assert client.get(chat.url).status_code == 404
