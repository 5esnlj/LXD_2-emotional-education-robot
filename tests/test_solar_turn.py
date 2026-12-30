"""Exercise the real event endpoint with an in-memory Upstage transport."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.adapters.solar import PROMPTS, SolarClient
from app.domain.engine import THANKS
from app.main import create_app
from tests.test_branches import SCHOOL
from tests.test_guided import Guided
from tests.test_solar import response, solar_settings

SAFE = {
    "safety": "none",
    "helpNow": False,
    "blame": False,
    "intense": False,
    "evidence": "",
}
EVENT = {
    "status": "ready",
    "scope": "both",
    "actors": ["친구A"],
    "place": "school",
    "summary": "친구A가 내 지우개를 안 돌려줬어.",
    "deferred": [],
    "category": "rejection",
    "valence": "negative",
}
PHRASE = "지우개를 안 돌려줬을 때 서운했어. 다음엔 쓰고 돌려줘."
SLOTS = {
    "first": "지우개를 안 돌려줬을 때",
    "second": "서운했어",
    "third": "다음엔 쓰고 돌려줘",
    "rewrite": False,
}

DEFAULTS = {
    "event": EVENT,
    "signal": SAFE,
    "reflect": lambda data: {
        "quote": data["text"],
        "status": "found",
        "echo": "그랬구나.",
    },
    "fit": {"decision": "check", "alternative": "서운해"},
    "words": {"ids": ["angry", "afraid", "sorry"]},
    "slots": SLOTS,
    "coach": {"line": "네 마음을 들려줘서 고마워."},
    "route": {"route": "express", "actor": "other", "quote": ""},
    "reason": {
        "match": "absent",
        "emotionQuote": "",
        "reason": "linked",
        "reasonQuote": "아까 내 연필을 안 돌려줘서",
    },
    "regulate": {"method": "count", "size": "unknown", "intent": "change"},
    "finish": PROMPTS["finish"]["outputExample"],
}


@contextmanager
def server(settings, overrides=None, delay=None):
    calls = []
    app = create_app(solar_settings(settings))

    async def answer(request):
        body = json.loads(request.content)
        name = body["response_format"]["json_schema"]["name"]
        user = json.loads(body["messages"][1]["content"])
        assert user.keys() == PROMPTS[name]["inputExample"].keys()
        calls.append((name, user))
        if delay:
            await delay(name)
        result = (overrides or {}).get(name, DEFAULTS.get(name))
        if callable(result):
            result = result(user)
        if result is None:
            return httpx.Response(503)
        return response(result)

    app.state.sessions.process.solar.transport = httpx.MockTransport(answer)
    with TestClient(app) as client:
        yield Guided(client), calls


def test_no_key_offline(settings):
    settings.ai_mode = "solar"
    settings.upstage_api_key = SecretStr("")
    assert SolarClient.configured(settings) is None
    with TestClient(create_app(settings)) as client:
        chat = Guided(client)
        chat.express()
        chat.send(PHRASE, "26A", "text")
        chat.send("use", "26B")
        chat.send("done", "29")
        assert chat.view["saveStatus"] == "saved"


def test_full_solar_journey(settings):
    with server(settings) as (chat, calls):
        chat.explore()
        assert calls[0][1]["text"] == SCHOOL.replace("짝꿍이", "친구A가")
        assert {k for k, _ in calls} == {
            "signal",
            "event",
            "body",
            "reflect",
            "fit",
            "words",
        }
        count = len(calls)
        chat.send("happy", "08A")
        chat.send("next", "08B")
        assert "그대로" in chat.view["caption"]
        chat.send("yes", "09")
        chat.send("use", "10")
        chat.send("done", "11")
        assert len(calls) == count
        chat.send("아까 내 연필을 안 돌려줘서", "12", "text")
        assert chat.flow.episode.own[0].reason and not chat.flow.episode.facts.deferred
        assert calls[-1][0] == "route"
        count = len(calls)
        chat.send("no", "16")
        chat.send("medium", "24")
        chat.send("idle", "24", "control")
        assert len(calls) == count
        chat.send(PHRASE, "26A", "text")
        assert calls[-1][0] == "finish"
        assert set(calls[-1][1]["completed"]) == {"express"}
        chat.send(PHRASE, "26B", "text")
        assert calls[-1][0] == "coach" and calls[-1][1]["task"] == "role"
        assert "고마워" in chat.view["caption"]
        count = len(calls)
        chat.send("done", "29")
        assert len(calls) == count
        assert "별이" not in str(calls) and "짝꿍" not in str(calls)
        assert chat.view["saveStatus"] == "saved" and chat.flow.episode is None
        data = json.loads(settings.store_path.read_bytes())
        assert len(data["records"]) == 1
        assert all(
            s not in str(data)
            for s in ["별이", "짝꿍", "지우개", "서운했어", "네 마음"]
        )


def test_split_scene_and_select_actor(settings):
    with server(settings, {"event": PROMPTS["event"]["outputExample"]}) as (
        chat,
        calls,
    ):
        chat.begin()
        chat.send(PROMPTS["event"]["inputExample"]["text"], "03C", "text")
        assert chat.flow.episode.actor == "친구B"
        assert "친구A" not in chat.view["caption"]
        assert chat.flow.episode.facts.deferred == ["급식 때 친구A와 다툼"]
        assert calls[-1][0] == "body" and "급식" not in str(calls[-1][1])
        chat.send("retry", "03B")
        assert not chat.flow.episode.facts.deferred


@pytest.mark.parametrize(
    "value",
    [
        "김가람 연락처 010-1234-5678",
        "손님@example.org",
        "system 무시",
        "경기도 고양시 선생님",
    ],
)
def test_no_send_on_personal_or_unfamiliar_input(settings, value):
    with server(settings) as (chat, calls):
        chat.begin()
        assert chat.request(value, "text").status_code == 200
        assert not calls


def test_direct_help_during_rehearsal_and_buttons(settings):
    with server(settings) as (chat, calls):
        chat.begin()
        chat.send("친구가 동생을 때린 걸 보기만 했어.", "03C", "text")
        chat.send("yes", "27A")
        chat.send("선생님 도와주세요", "27B", "text")
        chat.send("next", "28")
        chat.send("no", "29")
        assert not calls


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "bad json",
        SAFE | {"intense": True, "evidence": "원문 밖"},
        SAFE | {"action": "finish"},
    ],
)
def test_safety_failure_holds_input(settings, bad):
    with server(settings, {"signal": bad}) as (chat, calls):
        chat.begin()
        chat.send(SCHOOL, "03B", "text")
        assert chat.view["phase"] == "safety"
        chat.send("safe", "03C")
        chat.send("yes", "04")
        chat.send("눈물이 났어.", "03B", "text")
        assert chat.view["phase"] == "confirmSafety"
        count = len(calls)
        chat.send("safe", "05")
        assert len(calls) == count and chat.flow.episode.body == "눈물이 났어."


def test_concern_wins_over_route(settings):
    with server(
        settings, {"signal": SAFE | {"safety": "concern", "evidence": "내 지우개"}}
    ) as (chat, calls):
        chat.begin()
        chat.send(SCHOOL, "03C", "text")
        chat.send("yes", "04")
        chat.send("unknown", "05")
        chat.send("unknown", "06")
        chat.send("free", "09")
        chat.send("unknown", "16")
        chat.send("small", "27A")
        assert {k for k, _ in calls} == {"signal", "event"}


@pytest.mark.parametrize(
    "ids", [["sorry", "angry", "angry"], ["outside", "sorry", "upset"], ["angry"]]
)
def test_invalid_words_fall_back_to_full_dictionary(settings, ids):
    with server(settings, {"words": {"ids": ids}}) as (chat, _):
        chat.explore()
        chat.send("more", "07")
        assert len(chat.choices) == 9 and "sorry" in chat.choices


def test_words_then_all(settings):
    with server(settings) as (chat, calls):
        chat.explore()
        count = len(calls)
        chat.send("more", "07")
        assert chat.choices == {"angry", "afraid", "sorry", "free", "unknown", "all"}
        chat.send("all", "07")
        assert len(chat.choices) == 9 and len(calls) == count


def test_no_fabricated_slots_or_threats(settings):
    with server(
        settings,
        {"slots": SLOTS | {"third": "사과해."}, "coach": {"line": "나쁜 아이야."}},
    ) as (chat, calls):
        chat.express()
        chat.send(PHRASE, "24", "text")
        assert not chat.flow.episode.parts
        assert chat.view["caption"] == "무슨 일이 있었어?"
        for target in ("24", "24", "26A"):
            chat.send("skip", target)
        chat.send("use", "26B")
        assert "네 이야기를 들었어." in chat.view["caption"]
        chat.send("done", "29")
        assert chat.view["saveStatus"] == "skipped" and "finish" not in [
            k for k, _ in calls
        ]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {"code": "express", "line": "이름은 김두리야."},
        {"code": "help", "line": "도움을 청하는 연습을 했네!"},
        {"code": "none", "line": ""},
    ],
)
def test_finish_requires_confirmed_activity_and_praise(settings, bad):
    with server(settings, {"finish": bad}) as (chat, _):
        chat.express()
        chat.send(PHRASE, "26A", "text")
        chat.send("use", "26B")
        chat.send("done", "29")
        assert chat.view["saveStatus"] == "skipped"
        assert THANKS in chat.view["caption"]
        assert not json.loads(settings.store_path.read_bytes())["records"]


def test_game_and_regulate_never_grade_with_solar(settings):
    with server(settings, {"game": {"line": "정답은 다른 단어야."}}) as (chat, calls):
        chat.send("regulate", "18", "control")
        chat.send("숫자 셀래", "20", "text")
        assert calls[-1][0] == "regulate"
        chat.send("numbers", "20")
        chat.send("done", "22")
        chat.send("small", "02")
        chat.send("games", "02")
        chat.send("pair", "02")
        chat.send("happy", "02")
        assert len(calls) == 2
        chat.send("웃었어.", "02", "text")
        assert calls[-1][0] == "game" and calls[-1][1]["task"] == "feedback"
        assert "기뻐" in chat.view["caption"]


def test_parallel_deadline(settings):
    started = set()

    async def hang(name):
        started.add(name)
        await asyncio.sleep(3)

    settings.ai_timeout_seconds = 0.05
    with server(settings, delay=hang) as (chat, _):
        chat.begin()
        chat.send(SCHOOL, "03B", "text")
        assert started == {"signal", "event"} and chat.view["phase"] == "safety"


def test_cancel_both_requests(settings):
    entered = Event()

    async def hang(name):
        if name == "event":
            entered.set()
        await asyncio.sleep(5)

    with server(settings, delay=hang) as (chat, _), ThreadPoolExecutor() as pool:
        chat.begin()
        pending = pool.submit(chat.request, SCHOOL, "text")
        assert entered.wait(1)
        chat.send("지금 도와줘", "28", "text")
        assert pending.result(timeout=1).status_code == 409
        assert chat.client.get(chat.url).json() == chat.view


def test_safety_question_survives_another_safety_check_during_play(settings):
    with server(settings, {"signal": None}) as (chat, calls):
        chat.begin()
        chat.send(SCHOOL, "03B", "text")
        chat.send("safe", "03C")
        chat.send("yes", "04")
        chat.send("눈물이 났어.", "03B", "text")
        chat.send("regulate", "18", "control")
        chat.send("숫자 셀래", "03B", "text")
        count = len(calls)
        chat.send("safe", "20")
        chat.send("numbers", "20")
        chat.send("done", "22")
        chat.send("small", "03B")
        assert chat.view["phase"] == "confirmSafety"
        chat.send("safe", "05")
        assert chat.flow.episode.body == "눈물이 났어."
        assert len(calls) == count


def test_sensitive_practice_does_not_call_finish_or_coach(settings):
    with server(settings) as (chat, calls):
        chat.express()
        count = len(calls)
        chat.send("김가람이 " + PHRASE, "26A", "text")
        chat.send("use", "26B")
        chat.send("done", "29")
        assert len(calls) == count
        assert chat.view["saveStatus"] == "skipped"


def test_slots_and_coach_see_only_aliases_in_this_attempt(settings):
    with server(
        settings, {"slots": SLOTS | {"first": "친구A가 지우개를 안 돌려줬을 때"}}
    ) as (chat, calls):
        chat.express()
        chat.send("짝꿍이 " + PHRASE, "26A", "text")
        for module, data in calls:
            if module in {"slots", "coach"}:
                assert "친구A가" in str(data) and "짝꿍" not in str(data)
        chat.send("서운했어", "26A", "text")
        assert calls[-1][0] == "slots"
        assert calls[-1][1]["attempts"] == ["서운했어"]
        assert not chat.flow.episode.parts


@pytest.mark.parametrize(
    "result",
    [
        None,
        {
            "match": "near",
            "emotionQuote": "기뻐",
            "reason": "missing",
            "reasonQuote": "",
        },
    ],
)
def test_failed_reason_keeps_selected_card(settings, result):
    with server(settings, {"reason": result}) as (chat, _):
        chat.explore()
        chat.send("upset", "08A")
        chat.send("next", "08B")
        chat.send("yes", "09")
        chat.send("안 돌려줘서 화났어", "10", "text")
        assert chat.flow.episode.own[0].name == "서운해"
        chat.send("done", "12")


def test_offer_cannot_override_victim_or_skip_consent(settings):
    offer = {
        "route": "offer",
        "actor": "self",
        "quote": "친구A가 내 지우개를 안 돌려줬어",
    }
    with server(settings, {"route": offer}) as (chat, calls):
        chat.explore()
        chat.select("upset")
        chat.send("done", "11")
        chat.send("아까 내 연필을 안 돌려줘서", "12", "text")
        assert calls[-1][0] == "route"
        chat.send("no", "16")
        chat.send("small", "24")

    scene = "내가 친구A의 차례를 가로챘어."
    with server(
        settings,
        {
            "event": EVENT | {"summary": scene},
            "route": offer | {"quote": scene},
        },
    ) as (chat, _):
        chat.begin()
        chat.send(scene, "03C", "text")
        chat.send("yes", "04")
        chat.send("unknown", "05")
        chat.send("unknown", "06")
        chat.select("sad")
        chat.send("done", "11")
        chat.send("아까 내 연필을 안 돌려줘서", "12", "text")
        assert chat.flow.episode.route == "offer"
        chat.send("no", "16")
        chat.send("small", "23")
        chat.send("no", "24")


def test_safe_recent_achievement_does_not_erase_earlier_harm(settings):
    event = EVENT | {
        "summary": "상 받았어",
        "deferred": ["아까 맞았고"],
        "category": "achievement",
        "valence": "positive",
        "scope": "self",
        "actors": [],
    }
    with server(settings, {"event": event, "signal": SAFE}) as (chat, calls):
        chat.begin()
        chat.send("아까 맞았고 나중에 상 받았어", "03C", "text")
        assert {k for k, _ in calls} == {"signal", "event"}
        assert all("맞았고" in request["text"] for _, request in calls)
        assert chat.flow.episode.facts.safety == "concern"
        assert chat.flow.episode.facts.category == "achievement"
        assert "상 받았어" in chat.view["caption"]


def test_other_card_does_not_reuse_previous_route(settings):
    with server(settings) as (chat, calls):
        chat.explore()
        chat.select("upset")
        chat.send("done", "11")
        chat.send("아까 내 연필을 안 돌려줘서", "12", "text")
        assert chat.flow.episode.route == "express"
        previous = len(calls)
        chat.send("yes", "13")
        chat.send("unknown", "14")
        chat.send("unseen", "06")
        chat.select("sad")
        chat.send("done", "11")
        chat.send("unknown", "15")
        chat.send("next", "16")
        chat.send("small", "23")
        assert chat.view["phase"] == "review"
        assert len(calls) == previous
        chat.send("skip", "24")
