"""Regulation games share one return point, independent of the pause button."""

from typing import Literal

from .catalog import INPUTS, STATES
from .models import Flow, Play

PLAY_LABELS = {
    "breathe": "숨 고르기",
    "count": "숫자 세기",
    "encourage": "힘 나는 말",
    "back": "돌아갈래",
    "done": "다 했어",
    "stop": "그만할래",
    "numbers": "하나부터 열까지",
    "colors": "같은 색 찾기",
    "slowly": "천천히 해도 괜찮아",
    "upset": "속상해도 괜찮아",
    "again": "다시 해 볼 수 있어",
    "same": "지금도 그래",
    "changed": "달라졌어",
    "small": "작아요",
    "medium": "보통이에요",
    "large": "커요",
    "repeat": "한 번 더",
    "choose": "다른 놀이",
}
GAMES = {"breathe": "19", "count": "20", "encourage": "21"}


def begin(flow: Flow, origin: Literal["home", "interrupt", "expression"]) -> None:
    point = flow.point if origin == "interrupt" else None
    flow.play = Play(origin=origin, return_point=point)
    flow.go("18")


def _leave(flow: Flow) -> None:
    play = flow.play
    flow.play = None
    if play.origin == "home":
        flow.go("02")
    elif play.origin == "interrupt":
        flow.point = play.return_point
    else:
        flow.express()


def play_prompt(flow: Flow) -> tuple[str, list[str], bool]:
    state, phase = flow.point.state, flow.point.phase
    caption = STATES[state]["caption"]
    if state in {"18", "19"}:
        return caption, INPUTS[state]["choices"], False
    if state == "20":
        if phase == "main":
            return "어떤 방법으로 세어 볼까?", ["numbers", "colors"], False
        if flow.play.option == "colors":
            caption = "같은 색 물건을 찾을 때마다 하나씩 세어 봐."
        return caption, ["done", "stop"], False
    if state == "21":
        if phase == "main":
            return caption, ["slowly", "upset", "again"], False
        phrase = PLAY_LABELS[flow.play.option]
        return f"‘{phrase}’ 두 번 따라 말해도 좋아.", ["done", "stop"], True

    if phase == "checkFeeling":
        label = flow.episode.own[0].name
        return f"아까는 ‘{label}’라고 했지. 지금도 그래?", ["same", "changed"], False
    if phase == "currentFeeling":
        return "지금은 어떤 마음이야?", [], True
    if phase == "currentReason":
        return "어떤 일 때문에 그런 마음이 들었어?", [], True
    if phase == "retry":
        return "마음이 아직 크구나. 더 해 볼까?", ["repeat", "choose", "back"], False
    return caption, ["small", "medium", "large"], False


def advance_play(flow: Flow, kind: str, value: str) -> None:
    """Consume an input already validated against play_prompt."""
    state, phase = flow.point.state, flow.point.phase
    play = flow.play
    if kind == "choice" and value == "back":
        _leave(flow)
    elif state == "18":
        play.method = value
        play.option = ""
        flow.go(GAMES[value])
    elif state in {"20", "21"} and phase == "main":
        play.option = value
        flow.go(state, "active")
    elif state in GAMES.values():
        if play.origin == "expression" and not play.checked and flow.episode.own:
            play.checked = True
            flow.go("22", "checkFeeling")
        else:
            flow.go("22", "size")
    elif phase == "checkFeeling":
        flow.go("22", "currentFeeling" if value == "changed" else "size")
    elif phase == "currentFeeling":
        flow.episode.current_feeling = value
        flow.go("22", "currentReason")
    elif phase == "currentReason":
        flow.episode.current_reason = value
        flow.go("22", "size")
    elif phase == "retry":
        if value == "choose":
            flow.go("18")
        else:
            flow.go(GAMES[play.method], "active" if play.option else "main")
    elif value == "large":
        play.large_count += 1
        if play.large_count == 3:
            flow.play = flow.game = None
            flow.go("28")
        else:
            flow.go("22", "retry")
    else:
        _leave(flow)
