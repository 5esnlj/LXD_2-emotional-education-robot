"""Exercise student choices through the public HTTP interface (T01–T07, T12)."""

from uuid import uuid4

import pytest

SCHOOL = "학교에서 짝꿍이 내 지우개를 안 돌려줬어."
OUTSIDE = "공원에서 친구가 내 지우개를 안 돌려줬어."


class Conversation:
    def __init__(self, client):
        self.client = client
        start = client.post("/api/v1/sessions", json={"nickname": "별이"})
        assert start.status_code == 201
        self.view = start.json()
        self.url = "/api/v1/sessions/" + self.view["sessionId"]

    @property
    def choices(self):
        return {item["id"] for item in self.view["choices"]}

    def request(self, value, kind):
        return self.client.post(
            self.url + "/events",
            json={
                "eventId": str(uuid4()),
                "revision": self.view["revision"],
                "type": kind,
                "value": value,
            },
        )

    def send(self, value, expected, kind="choice"):
        if kind == "text":
            assert self.view["acceptsText"]
        elif kind == "control":
            assert value in self.view["controls"]
        else:
            assert value in self.choices
        response = self.request(value, kind)
        assert response.status_code == 200, response.text
        view = response.json()
        assert view["revision"] == self.view["revision"] + 1
        assert view["stateId"] == expected, view
        self.view = view

    def reject(self, choice):
        assert choice not in self.choices
        response = self.request(choice, "choice")
        assert response.status_code == 422
        assert response.json()["code"] == "INVALID_EVENT"
        assert self.client.get(self.url).json() == self.view

    def cards(self, story=SCHOOL):
        self.send(story, "03C", "text")
        self.send("yes", "04")
        self.send("tears", "05")
        self.send("unknown", "06")
        assert self.view["mode"] == "self"

    def select(self, word, target="10"):
        self.send(word, "08A")
        self.send("next", "08B")
        self.send("yes", "09")
        self.send("use", target)

    def apology(self):
        self.cards()
        self.send("more", "07")
        self.send("unknown", "12")
        self.send("no", "16")
        self.send("medium", "23")
        self.send("yes", "25")


@pytest.fixture
def chat(client):
    chat = Conversation(client)
    chat.send("journey", "03A")
    chat.send("next", "03B")
    return chat


def test_card_rejection_clears_candidate(chat):
    chat.cards()
    for target in ("06", "06", "09"):
        chat.send("upset", "08A")
        chat.send("next", "08B")
        chat.send("no", target)
    chat.reject("use")
    chat.send("마음이 무거웠어", "10", "text")
    chat.send("done", "11")
    assert "그런 마음" in chat.view["caption"]


def test_unknown_reason_advances_once(chat):
    chat.cards()
    chat.reject("angry")
    chat.send("more", "07")
    chat.select("angry")
    chat.send("more", "06")
    chat.select("sad")
    chat.send("done", "11")
    assert "화났어" in chat.view["caption"]
    chat.send("unknown", "11")
    assert "슬펐어" in chat.view["caption"]
    chat.send("내 물건이라서", "12", "text")


def test_three_emotions_per_person(chat):
    chat.cards()
    chat.select("upset")
    chat.send("more", "06")
    chat.reject("upset")
    chat.select("happy")
    chat.send("more", "06")
    chat.select("sad", "11")
    chat.reject("more")
    for state in ("11", "11", "12"):
        chat.send("unknown", state)
    chat.send("yes", "13")
    chat.send("unknown", "14")
    chat.send("unseen", "06")
    assert chat.view["mode"] == "other"
    assert {"happy", "sad", "upset"} <= chat.choices
    chat.select("upset")
    chat.send("done", "11")
    chat.send("unknown", "15")
    chat.send("next", "16")


@pytest.mark.parametrize("explore", [False, True])
def test_observation_is_optional(chat, explore):
    chat.send("학교에서 친구가 놀았어. 나는 보기만 했어.", "03C", "text")
    chat.send("yes", "03C")
    assert chat.view["phase"] == "observerOpt"
    if explore:
        chat.send("explore", "13")
        chat.send("같이 놀고 싶었을 거야", "14", "text")
        chat.send("skip", "15")
        chat.send("next", "29")
    else:
        chat.send("skip", "29")


@pytest.mark.parametrize("interest", ["none", "choice", "text"])
def test_outside_only_explores_on_request(chat, interest):
    chat.cards(OUTSIDE)
    chat.select("upset")
    chat.send("done", "11")
    if interest == "choice":
        question = chat.view["caption"]
        chat.send("explore_other", "11")
        assert chat.view["caption"] == question
        chat.send("unknown", "12")
    elif interest == "text":
        chat.send("안 돌려줘서. 친구 마음도 궁금해.", "12", "text")
    else:
        chat.send("unknown", "16")


