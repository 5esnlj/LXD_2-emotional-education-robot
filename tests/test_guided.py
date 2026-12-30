"""The v0.3 interactions are also available offline via the student API."""

import json
from uuid import UUID

import pytest

from app.domain import guidance
from app.domain.catalog import INPUTS
from tests.test_branches import SCHOOL, Conversation
from tests.test_contract import call


class Guided(Conversation):
    def __init__(self, client):
        self.client = client
        self.view = call(
            client, "start", 201, body={"nickname": "별이", "dialogueVersion": "0.3"}
        )
        self.url = "/api/v1/sessions/" + self.view["sessionId"]

    @property
    def flow(self):
        return self.client.app.state.sessions.items[UUID(self.view["sessionId"])].flow

    def send(self, *args, **kwargs):
        super().send(*args, **kwargs)
        state = self.view["stateId"]
        assert self.choices <= set(INPUTS[state]["choices"]), (state, self.choices)
        assert not self.view["acceptsText"] or INPUTS[state]["text"]
        assert {"regulate", "help"} <= set(self.view["controls"])

    def begin(self):
        self.send("journey", "03A")
        self.send("next", "03B")

    def explore(self):
        self.begin()
        self.send(SCHOOL, "03C", "text")
        self.send("yes", "04")
        self.send("눈물이 났어.", "05", "text")
        self.send("지우개를 돌려주길 바랐어.", "06", "text")

    def express(self):
        self.explore()
        self.send("free", "09")
        self.send("unknown", "12")
        self.send("no", "16")
        self.send("medium", "24")


@pytest.fixture
def guided(client):
    return Guided(client)


def test_ask_for_event_then_actor(guided):
    guided.begin()
    guided.send("나 슬퍼", "03B", "text")
    assert guided.view["phase"] == "need_event" and "어떤 일" in guided.view["caption"]
    guided.send("혼났어", "03B", "text")
    assert guided.view["caption"] == "그 일은 누구에게 있었어?"
    guided.send("self", "03B")
    guided.send("alone", "03C")


def test_earlier_harm_and_rehearsal(guided):
    guided.begin()
    guided.send("아까 맞았고 나중에 상 받았어", "03B", "text")
    ep = guided.flow.episode
    assert ep.facts.safety == "concern" and ep.facts.deferred
    guided.send("self", "03C")
    assert (
        "상 받았어" in guided.view["caption"] and "맞았" not in guided.view["caption"]
    )
    guided.send("yes", "04")
    guided.send("unknown", "05")
    guided.send("unknown", "06")
    guided.send("free", "09")
    guided.send("unknown", "16")
    guided.send("small", "27A")
    guided.send("선생님 도와주세요", "27B", "text")
    guided.send("help", "28", "control")
    guided.send("no", "29")
    assert guided.flow.episode is None


def test_blame_and_negation(guided):
    guided.begin()
    guided.send("걔가 다 잘못했어", "03B", "text")
    assert guided.view["emphasizeHelp"]
    assert guided.view["caption"].startswith("그랬구나.")
    assert not guidance.admits_action("내가 민 게 아니야")
    assert not guidance.admits_action("친구가 나를 밀었어.")
    assert not guidance.admits_action("내가 친구의 차례를 가로챘다면")
    assert not guidance.admits_action("내가 친구의 차례를 가로챘어라고 했어")
    assert guidance.admits_action("내가 친구의 차례를 가로챘어.")


def test_examples_are_not_answers(guided):
    guided.begin()
    guided.send(SCHOOL, "03C", "text")
    guided.send("yes", "04")
    assert guided.choices == {"unknown", "examples"}
    guided.send("examples", "04")
    assert "손에 힘이 들어갔어" in guided.view["caption"]
    assert not guided.flow.episode.body
    guided.send("unknown", "05")
    assert not guided.flow.episode.body


