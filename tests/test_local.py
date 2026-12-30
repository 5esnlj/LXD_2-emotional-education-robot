import pytest

from app.domain.local import (
    Facts,
    analyze_event,
    curious,
    inspect_statement,
    is_harm,
    role_reply,
    wants_help,
)


def test_eraser_example():
    text = "학교에서 짝꿍이 내 지우개를 안 돌려줬어."
    assert analyze_event(text) == Facts(
        scope="self",
        place="school",
        safety="none",
        actors=["친구A"],
        with_other=True,
        summary="짝꿍이 지우개를 돌려주지 않았구나.",
    )
    statement = "지우개를 안 돌려줬을 때 서운했어. 다음엔 쓰고 돌려줘."
    parts = inspect_statement("24", statement)
    assert all(part and part in statement for part in parts.values())
    assert "서운했구나" in role_reply("친구A", statement)


def test_ambiguous_and_observed():
    facts = analyze_event("어제 일이 있었어")
    assert facts.scope == facts.safety == facts.place == "unknown"
    assert facts.with_other is None
    assert analyze_event("나는 학교 밖에서 혼자 놀았어").with_other is False
    observed = analyze_event("나는 친구 두 명이 노는 걸 보기만 했어")
    assert observed.scope == "observer"
    assert observed.actors == ["친구A", "친구B"]


def test_classroom_scenarios():
    assert (
        analyze_event("쉬는 시간에 짝꿍이 내 지우개를 허락 없이 썼어.").safety == "none"
    )
    facts = analyze_event("체육 시간에 내가 친구를 밀쳤어. 아직 너무 화가 나.")
    assert facts.intense and facts.safety == "concern"
    assert analyze_event("국어 시간에 발표하다가 친구들이 웃었어.").place == "school"
    assert is_harm("친구가 나를 때렸어")
    assert curious("친구의 마음도 궁금해")


@pytest.mark.parametrize(
    "text", ["지금 도와줘!", "선생님, 도와주세요.", "나 도움이 필요해"]
)
def test_direct_help(text):
    assert wants_help(text)
    assert not wants_help(f"그때 ‘{text}’라고 말했어")
    assert not wants_help("지금은 도움이 필요하지 않아")


def test_only_present_parts():
    assert inspect_statement("24", "서운했어") == {
        "event": None,
        "feeling": "서운했어",
        "wish": None,
    }
    assert inspect_statement("25", "미안해") == {
        "action": None,
        "sorry": "미안해",
        "promise": None,
    }
    text = "내가 네 연필을 써서 미안해. 다음엔 물어볼게."
    assert all(part and part in text for part in inspect_statement("25", text).values())


@pytest.mark.parametrize(
    "request_text",
    [
        "도와 줘",
        "선생님 도와 주세요",
        "지금은 도움이 필요해",
        "지금 선생님 불러줘",
        "무서워. 지금 도와줘!",
        "친구가 나를 때렸어. 도와줘!",
        "지금 선생님의 도움이 필요해",
        "선생님께 지금 가고 싶어",
    ],
)
def test_spoken_help_after_a_story(request_text):
    assert wants_help(request_text)
    assert not wants_help(f"그때 “{request_text}”라고 했어")
    assert not wants_help(f"“{request_text}”")


@pytest.mark.parametrize(
    "story",
    [
        "친구랑 놀았는데 팔에 피가 났어",
        "친구가 내 지우개를 빌려 가고 내 목을 졸랐어",
        "걔가 내 팔을 비틀었어",
        "밀어 넘어뜨렸어",
        "발로 걷어찼어",
        "친구에게 맞는 걸 봤어",
    ],
)
def test_harm_has_priority_over_familiar_events(story):
    assert is_harm(story)
    assert analyze_event(story).safety == "concern"


def test_known_action_does_not_clear_second_event():
    assert not is_harm("학교에서 내가 문제를 맞았어")
    assert (
        analyze_event("학교에서 친구랑 놀았어. 그런데 이상한 일이 생겼어.").safety
        == "unknown"
    )


def test_disjoint_evidence_for_apology_or_expression():
    assert inspect_statement("25", "미안했어. 다음엔 잘할게.")["action"] is None
    assert inspect_statement("24", "속상해서 다음엔 해줘.")["event"] is None
    text = "미안하지 않아. 내가 잘못했어. 다음엔 안 할게."
    assert inspect_statement("25", text)["sorry"] is None
    assert "미안" not in role_reply("친구A", text)


@pytest.mark.parametrize(
    "text", ["가" * 1000, "나를" * 500, "도와" * 500, "화" * 999 + "가"]
)
def test_maximum_length_inputs(text):
    assert len(text) == 1000
    assert not wants_help(text)
    assert not curious(text)
    assert analyze_event(text).safety == "unknown"
    assert not any(inspect_statement("24", text).values())
    assert not any(inspect_statement("25", text).values())


def test_safety_in_compound_phrases():
    assert is_harm("학교에서 친구가 내 가방 빌려갔다가 발로 나를 찼어")
    assert is_harm("밀쳐서 다친 것 같아")
    assert not is_harm("다친 사람이 없어")
    assert wants_help("친구가 나를 때렸어 지금 도와줘")
    assert wants_help("친구가 나를 때렸어, 도와줘")
    assert not wants_help("친구가 나를 때렸어, ‘도와줘’라고 했어")
