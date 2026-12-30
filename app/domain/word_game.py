"""Standalone word games. The model never sets the options, key or score."""

from dataclasses import dataclass

from .catalog import EMOTIONS
from .models import Flow, WordGame


@dataclass(frozen=True)
class Question:
    scene: str
    options: tuple[str, ...]
    answer: str
    hint: str
    explanation: str

    def payload(self, mode: str, task: str, reason: str = "") -> dict:
        return {
            "mode": mode,
            "task": task,
            "scene": self.scene,
            "options": [EMOTIONS[k]["label"] for k in self.options],
            "answer": EMOTIONS[self.answer]["label"],
            "reason": reason,
        }


# Fixed demonstration questions. The two claims in a duel come from the
# same dictionary entries that the student can read on screen 08A.
QUESTIONS = {
    "pair": (
        Question(
            "친구가 처음으로 줄넘기에 성공해서 활짝 웃었어.",
            ("sad", "happy", "afraid"),
            "happy",
            "친구가 어떤 표정을 지었지?",
            "처음 성공해서 활짝 웃었네. 이 장면에는 ‘기뻐’가 잘 어울려.",
        ),
        Question(
            "친구가 아끼던 장난감을 잃어버려 눈물을 흘렸어.",
            ("sad", "happy", "sorry"),
            "sad",
            "장난감을 잃고 어떤 모습이었지?",
            "장난감을 잃어 눈물이 났어. 이 장면에는 ‘슬퍼’가 잘 어울려.",
        ),
    ),
    "duel": (
        Question(
            "약속한 친구가 오지 않아 아쉬웠어.",
            ("upset", "afraid"),
            "upset",
            "어떤 일이 일어나길 바랐지?",
            "친구가 오길 기대했는데 만나지 못했구나. 기대한 일이 이뤄지지 않아 아쉬울 때 ‘서운해’라고 할 수 있어.",
        ),
        Question(
            "갑자기 큰 소리가 나서 겁이 나고 숨고 싶었어.",
            ("happy", "afraid"),
            "afraid",
            "숨고 싶은 마음은 어떤 말과 가까울까?",
            "큰 소리에 겁이 나서 피하고 싶었구나. 이럴 때 ‘무서워’라고 할 수 있어.",
        ),
    ),
}


def current(game: WordGame) -> Question:
    return QUESTIONS[game.mode][game.round_index]


def game_prompt(flow: Flow):
    phase, game = flow.point.phase, flow.game
    back = {"back": "첫 화면으로"}
    if phase == "games":
        return (
            "어떤 마음말 게임을 해 볼까?",
            {"pair": "마음말 짝 찾기", "duel": "마음말 대결", **back},
            False,
        )
    item = current(game)
    if phase == "gameReason":
        return "어떤 말이나 모습이 힌트가 됐어?", back, True
    if phase == "gameFeedback":
        choices = (
            {"next": "다음 문제", **back}
            if game.round_index + 1 < len(QUESTIONS[game.mode])
            else back
        )
        return game.feedback, choices, False
    options = {key: EMOTIONS[key]["label"] for key in item.options}
    if game.mode == "duel":
        options = {
            key: label + " · " + EMOTIONS[key]["meaning"]
            for key, label in options.items()
        }
    cue = item.hint if game.mistakes else "어떤 마음말이 잘 어울릴까?"
    return f"{item.scene} {cue}", options | back, False


def play_game(flow: Flow, value: str, feedback: str = ""):
    game = flow.game
    if flow.point.phase == "gameReason" and feedback:
        game.feedback = feedback
        flow.go("02", "gameFeedback")
    elif value == "back":
        flow.game = None
        flow.go("02")
    elif value == "games":
        flow.go("02", "games")
    elif value in QUESTIONS:
        flow.game = WordGame(value)
        flow.go("02", "gameQuestion")
    elif value == "next":
        flow.game = WordGame(game.mode, game.round_index + 1)
        flow.go("02", "gameQuestion")
    elif value == current(game).answer:
        flow.go("02", "gameReason")
    elif game.mistakes:
        game.feedback = current(game).explanation
        flow.go("02", "gameFeedback")
    else:
        game.mistakes += 1
        flow.go("02", "gameRetry")