def test_consider_another_word_respect_reconfirmation(guided):
    guided.explore()
    guided.send("happy", "08A")
    guided.send("next", "08B")
    assert "그렇게 느낄 수도 있어" in guided.view["caption"]
    guided.send("yes", "09")
    guided.send("졌지만 끝까지 해서 기뻐", "10", "text")
    assert guided.flow.episode.own[0].name == "기뻐"
    guided.send("done", "12")
    assert not guidance.another_event(
        "아까 내 연필을 안 돌려줘서", "내 연필을 안 돌려줬어."
    )


def test_same_family_and_linked_reason(guided):
    guided.explore()
    guided.send("more", "07")
    assert "sorry" in guided.choices
    guided.send("angry", "08A")
    guided.send("next", "08B")
    guided.send("yes", "09")
    guided.send("내 연필을 가져가서 짜증났어.", "10", "text")
    guided.send("done", "12")
    assert guided.flow.episode.own[0].reason


def test_confirm_change_and_defer_another_event(guided):
    guided.explore()
    guided.send("upset", "08A")
    guided.send("next", "08B")
    guided.send("yes", "09")
    guided.send("화났어", "09", "text")
    assert guided.view["phase"] == "confirmWord"
    guided.send("change", "10")
    guided.send("done", "11")
    guided.send("그리고 친구B가 내 책을 가져갔어", "12", "text")
    assert not guided.flow.episode.own[0].reason
    assert guided.flow.episode.facts.deferred


@pytest.mark.parametrize("consent", [True, False])
def test_apology_is_optional_and_supplements_once(guided, consent):
    guided.explore()
    guided.send("more", "07")
    guided.select("sorry")
    guided.send("done", "11")
    guided.send("unknown", "12")
    guided.send("no", "16")
    guided.send("small", "23")
    if not consent:
        guided.send("no", "24")
        return
    guided.send("yes", "25")
    guided.send("내가 새치기해서 미안해", "25", "text")
    assert guided.view["phase"] == "promise"
    assert guided.view["caption"] == guidance.QUESTIONS["promise"]
    guided.send("다음엔 차례를 지킬게", "26A", "text")
    assert "새치기" not in guided.view["caption"]
    assert guided.view["waitSec"] == 20
    guided.send("idle", "26A", "control")
    assert "새치기" in guided.view["caption"]
    guided.send("미안해", "26A", "text")
    assert guided.view["phase"] == "action"
    assert "새치기" not in str(guided.flow.episode.attempts)
    guided.send("skip", "26A")
    guided.send("skip", "26B")
    assert "친구 역할 연습" in guided.view["caption"]


def test_hypothesis_only_and_review(guided):
    guided.explore()
    guided.send("free", "09")
    guided.send("unknown", "12")
    guided.send("yes", "13")
    guided.send("unknown", "14")
    guided.send("아마 나를 싫어하는 것 같아.", "14", "text")
    assert guided.view["caption"] == "직접 본 표정이나 들은 말이 있었어?"
    guided.send("눈물이 났어.", "06", "text")
    guided.select("sad")
    guided.send("done", "11")
    guided.send("unknown", "15")
    guided.send("next", "16")
    guided.send("small", "23")
    assert guided.view["phase"] == "review"
    guided.send("skip", "24")


def test_common_buttons_and_no_nested_play(guided):
    guided.explore()
    guided.send("regulate", "18", "control")
    guided.send("breathe", "19")
    guided.send("regulate", "18", "control")
    guided.send("pause", "30", "control")
    guided.send("regulate", "18", "control")
    guided.send("숫자 셀래", "20", "text")
    guided.send("numbers", "20")
    guided.send("done", "22")
    guided.send("아직 마음이 커. 이번엔 숫자 셀래.", "22", "text")
    assert guided.view["phase"] == "retry"
    guided.send("back", "06")
    assert guided.flow.play is None
    guided.send("pause", "30", "control")
    guided.send("help", "28", "control")
    guided.send("no", "29")
    guided.send("regulate", "18", "control")
    guided.send("back", "29")
    assert guided.flow.episode is None