@pytest.mark.parametrize("observe", [False, True])
def test_harm_avoids_friend_role_and_apology(chat, observe):
    if observe:
        chat.send("학교에서 친구가 동생을 때리는 걸 보기만 했어.", "03C", "text")
        chat.send("yes", "27A")
    else:
        chat.cards("친구가 나를 때렸어")
        chat.select("sad")
        chat.send("done", "11")
        chat.reject("explore_other")
        chat.send("친구 마음도 궁금해.", "16", "text")
        chat.send("medium", "27A")
    chat.send("선생님, 도와주세요.", "27B", "text")
    assert chat.view["caption"] == "말해 줘서 고마워. 같이 이야기해 보자."
    chat.send("next", "28")
    chat.send("no", "29")


@pytest.mark.parametrize("consent", [True, False])
def test_help_is_an_offer(chat, consent):
    chat.send("지금 도와줘!", "28", "text")
    phrase = "이 화면을 선생님께 보여 드려도 돼."
    assert phrase not in chat.view["caption"]
    chat.reject("next")
    if consent:
        chat.send("yes", "28")
        assert chat.view["phase"] == "showHelp"
        assert phrase in chat.view["caption"]
        assert chat.choices == {"next"}
        chat.send("next", "29")
    else:
        chat.send("no", "29")
        assert phrase not in chat.view["caption"]


def test_recalled_help_is_not_a_direct_request(chat):
    chat.cards("학교에서 친구와 놀았어. 나는 “지금 도와줘”라고 말했어.")
    chat.send("help", "28", "control")


def test_apology_cancel_discards_draft(chat):
    chat.apology()
    chat.reject("skip")
    chat.send("미안해.", "25", "text")
    chat.send("cancel", "24")
    chat.reject("skip")
    chat.send("지우개를 안 돌려줬을 때 서운했어. 다음엔 돌려줘.", "26A", "text")
    assert "미안해" not in chat.view["caption"]
    chat.send("use", "26B")
    chat.send("repeat", "26A")


def test_apology_prompts_once_per_missing_part(chat):
    chat.apology()
    chat.send("미안해.", "25", "text")
    first = chat.view["caption"]
    chat.send("skip", "25")
    assert chat.view["caption"] != first
    chat.send("다음엔 물어볼게.", "26A", "text")
    chat.send("use", "26B")
    chat.send("done", "29")


def test_solo_expression_skips_role(chat):
    chat.cards("학교에서 혼자 놀았어.")
    chat.send("free", "09")
    chat.send("unknown", "16")
    chat.send("small", "24")
    chat.send("슬펐어.", "24", "text")
    chat.send("skip", "24")
    chat.send("skip", "29")


@pytest.mark.parametrize("in_role", [True, False])
def test_late_harm_overrides_apology_and_role(chat, in_role):
    chat.apology()
    if in_role:
        chat.send("내가 소리를 질러서 미안해. 다음엔 천천히 말할게.", "26A", "text")
    chat.send("그런데 친구가 나를 밀쳤어.", "27A", "text")
    chat.send("use", "27B")


def test_ambiguous_story_asks_for_facts_and_retry_clears_them(chat):
    chat.send("example", "03B")
    chat.send("일이 있었어.", "03B", "text")
    for phase, answer, target in (
        ("safety", "safe", "03B"),
        ("scope", "self", "03B"),
        ("actors", "with_other", "03B"),
        ("place", "unsure", "03C"),
    ):
        assert chat.view["phase"] == phase
        chat.send(answer, target)
    chat.send("retry", "03B")
    chat.send("다른 일이 있었어.", "03B", "text")
    assert chat.view["phase"] == "safety"


def test_choose_actor_for_multiple_friends(chat):
    chat.send("학교에서 나는 친구들과 놀았어.", "03B", "text")
    assert chat.view["phase"] == "actor"
    chat.send("actor_2", "03C")
    chat.send("yes", "04")
    chat.send("unknown", "05")
    chat.send("unknown", "06")
    chat.send("more", "07")
    chat.send("unknown", "12")
    assert "친구B" in chat.view["caption"]


def test_unknown_with_existing_feeling_still_asks_reason(chat):
    chat.cards()
    chat.select("upset")
    chat.send("more", "06")
    chat.send("more", "07")
    chat.reject("upset")
    chat.send("unknown", "11")
    assert "서운했어" in chat.view["caption"]
    chat.send("unknown", "12")


def test_uncertain_safety_takes_help_path(chat):
    chat.send("나는 학교에서 친구를 만났어.", "03B", "text")
    assert chat.view["phase"] == "safety"
    chat.send("unsure", "03C")
    chat.send("yes", "04")
    chat.send("unknown", "05")
    chat.send("unknown", "06")
    chat.send("free", "09")
    chat.send("unknown", "16")
    chat.send("skip", "27A")
    chat.send("help", "28")


def test_intense_feelings_offer_regulation_without_forcing_play(chat):
    chat.send(SCHOOL, "03C", "text")
    chat.send("yes", "04")
    chat.send("너무 화가 나서 얼굴이 빨개졌어.", "05", "text")
    chat.send("unknown", "06")
    chat.send("free", "09")
    chat.send("unknown", "12")
    chat.send("no", "16")
    chat.send("medium", "17")
    chat.send("continue", "23")


def test_no_invented_feeling_when_unsure(chat):
    chat.cards()
    chat.send("free", "09")
    chat.send("잘 모르겠어.", "12", "text")