@pytest.mark.parametrize(
    ("mode", "wrong", "correct"),
    [("duel", "afraid", "upset"), ("pair", "sad", "happy")],
)
def test_games_two_mistakes_or_feedback_without_record(
    guided, settings, mode, wrong, correct
):
    for mistakes in (True, False):
        guided.send("games", "02")
        guided.send(mode, "02")
        guided.send(wrong, "02")
        assert guided.view["phase"] == "gameRetry"
        guided.send("regulate", "18", "control")
        guided.send("back", "02")
        if mistakes:
            guided.send(wrong, "02")
        else:
            guided.send(correct, "02")
            assert guided.view["phase"] == "gameReason"
            guided.send("웃었어.", "02", "text")
        assert guided.view["phase"] == "gameFeedback"
        guided.send("next", "02")
        guided.send("back", "02")
        assert not guided.flow.episode and not guided.flow.game
        assert not json.loads(settings.store_path.read_bytes())["records"]


def test_keep_selected_card_does_not_lose_a_linked_reason(guided):
    guided.explore()
    guided.send("upset", "08A")
    guided.send("next", "08B")
    guided.send("yes", "09")
    guided.send("지우개를 안 돌려줘서 화났어", "09", "text")
    guided.send("use", "10")
    guided.send("done", "12")
    own = guided.flow.episode.own[0]
    assert own.name == "서운해" and own.reason == "지우개를 안 돌려줘서"


@pytest.mark.parametrize(
    ("text", "intense"),
    [
        ("그때 너무 화가 났어.", False),
        ("아까는 너무 화가 나서 울었어.", False),
        ("너무 화가 나지 않아.", False),
        ("나 슬퍼", False),
        ("아까는 괜찮았지만 지금은 너무 화가 나.", True),
    ],
)
def test_current_intensity_only(text, intense):
    assert guidance.intense(text) is intense


def test_repeated_intent_and_real_harm_are_distinct(guided):
    guided.begin()
    guided.send(SCHOOL, "03C", "text")
    guided.send("yes", "04")
    guided.send("때리고 싶어", "05", "text")
    assert not guided.flow.episode.facts.intense
    guided.send("때리고 싶어", "06", "text")
    assert guided.flow.episode.facts.intense
    guided.send("free", "09")
    guided.send("unknown", "12")
    guided.send("no", "16")
    guided.send("medium", "17")
    guided.send("친구가 나를 밀었어. 때리고 싶어", "27A", "text")
    assert guided.flow.episode.facts.safety == "concern"


def test_idle_three_times_then_inactivity_erases_held_event(guided):
    guided.begin()
    guided.send("아까 맞았고 나중에 상 받았어", "03B", "text")
    for expected in ("03B", "03B", "30"):
        guided.send("idle", expected, "control")
    sessions = guided.client.app.state.sessions
    session = sessions.items[UUID(guided.view["sessionId"])]
    sessions.clock = lambda: session.deadline
    assert guided.client.get(guided.url).status_code == 404
    assert not session.flow.episode and not session.flow.nickname


def test_speech_can_return_from_size_check_without_guessing_size(guided):
    guided.send("regulate", "18", "control")
    guided.send("breathe", "19")
    guided.send("done", "22")
    guided.send("한 번 더", "19", "text")
    guided.send("done", "22")
    guided.send("돌아갈래", "02", "text")
    assert guided.flow.play is None


def test_negative_apology_evidence_is_not_counted(guided):
    guided.explore()
    guided.send("more", "07")
    guided.select("sorry")
    guided.send("done", "11")
    guided.send("unknown", "12")
    guided.send("no", "16")
    guided.send("small", "23")
    guided.send("yes", "25")
    guided.send("내가 한 게 아니야. 안 미안해.", "25", "text")
    assert not guided.flow.episode.parts and not guided.flow.episode.completed
    guided.send("cancel", "24")
    assert not guidance.slots(
        "apology",
        ["내가 안 했어. 미안하지 않아."],
        {"first": "내가 안 했어", "second": "미안하지", "third": ""},
    )["action"]
